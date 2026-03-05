"""Readiness scoring, prompt building, and Claude API call."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import Enum
from statistics import mean

import anthropic

import config


# ---------------------------------------------------------------------------
# 1. Readiness scoring
# ---------------------------------------------------------------------------


class ReadinessStatus(str, Enum):
    """Traffic-light readiness verdict."""

    GREEN = "green"
    YELLOW = "yellow"
    RED = "red"


@dataclass(frozen=True)
class ReadinessResult:
    """Immutable readiness assessment with full reasoning chain."""

    status: ReadinessStatus          # final verdict after all modifiers
    hrv_today: float | None
    hrv_baseline: float | None       # 14-day rolling average
    hrv_ratio: float | None          # today / baseline
    base_status: ReadinessStatus     # HRV-only verdict before sleep modifier
    sleep_modifier_applied: bool     # True if sleep downgraded the verdict
    sleep_hours: float | None
    sleep_efficiency: int | None
    cold_start: bool                 # True if <14 days of HRV history
    cold_start_days: int             # how many days of history we have
    baseline_days_needed: int        # always 14 (from config)
    reasoning: str                   # human-readable explanation


def compute_readiness(
    hrv_today: float | None,
    hrv_history: list[float],
    sleep_hours: float | None = None,
    sleep_efficiency: int | None = None,
) -> ReadinessResult:
    """Score today's readiness based on HRV vs 14-day baseline with sleep modifier.

    Three branches:
    1. No HRV data -> yellow default
    2. Cold start (<14 days history) -> yellow with caveat
    3. Full scoring -> HRV ratio verdict + sleep downgrade modifier

    Returns ReadinessResult frozen dataclass with full reasoning chain.
    """
    baseline_days = config.HRV_BASELINE_DAYS

    # --- Branch 1: No HRV data ---
    if hrv_today is None:
        return ReadinessResult(
            status=ReadinessStatus.YELLOW,
            hrv_today=None,
            hrv_baseline=None,
            hrv_ratio=None,
            base_status=ReadinessStatus.YELLOW,
            sleep_modifier_applied=False,
            sleep_hours=sleep_hours,
            sleep_efficiency=sleep_efficiency,
            cold_start=False,
            cold_start_days=len(hrv_history),
            baseline_days_needed=baseline_days,
            reasoning="No HRV data available -- defaulting to yellow (train as planned)",
        )

    # --- Branch 2: Cold start ---
    if len(hrv_history) < baseline_days:
        return ReadinessResult(
            status=ReadinessStatus.YELLOW,
            hrv_today=hrv_today,
            hrv_baseline=None,
            hrv_ratio=None,
            base_status=ReadinessStatus.YELLOW,
            sleep_modifier_applied=False,
            sleep_hours=sleep_hours,
            sleep_efficiency=sleep_efficiency,
            cold_start=True,
            cold_start_days=len(hrv_history),
            baseline_days_needed=baseline_days,
            reasoning=(
                f"Building your baseline (day {len(hrv_history)}/{baseline_days}). "
                f"Today's HRV: {hrv_today:.0f}ms. Defaulting to yellow."
            ),
        )

    # --- Branch 3: Full scoring ---
    # 14-day rolling average (fixes previous 7-day bug)
    recent = hrv_history[-baseline_days:]
    hrv_baseline = mean(recent)
    hrv_ratio = hrv_today / hrv_baseline if hrv_baseline > 0 else None

    # HRV-only verdict
    thresholds = config.HRV_THRESHOLDS
    if hrv_ratio is not None and hrv_ratio > thresholds["green"]:
        base_status = ReadinessStatus.GREEN
    elif hrv_ratio is not None and hrv_ratio >= thresholds["yellow_low"]:
        base_status = ReadinessStatus.YELLOW
    else:
        base_status = ReadinessStatus.RED

    # Sleep modifier: can only downgrade, never upgrade
    sleep_thresholds = config.SLEEP_THRESHOLDS
    poor_sleep_reasons: list[str] = []
    if sleep_hours is not None and sleep_hours < sleep_thresholds["min_hours"]:
        poor_sleep_reasons.append(f"only {sleep_hours:.1f}h sleep")
    if sleep_efficiency is not None and sleep_efficiency < sleep_thresholds["min_efficiency_pct"]:
        poor_sleep_reasons.append(f"{sleep_efficiency}% sleep efficiency")

    sleep_modifier_applied = len(poor_sleep_reasons) > 0
    if sleep_modifier_applied:
        # Downgrade one level: green->yellow, yellow->red, red stays red
        downgrade_map = {
            ReadinessStatus.GREEN: ReadinessStatus.YELLOW,
            ReadinessStatus.YELLOW: ReadinessStatus.RED,
            ReadinessStatus.RED: ReadinessStatus.RED,
        }
        final_status = downgrade_map[base_status]
    else:
        final_status = base_status

    # Build reasoning string
    pct_diff = abs(hrv_ratio - 1.0) * 100 if hrv_ratio is not None else 0
    direction = "above" if (hrv_ratio is not None and hrv_ratio >= 1.0) else "below"
    reasoning = (
        f"HRV {hrv_today:.0f}ms is {pct_diff:.0f}% {direction} your "
        f"14-day average of {hrv_baseline:.0f}ms"
    )

    if sleep_modifier_applied:
        reasoning += f", but downgraded due to {' and '.join(poor_sleep_reasons)}"
    else:
        verdict_text = {
            ReadinessStatus.GREEN: "push hard today",
            ReadinessStatus.YELLOW: "train as planned",
            ReadinessStatus.RED: "consider deload or rest",
        }
        reasoning += f" -- {verdict_text[final_status]}"

    return ReadinessResult(
        status=final_status,
        hrv_today=hrv_today,
        hrv_baseline=round(hrv_baseline, 1),
        hrv_ratio=round(hrv_ratio, 3) if hrv_ratio is not None else None,
        base_status=base_status,
        sleep_modifier_applied=sleep_modifier_applied,
        sleep_hours=sleep_hours,
        sleep_efficiency=sleep_efficiency,
        cold_start=False,
        cold_start_days=len(hrv_history),
        baseline_days_needed=baseline_days,
        reasoning=reasoning,
    )


# ---------------------------------------------------------------------------
# 1b. Body composition analysis
# ---------------------------------------------------------------------------

class TrendDirection(str, Enum):
    """Five-label trend classification for body composition metrics."""

    RAPID_LOSS = "rapid_loss"
    LOSING = "losing"
    STABLE = "stable"
    GAINING = "gaining"
    RAPID_GAIN = "rapid_gain"


class AlertFlag(str, Enum):
    """Alert flags for weight rate-of-change thresholds."""

    RAPID_LOSS = "RAPID_LOSS"
    RAPID_GAIN = "RAPID_GAIN"


@dataclass(frozen=True)
class MetricTrend:
    """Trend analysis for a single body composition metric."""

    current_avg: float | None = None
    previous_avg: float | None = None
    rate_of_change_pct: float | None = None
    direction: TrendDirection | None = None
    readings_count: int = 0
    limited_data: bool = True


@dataclass(frozen=True)
class BodyCompAnalysis:
    """Complete body composition trend analysis result."""

    latest_weight_kg: float | None = None
    latest_fat_pct: float | None = None
    latest_muscle_kg: float | None = None
    latest_date: datetime | None = None
    is_stale: bool = False
    weight_trend: MetricTrend = field(default_factory=MetricTrend)
    fat_trend: MetricTrend = field(default_factory=MetricTrend)
    muscle_trend: MetricTrend = field(default_factory=MetricTrend)
    alerts: list = field(default_factory=list)
    has_sufficient_data: bool = False
    data_note: str = ""


# Minimum readings in a 7-day window for a meaningful average
MIN_READINGS = 2

# Percent change within this band is considered "stable"
STABILITY_BAND_PCT = 0.3


def _daily_averages(
    readings: list, attr: str, start_date: date, end_date: date
) -> list[float]:
    """Compute per-day averages for a metric within a date range.

    Groups readings by date, averages multiple same-day values, and returns
    a flat list of daily averages (one per day that had readings).
    Skips None values.
    """
    by_day: dict[date, list[float]] = {}
    for r in readings:
        r_date = r.date.date() if isinstance(r.date, datetime) else r.date
        if start_date <= r_date <= end_date:
            val = getattr(r, attr, None)
            if val is not None:
                by_day.setdefault(r_date, []).append(val)

    return [mean(vals) for vals in by_day.values()]


def _compute_metric_trend(
    current_values: list[float],
    previous_values: list[float],
    rapid_threshold_pct: float | None = None,
) -> MetricTrend:
    """Compute trend for a single metric from current and previous window values."""
    current_avg = round(mean(current_values), 2) if current_values else None
    previous_avg = round(mean(previous_values), 2) if previous_values else None
    limited = len(current_values) < MIN_READINGS

    rate = None
    direction = None

    if current_avg is not None and previous_avg is not None and previous_avg > 0:
        rate = round(((current_avg - previous_avg) / previous_avg) * 100, 2)

        if rapid_threshold_pct is not None and rate <= -rapid_threshold_pct:
            direction = TrendDirection.RAPID_LOSS
        elif rate < -STABILITY_BAND_PCT:
            direction = TrendDirection.LOSING
        elif rapid_threshold_pct is not None and rate >= rapid_threshold_pct:
            direction = TrendDirection.RAPID_GAIN
        elif rate > STABILITY_BAND_PCT:
            direction = TrendDirection.GAINING
        else:
            direction = TrendDirection.STABLE

    return MetricTrend(
        current_avg=current_avg,
        previous_avg=previous_avg,
        rate_of_change_pct=rate,
        direction=direction,
        readings_count=len(current_values),
        limited_data=limited,
    )


def _generate_alerts(
    weight_trend: MetricTrend, threshold_pct: float
) -> list[dict]:
    """Generate alert flags for weight rate-of-change exceeding threshold.

    Only weight gets threshold alerts (symmetric). Fat and muscle get
    trend labels only (per research recommendation).
    """
    alerts: list[dict] = []
    rate = weight_trend.rate_of_change_pct
    if rate is None:
        return alerts

    if rate <= -threshold_pct:
        alerts.append({
            "flag": AlertFlag.RAPID_LOSS,
            "message": f"RAPID_LOSS: {rate:+.1f}% BW this week (threshold: {threshold_pct}%)",
        })
    elif rate >= threshold_pct:
        alerts.append({
            "flag": AlertFlag.RAPID_GAIN,
            "message": f"RAPID_GAIN: {rate:+.1f}% BW this week (threshold: {threshold_pct}%)",
        })

    return alerts


def analyze_body_composition(
    readings: list, threshold_pct: float = 1.0
) -> BodyCompAnalysis:
    """Analyze body composition trends from Withings readings.

    Args:
        readings: List of BodyComposition objects (expected ~14 days).
        threshold_pct: Weight rate-of-change threshold for alerts (default 1.0%,
            typically from config.MAX_WEEKLY_WEIGHT_LOSS_PCT).

    Returns:
        BodyCompAnalysis with per-metric trends, alerts, and data quality notes.
    """
    if not readings:
        return BodyCompAnalysis(
            data_note="No body composition data available",
        )

    today = date.today()

    # Define 7-day windows
    current_start = today - timedelta(days=6)
    current_end = today
    previous_start = today - timedelta(days=13)
    previous_end = today - timedelta(days=7)

    # Compute daily averages for each metric in each window
    weight_current = _daily_averages(readings, "weight_kg", current_start, current_end)
    weight_previous = _daily_averages(readings, "weight_kg", previous_start, previous_end)
    fat_current = _daily_averages(readings, "fat_pct", current_start, current_end)
    fat_previous = _daily_averages(readings, "fat_pct", previous_start, previous_end)
    muscle_current = _daily_averages(readings, "muscle_kg", current_start, current_end)
    muscle_previous = _daily_averages(readings, "muscle_kg", previous_start, previous_end)

    # Compute trends (weight gets rapid threshold; fat/muscle do not)
    weight_trend = _compute_metric_trend(weight_current, weight_previous, rapid_threshold_pct=threshold_pct)
    fat_trend = _compute_metric_trend(fat_current, fat_previous, rapid_threshold_pct=None)
    muscle_trend = _compute_metric_trend(muscle_current, muscle_previous, rapid_threshold_pct=None)

    # Latest reading
    latest = max(readings, key=lambda r: r.date)
    latest_date = latest.date if isinstance(latest.date, datetime) else datetime.combine(latest.date, datetime.min.time())
    yesterday = today - timedelta(days=1)
    latest_date_only = latest_date.date() if isinstance(latest_date, datetime) else latest_date
    is_stale = latest_date_only < yesterday

    # Alerts (weight only)
    alerts = _generate_alerts(weight_trend, threshold_pct)

    # Data sufficiency
    has_sufficient = weight_trend.readings_count >= MIN_READINGS

    # Data note
    if not has_sufficient:
        data_note = (
            f"Limited data: only {weight_trend.readings_count} weight "
            f"reading{'s' if weight_trend.readings_count != 1 else ''} in past 7 days"
        )
    else:
        data_note = ""

    return BodyCompAnalysis(
        latest_weight_kg=latest.weight_kg,
        latest_fat_pct=latest.fat_pct,
        latest_muscle_kg=latest.muscle_kg,
        latest_date=latest_date,
        is_stale=is_stale,
        weight_trend=weight_trend,
        fat_trend=fat_trend,
        muscle_trend=muscle_trend,
        alerts=alerts,
        has_sufficient_data=has_sufficient,
        data_note=data_note,
    )


# ---------------------------------------------------------------------------
# 2. Session rotation
# ---------------------------------------------------------------------------

def determine_next_session(last_session_key: str | None, sessions: dict) -> dict:
    """Cycle through sorted session keys: A→B→C→A...

    Returns {"session_key": str, "session": dict}.
    """
    keys = sorted(sessions.keys())

    if last_session_key is None or last_session_key not in keys:
        next_key = keys[0]
    else:
        idx = keys.index(last_session_key)
        next_key = keys[(idx + 1) % len(keys)]

    return {"session_key": next_key, "session": sessions[next_key]}


# ---------------------------------------------------------------------------
# 3. System prompt
# ---------------------------------------------------------------------------

def build_system_prompt() -> str:
    """Build the Claude system prompt from config."""
    p = config.USER_PROFILE
    return (
        "You are a personal strength and body recomposition coach.\n"
        f"The user is a {p.get('age', 'unknown')}-year-old {p.get('gender', 'unknown')}, "
        f"{p.get('height_cm', 'unknown')}cm tall, {p.get('training_experience', 'unknown')} lifter.\n"
        f"They train {config.TRAINING_DAYS_PER_WEEK}x/week full body. "
        f"Their goal is {config.GOAL}.\n"
        "You will receive today's biometric data and recent workout history.\n"
        "Tailor your advice to their age, sex, and experience level (e.g., recovery "
        "expectations, realistic rate of muscle gain, appropriate loading).\n"
        "Respond with a structured morning brief: readiness assessment, exact workout "
        "prescription (or rest day recommendation), progressive overload targets per "
        "exercise, and one body recomp insight based on the weight/fat trend.\n"
        "Be direct and specific. No fluff."
    )


# ---------------------------------------------------------------------------
# 4. User prompt
# ---------------------------------------------------------------------------

def _format_session_plan(next_session: dict | None) -> str:
    """Format the next session for the prompt, or indicate rest day."""
    if next_session is None:
        return "Rest day"

    key = next_session["session_key"]
    session = next_session["session"]
    lines = [f"Session {key}: {session['name']}"]
    for ex in session["exercises"]:
        prog = ex.get("progression_lbs")
        prog_str = f"+{prog}lb" if prog is not None else ex.get("progression", "?")
        lines.append(f"  - {ex['name']}: {ex['sets']}x{ex['rep_range']} ({prog_str})")
    return "\n".join(lines)


def _format_prs(prs: dict) -> str:
    """Format PRs dict into prompt text."""
    if not prs:
        return "No PRs recorded yet"
    lines = []
    for exercise, record in prs.items():
        if isinstance(record, dict):
            weight = record.get("weight_lbs", record.get("weight", "?"))
            lines.append(f"  {exercise}: {weight}lb x {record.get('reps', '?')}")
        else:
            lines.append(f"  {exercise}: {record}")
    return "\n".join(lines)


def _val(v, unit: str = "") -> str:
    """Format a value for the prompt, showing 'N/A' if None."""
    if v is None:
        return "N/A"
    return f"{v}{unit}"


def build_user_prompt(
    bio,  # BiometricData or similar object
    readiness: "ReadinessResult | dict",
    sessions_history: str | None,
    prs: dict,
    next_session: dict | None,
    days_since_last: int | None,
) -> str:
    """Assemble the dynamic user message per CLAUDE.md template."""
    p = config.USER_PROFILE
    today = date.today().strftime("%A, %B %d, %Y")

    # Weight conversion
    weight_kg = getattr(bio, "weight_kg", None)
    weight_lbs = round(weight_kg * 2.20462, 1) if weight_kg is not None else None
    fat_pct = getattr(bio, "fat_pct", None)
    muscle_kg = getattr(bio, "muscle_kg", None)
    avg_weight = getattr(bio, "avg_weight", None)

    # Support both ReadinessResult dataclass and legacy dict
    if isinstance(readiness, ReadinessResult):
        hrv_status = readiness.status.value
        hrv_today = readiness.hrv_today
        hrv_avg = readiness.hrv_baseline
    else:
        hrv_status = readiness["status"]
        hrv_today = readiness["hrv_today"]
        hrv_avg = readiness.get("hrv_avg")

    days_str = _val(days_since_last) if days_since_last is not None else "unknown"

    sessions_text = sessions_history or "No workout history available yet"
    prs_text = _format_prs(prs)
    plan_text = _format_session_plan(next_session)

    return f"""\
Today's date: {today}
Days since last workout: {days_str}

PROFILE
- Age: {p.get('age', 'N/A')}, Gender: {p.get('gender', 'N/A')}, Height: {p.get('height_cm', 'N/A')}cm
- Training experience: {p.get('training_experience', 'N/A')}

BIOMETRICS
- HRV: {_val(hrv_today, 'ms')} (14-day avg: {_val(hrv_avg, 'ms')}) -> {hrv_status}
- Resting HR: {_val(getattr(bio, 'resting_hr', None), ' bpm')}
- Sleep: {_val(getattr(bio, 'sleep_hours', None), 'h')}, efficiency {_val(getattr(bio, 'sleep_efficiency', None), '%')}
- Weight: {_val(weight_kg, 'kg')} ({_val(weight_lbs, 'lb')}), 7-day avg: {_val(avg_weight)}
- Body fat: {_val(fat_pct, '%')}, Muscle mass: {_val(muscle_kg, 'kg')}

LAST 3 SESSIONS
{sessions_text}

TOP LIFTS (all-time PRs)
{prs_text}

TODAY'S PLAN
{plan_text}

Please give me today's morning brief."""


# ---------------------------------------------------------------------------
# 5. Claude API call
# ---------------------------------------------------------------------------

def call_claude(system_prompt: str, user_prompt: str) -> str:
    """Call the Claude API and return the response text."""
    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)

    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1000,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )

    return message.content[0].text


# ---------------------------------------------------------------------------
# Smoke tests
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Quick smoke test for readiness scoring

    # Full scoring — green
    r = compute_readiness(62.0, [54.0] * 14, sleep_hours=7.5, sleep_efficiency=85)
    print(f"Full: {r.status.value} | {r.reasoning}")
    assert r.status == ReadinessStatus.GREEN
    assert not r.sleep_modifier_applied

    # Cold start
    r2 = compute_readiness(50.0, [48.0] * 5)
    print(f"Cold: {r2.status.value} | {r2.reasoning}")
    assert r2.cold_start
    assert r2.status == ReadinessStatus.YELLOW

    # Sleep downgrade (green -> yellow)
    r3 = compute_readiness(62.0, [54.0] * 14, sleep_hours=5.0)
    print(f"Sleep: {r3.status.value} | {r3.reasoning}")
    assert r3.sleep_modifier_applied
    assert r3.status == ReadinessStatus.YELLOW

    # No HRV
    r4 = compute_readiness(None, [])
    print(f"NoHRV: {r4.status.value} | {r4.reasoning}")
    assert r4.status == ReadinessStatus.YELLOW

    # Sleep efficiency downgrade (yellow -> red)
    r5 = compute_readiness(50.0, [54.0] * 14, sleep_efficiency=60)
    print(f"Eff:  {r5.status.value} | {r5.reasoning}")
    assert r5.sleep_modifier_applied
    assert r5.status == ReadinessStatus.RED  # yellow (ratio ~0.93) -> red

    # Red stays red even with poor sleep
    r6 = compute_readiness(40.0, [54.0] * 14, sleep_hours=4.0)
    print(f"RedS: {r6.status.value} | {r6.reasoning}")
    assert r6.status == ReadinessStatus.RED
    assert r6.base_status == ReadinessStatus.RED

    # Frozen — should raise
    try:
        r.status = ReadinessStatus.RED  # type: ignore[misc]
        assert False, "Should have raised FrozenInstanceError"
    except AttributeError:
        print("Frozen: OK")

    print("\nAll readiness tests passed")
