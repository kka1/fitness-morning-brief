"""Readiness scoring, prompt building, and Claude API call."""

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import Enum
from statistics import mean

import anthropic

import config
from data_fetchers import NutritionData

logger = logging.getLogger("fitness_brief")


# ---------------------------------------------------------------------------
# 0. Prompt text sanitization (SEC-04: CSV sanitization)
# ---------------------------------------------------------------------------


def sanitize_prompt_text(text: str, max_length: int = 200) -> str:
    """Sanitize user-sourced text before inclusion in Claude prompts.

    Strips control characters, prompt injection role markers, and XML-like
    tags that could interfere with Claude parsing. Preserves parentheses,
    hyphens, slashes, and other characters common in exercise names
    (e.g., 'Push-up (Assisted)', 'Single-Leg RDL', 'Lat Pulldown (Wide)').

    Args:
        text: Raw user-sourced string (workout title, exercise name, etc.).
        max_length: Maximum allowed length after sanitization (default 200).

    Returns:
        Sanitized string, stripped and truncated to max_length.
    """
    if not isinstance(text, str):
        return str(text)[:max_length].strip()

    # 1. Remove control characters except newline (\n) and tab (\t)
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)

    # 2. Remove prompt injection role markers at line starts
    text = re.sub(
        r'(^|\n)\s*(system|assistant|user|human)\s*:',
        r'\1',
        text,
        flags=re.IGNORECASE,
    )

    # 3. Remove XML-like tags that could interfere with Claude parsing
    text = re.sub(
        r'<(/?)(?:system|assistant|user|instructions?|prompt)>',
        '',
        text,
        flags=re.IGNORECASE,
    )

    # 4. Truncate and strip
    return text[:max_length].strip()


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
    sleep_quality_score: int | None = None,
) -> ReadinessResult:
    """Score today's readiness based on HRV vs 14-day baseline with sleep modifier.

    Three branches:
    1. No HRV data -> yellow default
    2. Cold start (<14 days history) -> yellow with caveat
    3. Full scoring -> HRV ratio verdict + sleep/absolute-HRV modifiers

    Sleep can downgrade (poor sleep) OR upgrade (excellent sleep + optimal absolute HRV).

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

    # Sleep modifier: can downgrade (poor sleep) or upgrade (excellent sleep + optimal HRV)
    sleep_thresholds = config.SLEEP_THRESHOLDS
    poor_sleep_reasons: list[str] = []
    if sleep_hours is not None and sleep_hours < sleep_thresholds["min_hours"]:
        poor_sleep_reasons.append(f"only {sleep_hours:.1f}h sleep")
    if sleep_efficiency is not None and sleep_efficiency < sleep_thresholds["min_efficiency_pct"]:
        poor_sleep_reasons.append(f"{sleep_efficiency}% sleep efficiency")

    sleep_downgrade = len(poor_sleep_reasons) > 0

    # Upgrade check: yellow HRV (slightly below personal avg) can be upgraded to green
    # when absolute HRV is in the optimal zone (>=50ms) and sleep quality is excellent (>=85).
    # Rationale: a small dip from a high personal baseline is still excellent recovery
    # when confirmed by great sleep — the gauges shouldn't contradict the verdict.
    HRV_ABSOLUTE_OPTIMAL = 50  # ms — matches gauge zone threshold
    SLEEP_UPGRADE_THRESHOLD = 85  # sleep quality score
    sleep_upgrade = (
        base_status == ReadinessStatus.YELLOW
        and not sleep_downgrade
        and hrv_today is not None
        and hrv_today >= HRV_ABSOLUTE_OPTIMAL
        and sleep_quality_score is not None
        and sleep_quality_score >= SLEEP_UPGRADE_THRESHOLD
    )

    sleep_modifier_applied = sleep_downgrade or sleep_upgrade
    if sleep_downgrade:
        # Downgrade one level: green->yellow, yellow->red, red stays red
        downgrade_map = {
            ReadinessStatus.GREEN: ReadinessStatus.YELLOW,
            ReadinessStatus.YELLOW: ReadinessStatus.RED,
            ReadinessStatus.RED: ReadinessStatus.RED,
        }
        final_status = downgrade_map[base_status]
    elif sleep_upgrade:
        final_status = ReadinessStatus.GREEN
    else:
        final_status = base_status

    # Build reasoning string
    pct_diff = abs(hrv_ratio - 1.0) * 100 if hrv_ratio is not None else 0
    direction = "above" if (hrv_ratio is not None and hrv_ratio >= 1.0) else "below"
    reasoning = (
        f"HRV {hrv_today:.0f}ms is {pct_diff:.0f}% {direction} your "
        f"14-day average of {hrv_baseline:.0f}ms"
    )

    if sleep_downgrade:
        reasoning += f", but downgraded due to {' and '.join(poor_sleep_reasons)}"
    elif sleep_upgrade:
        reasoning += (
            f", but upgraded to green — HRV is in the optimal zone ({hrv_today:.0f}ms) "
            f"with excellent sleep (score {sleep_quality_score}/100)"
        )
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
# 1c. Nutrition: macro targets and compensation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MacroTargets:
    """Today's adjusted macro targets."""

    calories: int
    protein_g: int
    carbs_g: int
    fat_g: int
    is_training_day: bool
    has_yesterday_data: bool  # False = flat defaults used
    adjustments: dict  # Per-macro adjustment details for Claude coaching


def compute_macro_targets(
    weight_kg: float | None,
    is_training_day: bool,
    yesterday_nutrition: NutritionData | None = None,
    yesterday_was_training: bool | None = None,
) -> MacroTargets | None:
    """Compute today's macro targets with carb cycling and compensation.

    When yesterday's data is available, applies carb cycling (different carb/fat
    split for training vs rest days) and moderate compensation based on yesterday's
    overage/underage. When no data is available, returns flat defaults that are
    identical regardless of is_training_day.

    Args:
        weight_kg: Current body weight in kg (None = can't compute).
        is_training_day: Whether today is a training day.
        yesterday_nutrition: Yesterday's actual intake (None or is_missing = flat defaults).
        yesterday_was_training: Whether yesterday was a training day (from workout DB).
            If None, falls back to blended avg of training/rest targets.

    Returns:
        MacroTargets with adjusted values, or None if weight_kg is None.
    """
    if weight_kg is None:
        return None

    nc = config.NUTRITION_CONFIG
    weight_lbs = weight_kg * 2.20462

    # Baseline protein is constant across training/rest days
    protein_g = nc["protein_g_per_lb"] * weight_lbs

    # ------------------------------------------------------------------
    # Early return: no yesterday data -> flat defaults (no carb cycling)
    # ------------------------------------------------------------------
    if yesterday_nutrition is None or yesterday_nutrition.is_missing:
        flat_cal_per_lb = (nc["training_day_cal_per_lb"] + nc["rest_day_cal_per_lb"]) / 2.0
        flat_cal = flat_cal_per_lb * weight_lbs
        flat_carb_pct = (nc["training_day_carb_pct"] + nc["rest_day_carb_pct"]) / 2.0

        remaining = flat_cal - (protein_g * 4)
        carbs_g = (remaining * flat_carb_pct) / 4
        fat_g = (remaining - carbs_g * 4) / 9

        # Floor enforcement
        protein_g = max(protein_g, nc["protein_floor_g"])
        fat_g = max(fat_g, nc["fat_floor_g"])
        carbs_g = max(carbs_g, 50)  # minimum 50g carbs

        # Recalculate calories after floor enforcement
        calories = round(protein_g * 4 + carbs_g * 4 + fat_g * 9)

        return MacroTargets(
            calories=calories,
            protein_g=round(protein_g),
            carbs_g=round(carbs_g),
            fat_g=round(fat_g),
            is_training_day=is_training_day,
            has_yesterday_data=False,
            adjustments={"note": "flat defaults (no tracking data)"},
        )

    # ------------------------------------------------------------------
    # Carb-cycled baseline (only when yesterday data IS available)
    # ------------------------------------------------------------------
    if is_training_day:
        total_cal = nc["training_day_cal_per_lb"] * weight_lbs
        carb_pct = nc["training_day_carb_pct"]
    else:
        total_cal = nc["rest_day_cal_per_lb"] * weight_lbs
        carb_pct = nc["rest_day_carb_pct"]

    remaining = total_cal - (protein_g * 4)
    carbs_g = (remaining * carb_pct) / 4
    fat_g = (remaining - carbs_g * 4) / 9

    # ------------------------------------------------------------------
    # Compensation: adjust based on yesterday's actual vs yesterday's
    # correct target. Uses yesterday's actual day type from workout DB
    # when available; falls back to blended avg if unknown.
    # ------------------------------------------------------------------
    comp_rate = nc["compensation_rate"]
    adjustments: dict = {}

    # Compute yesterday's target using yesterday's actual day type
    yday_protein_target = protein_g  # same regardless of day type
    if yesterday_was_training is True:
        yday_cal = nc["training_day_cal_per_lb"] * weight_lbs
        yday_carb_pct = nc["training_day_carb_pct"]
    elif yesterday_was_training is False:
        yday_cal = nc["rest_day_cal_per_lb"] * weight_lbs
        yday_carb_pct = nc["rest_day_carb_pct"]
    else:
        # Unknown — use blended avg as fallback
        yday_cal = ((nc["training_day_cal_per_lb"] + nc["rest_day_cal_per_lb"]) / 2.0) * weight_lbs
        yday_carb_pct = (nc["training_day_carb_pct"] + nc["rest_day_carb_pct"]) / 2.0
    yday_remaining = yday_cal - (yday_protein_target * 4)
    yday_carbs_target = (yday_remaining * yday_carb_pct) / 4
    yday_fat_target = (yday_remaining - yday_carbs_target * 4) / 9

    # Protein compensation
    if yesterday_nutrition.protein_g is not None:
        p_delta = yesterday_nutrition.protein_g - yday_protein_target
        p_adj = round(-p_delta * comp_rate)
        protein_g += p_adj
        if p_adj == 0:
            adjustments["protein"] = "+0g (on target)"
        else:
            direction = "over" if p_delta > 0 else "under"
            adjustments["protein"] = f"{p_adj:+d}g ({direction} by {abs(round(p_delta))}g yesterday)"
    else:
        adjustments["protein"] = "+0g (no data)"

    # Carbs compensation
    if yesterday_nutrition.carbs_g is not None:
        c_delta = yesterday_nutrition.carbs_g - yday_carbs_target
        c_adj = round(-c_delta * comp_rate)
        carbs_g += c_adj
        if c_adj == 0:
            adjustments["carbs"] = "+0g (on target)"
        else:
            direction = "over" if c_delta > 0 else "under"
            adjustments["carbs"] = f"{c_adj:+d}g ({direction} by {abs(round(c_delta))}g yesterday)"
    else:
        adjustments["carbs"] = "+0g (no data)"

    # Fat compensation
    if yesterday_nutrition.fat_g is not None:
        f_delta = yesterday_nutrition.fat_g - yday_fat_target
        f_adj = round(-f_delta * comp_rate)
        fat_g += f_adj
        if f_adj == 0:
            adjustments["fat"] = "+0g (on target)"
        else:
            direction = "over" if f_delta > 0 else "under"
            adjustments["fat"] = f"{f_adj:+d}g ({direction} by {abs(round(f_delta))}g yesterday)"
    else:
        adjustments["fat"] = "+0g (no data)"

    # ------------------------------------------------------------------
    # Floor enforcement (always applied)
    # ------------------------------------------------------------------
    protein_g = max(protein_g, nc["protein_floor_g"])
    fat_g = max(fat_g, nc["fat_floor_g"])
    carbs_g = max(carbs_g, 50)  # minimum 50g carbs for brain function and training quality

    # Recalculate calories after floors and compensation
    calories = round(protein_g * 4 + carbs_g * 4 + fat_g * 9)

    return MacroTargets(
        calories=calories,
        protein_g=round(protein_g),
        carbs_g=round(carbs_g),
        fat_g=round(fat_g),
        is_training_day=is_training_day,
        has_yesterday_data=True,
        adjustments=adjustments,
    )


def compute_nutrition_averages(
    nutrition_history: list[dict],
) -> dict | None:
    """Compute weekly rolling averages from stored nutrition history.

    Args:
        nutrition_history: Output from WorkoutStore.get_nutrition_history().
            Each dict has keys: date, calories, protein_g, carbs_g, fat_g.

    Returns:
        Dict with days count and averaged macros, or None if no history.
    """
    if not nutrition_history:
        return None

    n = len(nutrition_history)
    avg_cal = round(sum(d["calories"] for d in nutrition_history) / n, 1)
    avg_protein = round(sum(d["protein_g"] for d in nutrition_history) / n, 1)
    avg_carbs = round(sum(d["carbs_g"] for d in nutrition_history) / n, 1)
    avg_fat = round(sum(d["fat_g"] for d in nutrition_history) / n, 1)

    return {
        "days": n,
        "avg_calories": avg_cal,
        "avg_protein_g": avg_protein,
        "avg_carbs_g": avg_carbs,
        "avg_fat_g": avg_fat,
    }


# ---------------------------------------------------------------------------
# 1d. Zone 2 Cardio: recommendation engine
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CardioRecommendation:
    """Immutable cardio recommendation for today."""

    should_recommend: bool
    hr_range: tuple[int, int] | None  # (low_bpm, high_bpm) or None
    duration_minutes: int | None
    primary_modality: str | None
    alt_modalities: list[str] = field(default_factory=list)
    sessions_this_week: int = 0
    weekly_cap: int = 0
    ramp_week: int = 0
    sauna_suggestion: bool = False
    reasoning: str = ""
    skip_reason: str = ""  # empty if should_recommend, else reason for skipping


def compute_zone2_hr(age: int, resting_hr: int | None = None) -> tuple[int, int]:
    """Compute zone 2 HR range via Karvonen formula.

    Zone 2 = 60-70% of heart rate reserve (HRR).
    HRR = max_hr - resting_hr
    Target = resting_hr + (intensity * HRR)

    Args:
        age: User's age in years.
        resting_hr: Resting heart rate in bpm. Falls back to 70 if None.

    Returns:
        Tuple of (low_bpm, high_bpm) for zone 2 range.
    """
    if resting_hr is None:
        resting_hr = 70
    max_hr = 220 - age
    hrr = max_hr - resting_hr
    low = round(resting_hr + config.CARDIO_CONFIG["zone2_intensity_low"] * hrr)
    high = round(resting_hr + config.CARDIO_CONFIG["zone2_intensity_high"] * hrr)
    return (low, high)


def compute_cardio_plan(
    is_rest_day: bool,
    readiness_status: str,
    resting_hr: int | None,
    sessions_this_week: int,
    ramp_week: int,
    ramp_week_start_date: str | None,
    readiness_distribution: dict | None = None,
) -> CardioRecommendation:
    """Compute today's cardio recommendation based on readiness, ramp state, and caps.

    Decision flow:
    1. Sauna: suggested on any rest day regardless of readiness.
    2. Skip checks: training day -> skip, red readiness -> skip.
    3. Weekly cap: look up from ramp schedule or post-ramp logic.
    4. HR range: Karvonen formula via compute_zone2_hr().
    5. Duration: 45 min green, 30 min yellow.
    6. Modality: filter high-intensity on yellow readiness.

    Args:
        is_rest_day: Whether today is a rest day (not a training day).
        readiness_status: Traffic-light status ("green", "yellow", "red").
        resting_hr: Resting heart rate in bpm (None falls back to 70).
        sessions_this_week: Number of cardio sessions already completed this week.
        ramp_week: Current ramp-up week number (1-indexed).
        ramp_week_start_date: ISO date string for current ramp week start (for tracking).
        readiness_distribution: Dict with green_count, yellow_count, red_count
            from last 7 days. Used for post-ramp cap determination.

    Returns:
        CardioRecommendation with all fields populated.
    """
    cc = config.CARDIO_CONFIG
    age = config.USER_PROFILE.get("age", 30)

    # 1. Sauna: always on rest days
    sauna_suggestion = is_rest_day

    # 2. Skip: training day
    if not is_rest_day:
        return CardioRecommendation(
            should_recommend=False,
            hr_range=None,
            duration_minutes=None,
            primary_modality=None,
            sessions_this_week=sessions_this_week,
            weekly_cap=0,
            ramp_week=ramp_week,
            sauna_suggestion=False,
            reasoning="Training day -- cardio not recommended",
            skip_reason="Training day -- cardio not recommended",
        )

    # 2b. Skip: red readiness
    if readiness_status == "red":
        return CardioRecommendation(
            should_recommend=False,
            hr_range=None,
            duration_minutes=None,
            primary_modality=None,
            sessions_this_week=sessions_this_week,
            weekly_cap=0,
            ramp_week=ramp_week,
            sauna_suggestion=sauna_suggestion,
            reasoning="Red readiness -- rest and recover. Sauna still OK.",
            skip_reason="Red readiness -- rest and recover",
        )

    # 3. Determine weekly cap from ramp schedule
    weekly_cap = None
    for entry in cc["ramp_schedule"]:
        if ramp_week in entry["weeks"]:
            weekly_cap = entry["cap"]
            break

    # Post-ramp: use readiness distribution
    if weekly_cap is None:
        if readiness_distribution is not None:
            total = (
                readiness_distribution.get("green_count", 0)
                + readiness_distribution.get("yellow_count", 0)
                + readiness_distribution.get("red_count", 0)
            )
            green_ratio = (
                readiness_distribution.get("green_count", 0) / total
                if total > 0
                else 0
            )
            if green_ratio >= cc["post_ramp_cap_green_threshold"]:
                weekly_cap = cc["post_ramp_max_cap"]  # 3
            else:
                weekly_cap = 2
        else:
            weekly_cap = 2  # conservative default

    # 3b. Skip: cap reached
    if sessions_this_week >= weekly_cap:
        return CardioRecommendation(
            should_recommend=False,
            hr_range=None,
            duration_minutes=None,
            primary_modality=None,
            sessions_this_week=sessions_this_week,
            weekly_cap=weekly_cap,
            ramp_week=ramp_week,
            sauna_suggestion=sauna_suggestion,
            reasoning=f"Weekly cap reached ({sessions_this_week}/{weekly_cap}). Rest or sauna today.",
            skip_reason=f"Weekly cap reached ({sessions_this_week}/{weekly_cap})",
        )

    # 4. HR range via Karvonen
    hr_range = compute_zone2_hr(age, resting_hr)

    # 5. Duration scaling
    if readiness_status == "green":
        duration_minutes = cc["max_duration_minutes"]  # 45
    else:
        duration_minutes = 30  # yellow

    # 6. Modality selection
    all_modalities = cc["modalities"]
    if readiness_status == "yellow":
        filtered = [m for m in all_modalities if m["intensity"] != "high"]
    else:
        filtered = list(all_modalities)

    if not filtered:
        filtered = list(all_modalities)  # fallback if all are high

    # Pick primary: prefer moderate intensity first
    moderate = [m for m in filtered if m["intensity"] == "moderate"]
    primary = moderate[0] if moderate else filtered[0]
    primary_modality = primary["name"]

    # Alt modalities: up to 2 others
    alt_modalities = [
        m["name"] for m in filtered if m["name"] != primary_modality
    ][:2]

    # Build reasoning
    reasoning = (
        f"Zone 2 cardio recommended: {duration_minutes} min at {hr_range[0]}-{hr_range[1]} bpm. "
        f"Week {ramp_week}, session {sessions_this_week + 1}/{weekly_cap}. "
        f"Readiness: {readiness_status}."
    )

    return CardioRecommendation(
        should_recommend=True,
        hr_range=hr_range,
        duration_minutes=duration_minutes,
        primary_modality=primary_modality,
        alt_modalities=alt_modalities,
        sessions_this_week=sessions_this_week,
        weekly_cap=weekly_cap,
        ramp_week=ramp_week,
        sauna_suggestion=sauna_suggestion,
        reasoning=reasoning,
        skip_reason="",
    )


# ---------------------------------------------------------------------------
# 2. Session rotation & coaching engine
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ExerciseTarget:
    """Progressive overload target for a single exercise."""

    exercise_name: str
    sets: int
    rep_range: str
    last_weight_kg: float | None
    last_weight_lbs: float | None
    last_reps: int | None
    target_weight_kg: float | None
    target_weight_lbs: float | None
    target_reps: str  # rep range string e.g. "5-8"
    increment_lbs: float  # from config progression_lbs (0 if string progression)
    stalled: bool  # True if 3 consecutive failures
    stall_count: int  # 0-3 consecutive failures
    auto_deloaded: bool  # True if stall triggered 10% weight drop
    deload_weight_kg: float | None  # ~70% of target, for red days
    deload_weight_lbs: float | None
    reasoning: str  # e.g. "Squat: last 180lb x 5 -> target 185lb x 5"


@dataclass(frozen=True)
class SessionPlan:
    """Complete plan for today: workout or rest day."""

    is_rest_day: bool
    session_key: str | None  # "1", "2", "3" etc (None if rest day)
    session_name: str | None  # "Full Body 1" (None if rest day)
    readiness_status: str  # "green", "yellow", "red"
    is_deload_suggested: bool  # True if readiness is red
    targets: tuple[ExerciseTarget, ...] = ()  # per-exercise targets (empty if rest day)
    deload_targets: tuple[ExerciseTarget, ...] = ()  # 70% targets (empty unless red)
    tomorrow_session_key: str | None = None  # preview for rest days
    tomorrow_session_name: str | None = None
    tomorrow_targets: tuple[ExerciseTarget, ...] = ()  # preview targets for rest days
    rest_day_suggestion: str = ""  # active recovery suggestion
    reasoning: str = ""  # why today is rest/workout/deload



def _match_session_key(workout_title: str, sessions: dict) -> str | None:
    """Match a workout title to a session key from config.

    Tries exact match on session name first, then substring match.
    Returns session key ("1", "2", "3" or "A", "B", "C") or None if no match.
    """
    keys = sorted(sessions.keys(), key=str)

    title_lower = workout_title.lower()

    # Exact match (case-insensitive)
    for key in keys:
        if sessions[key]["name"].lower() == title_lower:
            return str(key)

    # Substring match (handles "Full Body 1 (updated)" matching "Full Body 1")
    for key in keys:
        if sessions[key]["name"].lower() in title_lower:
            return str(key)

    return None


def _rotate_session_key(current_key: str, sessions: dict) -> str:
    """Get the next session key in rotation after current_key."""
    keys = sorted(sessions.keys(), key=str)
    str_keys = [str(k) for k in keys]
    if str(current_key) in str_keys:
        idx = str_keys.index(str(current_key))
        return str(keys[(idx + 1) % len(keys)])
    return str(keys[0])


def determine_today_plan(
    last_session_title: str | None,
    last_session_date: date | None,
    sessions: dict,  # config.SESSIONS
    readiness_status: str,  # "green", "yellow", "red"
    exercise_history: dict | None = None,  # {exercise_name: [attempt_dicts]}
    exercise_last_sets: dict | None = None,  # {exercise_name: [set_dicts]}
) -> SessionPlan:
    """Determine today's training plan: workout session or rest day.

    Combines workout rotation, rest day enforcement, readiness status,
    and progressive overload targets into a single SessionPlan.

    Rest day rules:
    - If trained today: rest day
    - If trained yesterday (< 2 days ago): rest day (minimum 1 rest day)
    - Otherwise: workout day

    Rotation: match last session title to config key, then advance.
    """
    today = date.today()

    # --- Determine if rest day ---
    is_rest_day = False
    rest_reason = ""

    if last_session_date is not None:
        days_since = (today - last_session_date).days
        if days_since == 0:
            is_rest_day = True
            rest_reason = "Rest day: already trained today."
        elif days_since < 2:
            is_rest_day = True
            rest_reason = "Rest day: trained yesterday. Minimum 1 rest day between sessions."
    # If last_session_date is None, it's a workout day (no history = start fresh)

    # --- Determine session rotation ---
    last_key = None
    if last_session_title is not None:
        last_key = _match_session_key(last_session_title, sessions)

    # The session we would do today (or next workout day)
    if last_key is not None:
        today_key = _rotate_session_key(last_key, sessions)
    else:
        today_key = str(sorted(sessions.keys(), key=str)[0])

    today_name = sessions[_session_key_lookup(today_key, sessions)]["name"]

    if is_rest_day:
        # Tomorrow's session is also today_key (the one we haven't done yet)
        tomorrow_key = today_key
        tomorrow_name = today_name
        tomorrow_lookup = _session_key_lookup(tomorrow_key, sessions)
        tomorrow_exercises = sessions[tomorrow_lookup]["exercises"]

        # Compute tomorrow's targets preview
        tomorrow_targets = compute_overload_targets(
            tomorrow_exercises, exercise_last_sets, exercise_history,
        )

        # Active recovery suggestion
        if readiness_status == "red":
            suggestion = (
                "Light walking or stretching. Focus on recovery -- "
                "your HRV suggests your body needs rest."
            )
        else:
            suggestion = "Active recovery: 20-30 min light cardio or mobility work."

        return SessionPlan(
            is_rest_day=True,
            session_key=None,
            session_name=None,
            readiness_status=readiness_status,
            is_deload_suggested=False,
            targets=(),
            deload_targets=(),
            tomorrow_session_key=tomorrow_key,
            tomorrow_session_name=tomorrow_name,
            tomorrow_targets=tomorrow_targets,
            rest_day_suggestion=suggestion,
            reasoning=rest_reason,
        )

    # --- Workout day ---
    days_since = (today - last_session_date).days if last_session_date is not None else None
    days_str = f"{days_since} days since last session." if days_since is not None else "No previous sessions recorded."

    lookup_key = _session_key_lookup(today_key, sessions)
    today_exercises = sessions[lookup_key]["exercises"]

    # Compute normal targets
    targets = compute_overload_targets(
        today_exercises, exercise_last_sets, exercise_history,
    )

    # Deload targets for red readiness
    is_deload = readiness_status == "red"
    deload_targets: tuple[ExerciseTarget, ...] = ()
    if is_deload:
        deload_targets = compute_overload_targets(
            today_exercises, exercise_last_sets, exercise_history,
            deload_pct=0.70,
        )

    reasoning = f"Workout day: Session {today_key} ({today_name}). {days_str}"
    if is_deload:
        reasoning += " Red readiness -- deload option available (~70% of normal targets)."

    return SessionPlan(
        is_rest_day=False,
        session_key=today_key,
        session_name=today_name,
        readiness_status=readiness_status,
        is_deload_suggested=is_deload,
        targets=targets,
        deload_targets=deload_targets,
        reasoning=reasoning,
    )


def _session_key_lookup(str_key: str, sessions: dict):
    """Convert string key back to the actual dict key type (handles int keys in YAML)."""
    if str_key in sessions:
        return str_key
    # YAML may parse "1" as int 1
    try:
        int_key = int(str_key)
        if int_key in sessions:
            return int_key
    except (ValueError, TypeError):
        pass
    return str_key


def _parse_min_reps(rep_range: str) -> int:
    """Parse the minimum reps from a rep range string like '5-8'."""
    try:
        return int(rep_range.split("-")[0])
    except (ValueError, IndexError):
        return 5  # sensible default


def _detect_failure(sets_raw: list[dict], max_reps: int | None) -> bool:
    """Detect whether the last session showed failure.

    Returns True if:
    - Any working set is tagged as "failure" (Strong CSV Set Order = "F"), OR
    - The last working set reps were <= first working set reps - 2 (significant drop)

    Returns False if:
    - Fewer than 2 working sets and no failure-tagged sets
    - Reps stayed consistent or dropped only slightly (1 rep)
    """
    # Check for Strong failure tag first
    for s in sets_raw:
        set_type = s.get("set_type", "normal") if isinstance(s, dict) else getattr(s, "set_type", "normal")
        if set_type == "failure":
            return True

    # Filter to working sets only (exclude warmup sets)
    working_sets = []
    for s in sets_raw:
        set_type = s.get("set_type", "normal") if isinstance(s, dict) else getattr(s, "set_type", "normal")
        if set_type != "warmup":
            reps = s.get("reps") if isinstance(s, dict) else getattr(s, "reps", None)
            if reps is not None:
                working_sets.append(reps)

    if len(working_sets) < 2:
        return False

    first_reps = working_sets[0]
    last_reps = working_sets[-1]

    # Significant drop: last set reps <= first set reps - 2
    if last_reps <= first_reps - 2:
        return True

    return False


def _hit_top_in_stall_window(history: list[dict], max_reps: int | None) -> bool:
    """Check if the user hit the top of their rep range in any session of the stall window.

    Looks at the last 3 sessions in history. If ANY session had best_reps >= max_reps,
    the user is strong enough to increase weight -- not a real stall.

    Returns False if max_reps is None (no range to compare against).
    """
    if max_reps is None:
        return False

    recent_3 = history[:3]
    for h in recent_3:
        best_reps = h.get("best_reps", 0) if isinstance(h, dict) else 0
        if best_reps >= max_reps:
            return True

    return False


def compute_overload_targets(
    session_exercises: list[dict],  # from config.SESSIONS[key]["exercises"]
    exercise_last_sets: dict | None,  # {exercise_name: [{"weight_kg": float, "reps": int, ...}]}
    exercise_history: dict | None,  # {exercise_name: [{"best_weight_kg": float, "best_reps": int, "volume": float}]}
    deload_pct: float = 1.0,  # 1.0 = normal, 0.70 = deload
) -> tuple[ExerciseTarget, ...]:
    """Compute progressive overload targets for each exercise in a session.

    Per-exercise logic:
    1. Get last performance (best working set by weight*reps product)
    2. Get progression increment from config (progression_lbs or 0 for string progression)
    3. Detect stalls (3 consecutive sessions with no weight OR rep progress)
    4. Compute target: increase weight (top of rep range hit), repeat (building reps), or auto-deload on stall
    5. Apply deload_pct for red readiness days

    Returns tuple of ExerciseTarget frozen dataclasses.
    """
    if exercise_last_sets is None:
        exercise_last_sets = {}
    if exercise_history is None:
        exercise_history = {}

    targets: list[ExerciseTarget] = []

    for ex in session_exercises:
        name = ex["name"]
        sets = ex["sets"]
        rep_range = ex["rep_range"]
        min_reps = _parse_min_reps(rep_range)

        # Get progression increment (0 for bodyweight/string-based progression)
        increment_lbs = ex.get("progression_lbs", 0)
        if not isinstance(increment_lbs, (int, float)):
            increment_lbs = 0
        increment_kg = increment_lbs / 2.20462

        # --- Get last performance ---
        last_sets_raw = exercise_last_sets.get(name, [])
        last_weight_kg = None
        last_reps = None

        if last_sets_raw:
            # Find best working set: highest (weight_kg * reps) product
            best_vol = -1
            for s in last_sets_raw:
                w = s.get("weight_kg") if isinstance(s, dict) else getattr(s, "weight_kg", None)
                r = s.get("reps") if isinstance(s, dict) else getattr(s, "reps", None)
                if w is not None and r is not None and w * r > best_vol:
                    best_vol = w * r
                    last_weight_kg = w
                    last_reps = r

        last_weight_lbs = round(last_weight_kg * 2.20462, 1) if last_weight_kg is not None else None

        # --- Parse rep range for progression decisions ---
        max_reps = None
        if "-" in rep_range:
            try:
                max_reps = int(rep_range.split("-")[-1])
            except ValueError:
                pass
        hit_top_of_range = (
            last_reps is not None
            and max_reps is not None
            and last_reps >= max_reps
        )

        # --- Stall detection ---
        # A stall means no progress in EITHER weight or reps over 3 sessions.
        # If the user is building reps at the same weight, that's progression, not a stall.
        # A TRUE stall (triggers deload) requires ALL THREE:
        #   1. Weight AND reps flat/declining for 3 sessions
        #   2. User did NOT hit top of rep range in any of those 3 sessions
        #   3. User DID show failure (reps dropping across sets) in the most recent session
        history = exercise_history.get(name, [])
        stall_count = 0
        stalled = False
        stall_override_increase = False  # True when stall window had top-of-range reps

        if len(history) >= 3 and last_weight_kg is not None:
            recent_3 = history[:3]
            # Check if weight AND reps are both flat/declining across all 3
            ref_weight = recent_3[-1].get("best_weight_kg", 0) if isinstance(recent_3[-1], dict) else 0
            ref_reps = recent_3[-1].get("best_reps", 0) if isinstance(recent_3[-1], dict) else 0
            weight_flat = all(
                (h.get("best_weight_kg", 0) if isinstance(h, dict) else 0) <= ref_weight
                for h in recent_3
            )
            reps_flat = all(
                (h.get("best_reps", 0) if isinstance(h, dict) else 0) <= ref_reps
                for h in recent_3
            )
            if weight_flat and reps_flat and ref_weight > 0:
                # Flat across 3 sessions -- check if it's a real stall or should be an increase
                if _hit_top_in_stall_window(history, max_reps):
                    # User hit top of range during the stall window -> INCREASE, not deload
                    stall_override_increase = True
                    stalled = False
                    stall_count = 0
                elif not _detect_failure(last_sets_raw, max_reps):
                    # Weight/reps flat but no failure detected -> keep pushing, not a real deload trigger
                    stalled = False
                    stall_count = min(3, 3)  # still show as 3/3 toward deload but don't deload yet
                else:
                    # Genuine stall: flat + failure detected
                    stalled = True
                    stall_count = 3
        elif len(history) >= 2 and last_weight_kg is not None:
            # Count consecutive sessions without progress (weight or reps) toward stall
            ref_weight = history[-1].get("best_weight_kg", 0) if isinstance(history[-1], dict) else 0
            ref_reps = history[-1].get("best_reps", 0) if isinstance(history[-1], dict) else 0
            for h in history:
                hw = h.get("best_weight_kg", 0) if isinstance(h, dict) else 0
                hr = h.get("best_reps", 0) if isinstance(h, dict) else 0
                if hw <= ref_weight and hr <= ref_reps and ref_weight > 0:
                    stall_count += 1
                else:
                    break
            stall_count = min(stall_count, 2)  # cap at 2 since not 3+ yet

        # --- Compute target ---
        auto_deloaded = False
        target_weight_kg = None
        reasoning = ""

        if last_weight_kg is None or increment_lbs == 0:
            # No previous data or bodyweight/string progression
            target_weight_kg = None
            if increment_lbs == 0:
                prog_str = ex.get("progression", "+1 rep")
                reasoning = f"{name}: {prog_str} (no weight-based progression)"
            else:
                reasoning = f"{name}: First session -- establish baseline"
        elif stall_override_increase:
            # Stall window had top-of-range reps -> INCREASE (user is strong enough)
            target_weight_kg = round(last_weight_kg + increment_kg, 1)
            target_lbs = round(target_weight_kg * 2.20462, 1)
            reasoning = (
                f"{name}: INCREASE -- hit top of range ({max_reps} reps) during stall window "
                f"-> move to {target_lbs}lb x {min_reps}"
            )
        elif stalled:
            # Auto-deload: genuine stall (flat + failure + never hit top of range)
            auto_deloaded = True
            target_weight_kg = round(last_weight_kg * 0.90, 1)
            target_lbs = round(target_weight_kg * 2.20462, 1)
            reasoning = (
                f"{name}: Stalled 3 sessions (no weight or rep progress) -- deload to "
                f"{target_lbs}lb and rebuild"
            )
        elif stall_count >= 3 and not stalled:
            # Weight/reps flat 3 sessions but no failure detected -> repeat, keep pushing
            target_weight_kg = last_weight_kg
            reasoning = (
                f"{name}: Repeat {last_weight_lbs}lb -- flat 3 sessions but no failure detected, "
                f"keep pushing ({stall_count}/3)"
            )
        elif stall_count > 0:
            # Partial stall: repeat same target
            target_weight_kg = last_weight_kg
            reasoning = (
                f"{name}: Repeat {last_weight_lbs}lb -- last was {last_reps} reps, "
                f"need {max_reps if max_reps else 'top of range'} to increase weight "
                f"({stall_count}/3 toward deload)"
            )
        elif hit_top_of_range:
            # Hit top of rep range → INCREASE weight, reset to min reps
            target_weight_kg = round(last_weight_kg + increment_kg, 1)
            target_lbs = round(target_weight_kg * 2.20462, 1)
            reasoning = (
                f"{name}: INCREASE -- hit {last_weight_lbs}lb x {last_reps} "
                f"(top of {rep_range} range) -> move to {target_lbs}lb x {min_reps}"
            )
        else:
            # Within rep range or below top → REPEAT same weight, build reps
            target_weight_kg = last_weight_kg
            target_rep = min(last_reps + 1, max_reps) if last_reps and max_reps else last_reps
            reasoning = (
                f"{name}: Repeat {last_weight_lbs}lb -- last was {last_reps} reps, "
                f"aim for {target_rep} reps (increase weight at {max_reps} reps)"
            )

        # Apply deload percentage
        if target_weight_kg is not None:
            effective_weight_kg = round(target_weight_kg * deload_pct, 1)
        else:
            effective_weight_kg = None

        target_weight_lbs = round(effective_weight_kg * 2.20462, 1) if effective_weight_kg is not None else None

        # Deload weight (70% of target for red days reference)
        if target_weight_kg is not None:
            deload_weight_kg = round(target_weight_kg * 0.70, 1)
            deload_weight_lbs = round(deload_weight_kg * 2.20462, 1)
        else:
            deload_weight_kg = None
            deload_weight_lbs = None

        targets.append(ExerciseTarget(
            exercise_name=name,
            sets=sets,
            rep_range=rep_range,
            last_weight_kg=last_weight_kg,
            last_weight_lbs=last_weight_lbs,
            last_reps=last_reps,
            target_weight_kg=effective_weight_kg,
            target_weight_lbs=target_weight_lbs,
            target_reps=rep_range,
            increment_lbs=increment_lbs,
            stalled=stalled,
            stall_count=stall_count,
            auto_deloaded=auto_deloaded,
            deload_weight_kg=deload_weight_kg,
            deload_weight_lbs=deload_weight_lbs,
            reasoning=reasoning,
        ))

    return tuple(targets)


# ---------------------------------------------------------------------------
# 3. System prompt
# ---------------------------------------------------------------------------

def build_system_prompt(readiness_status: str = "green", mode: str | None = None) -> str:
    """Build the Claude system prompt from config.

    Args:
        readiness_status: "green", "yellow", or "red" — adjusts loading advice.
        mode: Optional multi-day mode ("sick", "vacation") that overrides
              workout recommendations while keeping biometric context.

    # SEC-08: PII audit — this function must NEVER include:
    # - User name, email address (config.EMAIL_ADDRESS)
    # - OAuth tokens, API keys
    # - Fitbit/Withings user IDs
    # Only non-identifying profile attributes (age, gender, height, experience) are permitted.
    """
    p = config.USER_PROFILE
    # Sanitize user profile fields (user-sourced from config.yaml)
    safe_age = sanitize_prompt_text(str(p.get('age', 'unknown')), max_length=10)
    safe_gender = sanitize_prompt_text(str(p.get('gender', 'unknown')), max_length=20)
    safe_height = sanitize_prompt_text(str(p.get('height_cm', 'unknown')), max_length=10)
    safe_experience = sanitize_prompt_text(str(p.get('training_experience', 'unknown')), max_length=50)
    safe_goal = sanitize_prompt_text(str(config.GOAL), max_length=100)

    base = (
        "You are an aggressive but evidence-based strength and body recomposition coach.\n"
        f"The user is a {safe_age}-year-old {safe_gender}, "
        f"{safe_height}cm tall, {safe_experience} lifter.\n"
        f"They train {config.TRAINING_DAYS_PER_WEEK}x/week full body. "
        f"Their goal is {safe_goal}.\n"
        "You will receive today's biometric data, recent workout history with per-exercise "
        "progression advice, and body composition data.\n"
        "Tailor your advice to their age, sex, and experience level.\n"
        "\n"
        "COACHING PHILOSOPHY:\n"
        "- Body recomp requires aggressive protein, sufficient training stimulus, "
        "and precise calorie cycling. Do NOT play it safe.\n"
        "- Sleep quality score >85 means excellent recovery — push training stimulus "
        "even if HRV is yellow. Only back off when BOTH sleep and HRV are poor.\n"
        "- A single data point is noise — always reference week-over-week trends "
        "when discussing weight, body fat, or strength progression.\n"
        "- Do NOT include any nutrition or macro advice in 'One Coaching Note' -- that section is for training insights only.\n"
    )

    exercise_rules = (
        "\n"
        "EXERCISE PRESCRIPTION RULES:\n"
        "- The TODAY'S PLAN section includes per-exercise progression advice based on "
        "actual logged performance. FOLLOW these recommendations exactly.\n"
        "- Exercises marked INCREASE: the user hit the top of the rep range — "
        "prescribe the new weight shown.\n"
        "- Exercises marked 'repeat': the user hasn't hit the top of the range — "
        "prescribe the SAME weight with a specific rep TARGET (a single number, not a range).\n"
        "- For EVERY exercise, include a forward-looking cue: what triggers the "
        "next increase. E.g., 'Hip Thrust: 255lb x10 — if you hit 10 clean, go to 260lb next session.'\n"
        "- With only 1-2 sets, give a PRECISE rep target (single number), not a range. "
        "E.g., 'aim for 9 reps' not '8-10 reps'.\n"
        "- Always state the next-session trigger: 'if you hit X reps clean, increase to Y next time.'\n"
        "- ONLY reference exercises listed in TODAY'S PLAN. Do NOT suggest substitutions or additional exercises.\n"
    )

    if readiness_status == "green":
        loading = (
            "Respond with a structured morning brief: readiness assessment, workout "
            "prescription following the per-exercise progression in TODAY'S PLAN, "
            "and one body recomp insight referencing week-over-week trends.\n"
            "GREEN DAY VOLUME: Prescribe the FULL set count from the program "
            "(typically 2-3 working sets on compounds, 1-2 on accessories). "
            "Do NOT reduce to 1 set — green readiness means push hard.\n"
        )
    elif readiness_status == "yellow":
        loading = (
            "Respond with a structured morning brief: readiness assessment, workout "
            "prescription at the weights shown in TODAY'S PLAN.\n"
            "VOLUME RULES FOR YELLOW: Check the sleep quality score. "
            "If sleep score >= 85: keep 2-3 working sets on main compounds "
            "(rows, hip thrusts, squats, presses, pull-ups), 1-2 sets on accessories. "
            "If sleep score < 85: reduce to 1-2 sets across the board.\n"
            "Do NOT increase weights. Maintain loads and focus on quality reps.\n"
            "Include one body recomp insight referencing week-over-week trends.\n"
        )
    else:  # red
        loading = (
            "Respond with a structured morning brief: readiness assessment, and either a "
            "DELOAD session (weights shown in TODAY'S PLAN) or full rest day.\n"
            "Include one body recomp insight referencing week-over-week trends.\n"
        )

    cardio_rules = (
        "\n"
        "CARDIO RECOMMENDATION RULES:\n"
        "- On rest days, a CARDIO section may appear in the user message with a zone 2 recommendation.\n"
        "- When present, incorporate the cardio recommendation into the '## Today's Session' section.\n"
        "- Show the HR target as a simple range: 'Keep HR between X-Y bpm' -- do NOT mention Karvonen, HRR, percentages, or formula details.\n"
        "- Present modalities as: 'Recommended: [primary] (duration) -- or: [alt1], [alt2]'\n"
        "- Scale your enthusiasm to readiness: green = encourage pushing the full duration, yellow = emphasize keeping it easy.\n"
        "- Do NOT mention cardio on training days. Training days focus purely on lifting.\n"
        "- When a sauna suggestion is present, add a brief one-liner at the end of Today's Session: "
        "'Consider a sauna session today for recovery.'\n"
    )

    section_format = (
        "\n"
        "RESPONSE FORMAT -- use these EXACT section headers:\n"
        "## Readiness\n"
        "## Today's Session\n"
        "  - On workout days: exercise prescription with weights and reps\n"
        "  - On rest days: may include zone 2 cardio recommendation and/or sauna suggestion\n"
        "## Body Recomp Pulse\n"
        "## One Coaching Note\n"
        "  - Must be UNIQUE and SPECIFIC to today's data — never generic advice like "
        "'follow the prescribed weights'. Tie it to the heaviest lift today, a form cue, "
        "a sleep/recovery insight, or a body composition trend observation.\n"
        "Do NOT rename, reorder, or omit any section.\n"
    )

    prompt = base + loading + exercise_rules + cardio_rules + section_format + "Be direct and specific. No fluff."

    # --- Multi-day mode overrides (sick/vacation) ---
    if mode == "sick":
        prompt += (
            "\n\n"
            "MODE OVERRIDE — SICK:\n"
            "The user is currently sick. Override all training recommendations:\n"
            "- Recommend complete rest, hydration, and sleep.\n"
            "- No strength training, no cardio.\n"
            "- Suggest gentle mobility/stretching only if they're feeling slightly better.\n"
            "- Keep the brief short and recovery-focused.\n"
            "- End with: \"Reply BACK when you're feeling better and ready to train again.\"\n"
        )
    elif mode == "vacation":
        prompt += (
            "\n\n"
            "MODE OVERRIDE — VACATION:\n"
            "The user is currently traveling with no gym access. Override training recommendations:\n"
            "- Recommend bodyweight-only workouts, no equipment needed.\n"
            "- Keep sessions under 30 minutes, suitable for a hotel room.\n"
            "- Include exercises like push-ups, squats, lunges, planks, burpees.\n"
            "- Still include readiness assessment and body recomp sections as normal.\n"
            "- End with: \"Reply BACK when you're home and ready for normal training.\"\n"
        )

    return prompt


# ---------------------------------------------------------------------------
# 4. User prompt
# ---------------------------------------------------------------------------

def _parse_rep_range(rep_range: str) -> tuple[int | None, int | None]:
    """Parse '8-10' into (8, 10), or '60s' into (60, 60), etc."""
    rep_range = rep_range.strip().rstrip("s")
    if "-" in rep_range:
        parts = rep_range.split("-")
        try:
            return int(parts[0]), int(parts[1])
        except ValueError:
            return None, None
    try:
        v = int(rep_range)
        return v, v
    except ValueError:
        return None, None



def format_session_plan(
    next_session: dict | None = None,
    readiness_status: str = "green",
    last_weights: dict | None = None,
    session_plan: "SessionPlan | None" = None,
) -> str:
    """Format the next session for the prompt with per-exercise progression advice.

    Args:
        next_session: Session dict with session_key and session data (legacy path).
        readiness_status: "green", "yellow", or "red" (legacy path).
        last_weights: Dict of {exercise_name: {weight_lbs, reps, sets}} (legacy path).
        session_plan: SessionPlan from determine_today_plan (new path, preferred).
    """
    if session_plan is not None:
        # New path: use ExerciseTarget data directly from SessionPlan
        if session_plan.is_rest_day:
            lines = [f"Rest day: {session_plan.reasoning}"]
            lines.append(f"Recovery: {session_plan.rest_day_suggestion}")
            if session_plan.tomorrow_session_name:
                lines.append(f"\nTomorrow's preview: Session {session_plan.tomorrow_session_key}: {session_plan.tomorrow_session_name}")
                for t in session_plan.tomorrow_targets:
                    prefix = ""
                    if t.auto_deloaded:
                        prefix = "[AUTO-DELOAD] "
                    elif t.stalled:
                        prefix = "[STALLED] "
                    elif t.stall_count > 0:
                        prefix = f"[{t.stall_count}/3 toward deload] "
                    lines.append(f"  - {prefix}{t.reasoning}")
            return "\n".join(lines)

        # Workout day
        safe_name = sanitize_prompt_text(session_plan.session_name, max_length=200)
        num_ex = len(session_plan.targets)
        est_min = num_ex * 7
        duration_tag = f"~{est_min} min | {num_ex} exercises"

        if session_plan.readiness_status == "green":
            header = f"Session {session_plan.session_key}: {safe_name} ({duration_tag})"
        elif session_plan.readiness_status == "yellow":
            header = f"Session {session_plan.session_key}: {safe_name} ({duration_tag}) -- Lock in form, hit top of rep ranges"
        else:
            header = f"Session {session_plan.session_key}: {safe_name} ({duration_tag}) -- DELOAD (~70% weight)"

        lines = [header]
        for t in session_plan.targets:
            prefix = ""
            if t.auto_deloaded:
                prefix = "[AUTO-DELOAD] "
            elif t.stalled:
                prefix = "[STALLED] "
            elif t.stall_count > 0:
                prefix = f"[{t.stall_count}/3 toward deload] "
            lines.append(f"  - {prefix}{t.reasoning}")

        if session_plan.is_deload_suggested and session_plan.deload_targets:
            lines.append("\nDeload option (red readiness):")
            for t in session_plan.deload_targets:
                lines.append(f"  - {t.reasoning}")

        return "\n".join(lines)

    # Legacy path (no session_plan provided)
    if next_session is None:
        return "Rest day"

    key = next_session["session_key"]
    session = next_session["session"]

    safe_session_name = sanitize_prompt_text(session['name'], max_length=200)
    num_exercises = len(session.get("exercises", []))
    est_minutes = num_exercises * 7
    duration_tag = f"~{est_minutes} min | {num_exercises} exercises"

    header = f"Session {key}: {safe_session_name} ({duration_tag})"
    lines = [header]
    for ex in session.get("exercises", []):
        lines.append(f"  - {sanitize_prompt_text(ex['name'], max_length=100)}: {ex['sets']}x{ex['rep_range']}")

    return "\n".join(lines)


def format_session_history(sessions) -> str:
    """Format last N WorkoutSession objects into prompt text.

    Groups sets by exercise, shows best set (heaviest weight) per exercise.
    """
    if not sessions:
        return "No workout history available yet"

    lines = []
    for session in sessions:
        session_date = session.start_time.strftime("%Y-%m-%d")
        dur = ""
        if session.duration_seconds:
            mins = session.duration_seconds // 60
            dur = f" ({mins}min)"
        lines.append(f"{session_date} | {sanitize_prompt_text(session.title, max_length=200)}{dur}")

        # Group sets by exercise name, preserving order
        exercises: dict[str, list] = {}
        for s in session.exercises:
            exercises.setdefault(s.exercise_name, []).append(s)

        for ex_name, sets in exercises.items():
            safe_name = sanitize_prompt_text(ex_name, max_length=100)
            # Find best set by weight
            weighted = [s for s in sets if s.weight_kg is not None]
            if weighted:
                best = max(weighted, key=lambda s: s.weight_kg)
                lbs = round(best.weight_kg * 2.20462, 1) if best.weight_kg else "?"
                reps_str = f"x{best.reps}" if best.reps else ""
                lines.append(
                    f"  - {safe_name}: {len(sets)} sets, best {lbs}lb{reps_str}"
                )
            else:
                # Bodyweight or timed exercises
                timed = [s for s in sets if s.duration_seconds]
                repped = [s for s in sets if s.reps]
                if timed:
                    best_dur = max(s.duration_seconds for s in timed)
                    lines.append(f"  - {safe_name}: {len(sets)} sets, best {best_dur}s")
                elif repped:
                    best_reps = max(s.reps for s in repped)
                    lines.append(f"  - {safe_name}: {len(sets)} sets, best {best_reps} reps")
                else:
                    lines.append(f"  - {safe_name}: {len(sets)} sets")

        lines.append("")  # blank line between sessions

    return "\n".join(lines).strip()


def format_exercise_trends(exercise_names: list[str], store) -> str:
    """Build multi-session trend strings for each exercise.

    For each exercise, queries the last 3 sessions via
    store.get_exercise_attempt_history() and formats as:
      "Hip Thrust: 245lb x8 -> 250lb x8 -> 255lb x10 (trending up)"

    Args:
        exercise_names: List of exercise names to query.
        store: WorkoutStore instance.

    Returns:
        Formatted trend text, one line per exercise with data.
    """
    lines = []
    for name in exercise_names:
        history = store.get_exercise_attempt_history(name, n_attempts=3)
        if not history:
            continue

        # history is most-recent-first; reverse to chronological
        history = list(reversed(history))

        entries = []
        for h in history:
            w_lbs = round(h["best_weight_kg"] * 2.20462, 1) if h["best_weight_kg"] else None
            reps = h["best_reps"]
            if w_lbs:
                entries.append(f"{w_lbs}lb x{reps}")
            elif reps:
                entries.append(f"x{reps}")

        if len(entries) < 2:
            continue

        # Determine trend direction by comparing first and last volume
        first_vol = history[0]["volume"] or 0
        last_vol = history[-1]["volume"] or 0
        if last_vol > first_vol * 1.02:
            direction = "trending up"
        elif last_vol < first_vol * 0.98:
            direction = "trending down"
        else:
            direction = "flat"

        trend_str = " -> ".join(entries)
        lines.append(f"  {sanitize_prompt_text(name, max_length=100)}: {trend_str} ({direction})")

    if not lines:
        return "No multi-session trend data yet"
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


def _val(v, unit: str = "", missing: str = "unavailable") -> str:
    """Format a value for the prompt, showing 'unavailable' if None."""
    if v is None:
        return missing
    return f"{v}{unit}"


def _freshness_label(value, unit: str, measured_date=None, today=None) -> str:
    """Format a value with freshness info for the prompt."""
    if value is None:
        return "unavailable"
    label = f"{value}{unit}"
    if measured_date and today:
        days_ago = (today - measured_date).days
        if days_ago > 0:
            label += f" (measured {days_ago} day{'s' if days_ago != 1 else ''} ago)"
    return label


def build_user_prompt(
    bio,  # BiometricData or similar object
    readiness: "ReadinessResult | dict",
    sessions_history: str | None,
    prs: dict,
    next_session: dict | None,
    days_since_last: int | None,
    last_weights: dict | None = None,
    exercise_trends: str | None = None,
    body_comp_measured_date: "date | None" = None,
    body_comp_analysis=None,
    session_exercises: "list[str] | None" = None,
    source_status: dict | None = None,
    session_plan: "SessionPlan | None" = None,
    *,
    cardio_recommendation: "CardioRecommendation | None" = None,
) -> str:
    """Assemble the dynamic user message per CLAUDE.md template.

    # SEC-08: PII audit — this function must NEVER include:
    # - User name, email address (config.EMAIL_ADDRESS)
    # - OAuth tokens, API keys
    # - Fitbit/Withings user IDs
    # Only non-identifying profile attributes (age, gender, height, experience) are permitted.
    """
    p = config.USER_PROFILE
    today_date = date.today()
    today = today_date.strftime("%A, %B %d, %Y")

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

    # Use SessionPlan-based formatting when available (new path)
    if session_plan is not None:
        plan_text = format_session_plan(session_plan=session_plan)
    else:
        plan_text = format_session_plan(next_session, readiness_status=hrv_status, last_weights=last_weights)

    # Add engine target hard constraint
    plan_text += (
        "\n\nIMPORTANT: The weights and reps above are computed by the progression engine. "
        "Use these EXACT numbers in your recommendations. Your job is to explain WHY these "
        "targets make sense, not to change them."
    )

    # Add rest day context for Claude
    if session_plan is not None and session_plan.is_rest_day:
        rest_context_lines = ["\nREST DAY CONTEXT"]
        rest_context_lines.append(f"- Recovery suggestion: {session_plan.rest_day_suggestion}")
        if session_plan.tomorrow_session_name:
            rest_context_lines.append(f"- Tomorrow's session: Session {session_plan.tomorrow_session_key}: {session_plan.tomorrow_session_name}")
            rest_context_lines.append("- Tomorrow's targets:")
            for t in session_plan.tomorrow_targets:
                prefix = ""
                if t.auto_deloaded:
                    prefix = "[AUTO-DELOAD] "
                elif t.stalled:
                    prefix = "[STALLED] "
                elif t.stall_count > 0:
                    prefix = f"[{t.stall_count}/3 toward deload] "
                rest_context_lines.append(f"  {prefix}{t.reasoning}")
        plan_text += "\n" + "\n".join(rest_context_lines)

    # --- CARDIO section (rest days only) ---
    cardio_section = ""
    if cardio_recommendation is not None and session_plan is not None and session_plan.is_rest_day:
        if cardio_recommendation.should_recommend:
            cr = cardio_recommendation
            cardio_lines = ["\nCARDIO"]
            cardio_lines.append("Zone 2 cardio recommended today")
            if cr.hr_range:
                cardio_lines.append(f"HR target: {cr.hr_range[0]}-{cr.hr_range[1]} bpm")
            if cr.duration_minutes:
                cardio_lines.append(f"Duration: {cr.duration_minutes} minutes")
            cardio_lines.append(f"Available modalities (filtered for today's readiness):")
            if cr.primary_modality:
                cardio_lines.append(f"- Primary: {cr.primary_modality}")
            if cr.alt_modalities:
                cardio_lines.append(f"- Alternatives: {', '.join(cr.alt_modalities)}")
            cardio_lines.append(f"Sessions this week: {cr.sessions_this_week}/{cr.weekly_cap} (ramp week {cr.ramp_week})")
            cardio_lines.append(f"Readiness: {hrv_status}")
            cardio_lines.append("")
            cardio_lines.append("Pick the best modality for today considering readiness and recent activity.")
            cardio_lines.append("Present as: \"Recommended: [choice] ({duration} min) -- or: [alt1], [alt2]\"")
            if cr.sauna_suggestion:
                cardio_lines.append("")
                cardio_lines.append("SAUNA")
                cardio_lines.append("Suggest a sauna session for recovery (one-line mention at end of Today's Session).")
            cardio_section = "\n".join(cardio_lines) + "\n"
        elif cardio_recommendation.sauna_suggestion:
            # Skipped cardio but sauna still applies
            cardio_lines = ["\nSAUNA"]
            cardio_lines.append(f"No cardio today ({cardio_recommendation.skip_reason}), but suggest a sauna session for recovery.")
            cardio_section = "\n".join(cardio_lines) + "\n"

    # Only include PRs on green days — on yellow/red they tempt Claude to push
    prs_section = ""
    if hrv_status == "green":
        # Filter PRs to only exercises in today's session (per locked decision)
        filtered_prs = prs
        if session_exercises:
            filtered_prs = {}
            for pr_key, pr_val in prs.items():
                pr_lower = pr_key.lower()
                for ex in session_exercises:
                    if ex.lower() in pr_lower or pr_lower in ex.lower():
                        filtered_prs[pr_key] = pr_val
                        break
        prs_text = _format_prs(filtered_prs)
        prs_section = f"\nTOP LIFTS (all-time PRs)\n{prs_text}\n"

    # Body comp with freshness labels
    weight_label = _freshness_label(weight_kg, "kg", body_comp_measured_date, today_date)
    weight_lbs_label = _freshness_label(weight_lbs, "lb", body_comp_measured_date, today_date)
    fat_label = _freshness_label(fat_pct, "%", body_comp_measured_date, today_date)
    muscle_label = _freshness_label(muscle_kg, "kg", body_comp_measured_date, today_date)

    # Body comp trends section (from Phase 5 analysis)
    body_comp_trends = ""
    if body_comp_analysis is not None:
        trend_lines = ["BODY COMPOSITION TRENDS"]
        wt = getattr(body_comp_analysis, "weight_trend", None)
        ft = getattr(body_comp_analysis, "fat_trend", None)
        mt = getattr(body_comp_analysis, "muscle_trend", None)
        if wt:
            rate = getattr(wt, "weekly_rate", None)
            direction = getattr(wt, "direction", "unknown")
            rate_str = f" ({rate}/week)" if rate is not None else ""
            trend_lines.append(f"- Weight trend: {direction}{rate_str}")
        if ft:
            trend_lines.append(f"- Fat trend: {getattr(ft, 'direction', 'unknown')}")
        if mt:
            trend_lines.append(f"- Muscle trend: {getattr(mt, 'direction', 'unknown')}")
        alerts = getattr(body_comp_analysis, "alerts", [])
        for alert in alerts:
            msg = getattr(alert, "message", str(alert))
            trend_lines.append(f"- ALERT: {msg}")
        body_comp_trends = "\n" + "\n".join(trend_lines) + "\n"

    # Build DATA AVAILABILITY section if any sources are degraded
    data_avail_section = ""
    if source_status:
        from data_fetchers import SourceStatus
        data_avail_lines = []
        for name, fr in source_status.items():
            if fr.status == SourceStatus.OK:
                data_avail_lines.append(f"- {name.title()}: available")
            elif fr.status == SourceStatus.STALE:
                stale_info = ""
                if fr.last_available:
                    la_date = fr.last_available.date() if hasattr(fr.last_available, 'date') and callable(fr.last_available.date) else fr.last_available
                    days_stale = (date.today() - la_date).days if hasattr(la_date, 'year') else None
                    if days_stale and days_stale > 0:
                        stale_info = f" (last available {days_stale} day{'s' if days_stale != 1 else ''} ago)"
                    else:
                        stale_info = f" (last available: {la_date})"
                data_avail_lines.append(f"- {name.title()}: stale data{stale_info}")
            elif fr.status == SourceStatus.FAILED:
                hint = f" ({fr.error_hint})" if fr.error_hint else ""
                data_avail_lines.append(f"- {name.title()}: unavailable{hint}")

        if any(fr.status != SourceStatus.OK for fr in source_status.values()):
            data_avail_section = (
                "\nDATA AVAILABILITY\n"
                + "\n".join(data_avail_lines)
                + "\n\nNote: Some data sources are unavailable today. "
                "Acknowledge gaps in your brief and adjust recommendations accordingly. "
                "Do not invent or hallucinate values for missing data.\n"
            )

    # Sanitize user profile fields (user-sourced from config.yaml)
    safe_age = sanitize_prompt_text(str(p.get('age', 'unknown')), max_length=10)
    safe_gender = sanitize_prompt_text(str(p.get('gender', 'unknown')), max_length=20)
    safe_height = sanitize_prompt_text(str(p.get('height_cm', 'unknown')), max_length=10)
    safe_experience = sanitize_prompt_text(str(p.get('training_experience', 'unknown')), max_length=50)

    return f"""\
Today's date: {today}
Days since last workout: {days_str}

PROFILE
- Age: {safe_age}, Gender: {safe_gender}, Height: {safe_height}cm
- Training experience: {safe_experience}
{data_avail_section}
BIOMETRICS
- HRV: {_val(hrv_today, 'ms')} (14-day avg: {_val(hrv_avg, 'ms')}) -> {hrv_status}
- Resting HR: {_val(getattr(bio, 'resting_hr', None), ' bpm')}
- Sleep: {_val(getattr(bio, 'sleep_hours', None), 'h')}, efficiency {_val(getattr(bio, 'sleep_efficiency', None), '%')}, quality score {_val(getattr(bio, 'sleep_quality_score', None), '/100')}
- Sleep stages: deep {_val(getattr(bio, 'deep_minutes', None), 'min')}, REM {_val(getattr(bio, 'rem_minutes', None), 'min')}, light {_val(getattr(bio, 'light_minutes', None), 'min')}, wake {_val(getattr(bio, 'wake_minutes', None), 'min')}
- Weight: {weight_label} ({weight_lbs_label}), 7-day avg: {_val(avg_weight)}
- Body fat: {fat_label}, Muscle mass: {muscle_label}
{body_comp_trends}
LAST 3 SESSIONS
{sessions_text}

EXERCISE TRENDS (last 3 sessions per exercise)
{exercise_trends or "No multi-session trend data yet"}
{prs_section}
TODAY'S PLAN
{plan_text}
{cardio_section}
Please give me today's morning brief."""


# ---------------------------------------------------------------------------
# 5. Claude API call
# ---------------------------------------------------------------------------

def call_claude(system_prompt: str, user_prompt: str) -> tuple[str, str]:
    """Call the Claude API and return (response_text, stop_reason).

    stop_reason is 'end_turn' for normal completion or 'max_tokens' if truncated.
    Uses model, temperature, and max_tokens from config.yaml (via config.py).
    """
    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)

    message = client.messages.create(
        model=config.CLAUDE_MODEL,
        max_tokens=config.CLAUDE_MAX_TOKENS,
        temperature=config.CLAUDE_TEMPERATURE,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )

    return message.content[0].text, message.stop_reason


# ---------------------------------------------------------------------------
# 6. Response validation, weight overrides, and fallback
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BriefValidation:
    """Result of validating a Claude brief response."""

    is_valid: bool
    brief_text: str
    missing_sections: list[str]
    hallucinated_exercises: list[str]
    weight_overrides: dict[str, str]  # {exercise_name: "corrected line"}
    truncated: bool
    warnings: list[str]


@dataclass(frozen=True)
class BriefResult:
    """Final brief output with source tracking."""

    text: str
    source: str  # "claude", "claude_retry", or "fallback"
    validation: BriefValidation | None


# Section patterns: maps normalized name to regex alternatives
_SECTION_PATTERNS: dict[str, re.Pattern] = {
    "readiness": re.compile(r"#+\s*readiness", re.IGNORECASE),
    "session": re.compile(
        r"#+\s*(?:today'?s?\s+session|session|workout)", re.IGNORECASE
    ),
    "recomp": re.compile(
        r"#+\s*(?:body\s+recomp|recomp)", re.IGNORECASE
    ),
    "coaching": re.compile(
        r"#+\s*(?:one\s+coaching\s+note|coaching\s+note|coaching)", re.IGNORECASE
    ),
    "daily_targets": re.compile(
        r"#+\s*daily\s+targets?", re.IGNORECASE
    ),
}

_REQUIRED_SECTIONS = ["readiness", "session", "recomp", "coaching"]


def _parse_sections(brief_text: str) -> dict[str, str]:
    """Parse brief text into normalized section name -> content mapping."""
    found: dict[str, tuple[int, str]] = {}  # name -> (position, content)

    for name, pattern in _SECTION_PATTERNS.items():
        match = pattern.search(brief_text)
        if match:
            found[name] = (match.start(), name)

    if not found:
        return {}

    # Sort by position to extract content between sections
    ordered = sorted(found.items(), key=lambda x: x[1][0])
    result: dict[str, str] = {}

    for i, (name, (pos, _)) in enumerate(ordered):
        # Find end of header line
        header_end = brief_text.index("\n", pos) if "\n" in brief_text[pos:] else len(brief_text)
        # Content runs until next section or end
        if i + 1 < len(ordered):
            next_pos = ordered[i + 1][1][0]
            content = brief_text[header_end:next_pos].strip()
        else:
            content = brief_text[header_end:].strip()
        result[name] = content

    return result


def detect_hallucinated_exercises(
    brief_text: str,
    valid_exercises: list[str],
) -> list[str]:
    """Find exercise names in the brief that aren't in the user's program."""
    if not valid_exercises:
        return []

    # Extract exercise-like patterns
    bold_items = re.findall(r"\*\*([^*]+)\*\*", brief_text)
    list_items = re.findall(r"^[-*]\s+([^:]+):", brief_text, re.MULTILINE)

    # Combine and deduplicate
    mentioned = set()
    for item in bold_items + list_items:
        item = item.strip().strip("*:").strip()
        if len(item) < 3:
            continue
        # Filter out section headers and non-exercise terms
        # Normalize hyphens to spaces for matching
        item_normalized = item.lower().replace("-", " ")
        non_exercise_words = {
            "readiness", "session", "recomp", "coaching", "targets",
            "note", "pulse", "today", "workout", "brief",
            "training day", "rest day", "hydration", "steps", "water",
            "calories", "protein", "carbs", "fat", "macro", "cal",
            "maintenance", "focus", "full body", "deload",
            "data gap", "alert", "recovery", "sleep", "hrv",
        }
        if any(hw in item_normalized for hw in non_exercise_words):
            continue
        mentioned.add(item)

    # Check each mentioned item against valid exercises using substring match
    valid_lower = [v.lower() for v in valid_exercises]
    hallucinated = []
    for item in mentioned:
        item_lower = item.lower()
        matched = False
        for valid in valid_lower:
            if valid in item_lower or item_lower in valid:
                matched = True
                break
        if not matched:
            hallucinated.append(item)

    return sorted(hallucinated)


def apply_weight_overrides(
    brief_text: str,
    engine_targets: dict[str, dict],
) -> tuple[str, dict[str, str]]:
    """Replace Claude's weight/rep numbers with engine-computed values.

    Args:
        brief_text: Claude's response text.
        engine_targets: {exercise_name: {"weight_lbs": float|None, "reps": int, "sets": int}}

    Returns:
        (modified_text, overrides_applied) where overrides_applied maps
        exercise name to the corrected prescription string.
    """
    if not engine_targets:
        return brief_text, {}

    overrides: dict[str, str] = {}
    lines = brief_text.split("\n")
    weight_pattern = re.compile(r"(\d+(?:\.\d+)?)\s*(?:lb|lbs|pounds?)", re.IGNORECASE)

    for exercise_name, targets in engine_targets.items():
        engine_weight = targets.get("weight_lbs")
        if engine_weight is None:
            continue  # bodyweight exercise, skip

        ex_lower = exercise_name.lower()
        for i, line in enumerate(lines):
            line_lower = line.lower()
            if ex_lower not in line_lower and line_lower not in ex_lower:
                # Try substring match (exercise name contains line text or vice versa)
                # But we need the exercise name to appear in the line
                if not any(word in line_lower for word in ex_lower.split() if len(word) > 3):
                    continue

            match = weight_pattern.search(line)
            if match:
                claude_weight = float(match.group(1))
                if abs(claude_weight - engine_weight) > 5.0:
                    corrected_line = line[:match.start(1)] + str(engine_weight) + line[match.end(1):]
                    lines[i] = corrected_line
                    overrides[exercise_name] = corrected_line.strip()

    return "\n".join(lines), overrides


def validate_brief(
    brief_text: str,
    stop_reason: str,
    valid_exercises: list[str],
    engine_targets: dict[str, dict],
) -> BriefValidation:
    """Validate Claude's response against expected structure and data."""
    warnings: list[str] = []

    # 1. Section check
    sections = _parse_sections(brief_text)
    missing = [s for s in _REQUIRED_SECTIONS if s not in sections]
    if missing:
        warnings.append(f"Missing sections: {', '.join(missing)}")

    # 2. Truncation check
    truncated = stop_reason == "max_tokens"
    if truncated:
        warnings.append("Response was truncated (hit max_tokens)")

    # 3. Hallucination check
    hallucinated = detect_hallucinated_exercises(brief_text, valid_exercises)
    if hallucinated:
        warnings.append(f"Hallucinated exercises: {', '.join(hallucinated)}")

    # 4. Weight override check (always applied, but don't block on it)
    _, weight_overrides = apply_weight_overrides(brief_text, engine_targets)
    if weight_overrides:
        warnings.append(f"Weight overrides needed for {len(weight_overrides)} exercises")

    is_valid = not missing and not truncated and not hallucinated

    return BriefValidation(
        is_valid=is_valid,
        brief_text=brief_text,
        missing_sections=missing,
        hallucinated_exercises=hallucinated,
        weight_overrides=weight_overrides,
        truncated=truncated,
        warnings=warnings,
    )


def build_fallback_brief(
    readiness,  # ReadinessResult
    session_plan_text: str,
    body_comp_summary: str,
    engine_targets: dict[str, dict],
) -> str:
    """Build a template-based brief when Claude validation fails twice."""
    return f"""\
## Readiness

{readiness.status.value.upper()} -- {readiness.reasoning}

## Today's Session

{session_plan_text}

## Daily Targets

- **Training day**: ~1,850 cal | 125g protein, 180g carbs, 65g fat
- **Rest day**: ~1,400 cal | 130g protein, 100g carbs, 55g fat
- Water: 2.5L | Steps: 8,000+

## Body Recomp Pulse

{body_comp_summary}

## One Coaching Note

Focus on controlled negatives on your heaviest compound today — time under tension drives recomp gains even at maintenance loads."""


def generate_brief(
    system_prompt: str,
    user_prompt: str,
    valid_exercises: list[str],
    engine_targets: dict[str, dict],
    readiness,  # ReadinessResult
    session_plan_text: str,
    body_comp_summary: str,
) -> BriefResult:
    """Generate brief with validation, retry, and fallback.

    Flow:
    1. Call Claude -> validate -> if valid, apply overrides and return
    2. If invalid, build stricter prompt with validation feedback, retry
    3. If still invalid, return template fallback from engine data
    """
    # Attempt 1
    text, stop_reason = call_claude(system_prompt, user_prompt)
    validation = validate_brief(text, stop_reason, valid_exercises, engine_targets)
    logger.debug("Attempt 1 — valid=%s, missing=%s, hallucinated=%s, truncated=%s",
                 validation.is_valid, validation.missing_sections,
                 validation.hallucinated_exercises, validation.truncated)

    if validation.is_valid:
        overridden_text, _ = apply_weight_overrides(text, engine_targets)
        return BriefResult(
            text=overridden_text,
            source="claude",
            validation=validation,
        )

    # Attempt 2: stricter prompt
    retry_additions = []
    if validation.missing_sections:
        missing_str = ", ".join(validation.missing_sections)
        retry_additions.append(
            f"CRITICAL: Your response MUST include these sections: {missing_str}. "
            "Use the EXACT headers: ## Readiness, ## Today's Session, "
            "## Daily Targets, ## Body Recomp Pulse, ## One Coaching Note"
        )
    if validation.hallucinated_exercises:
        hallucinated_str = ", ".join(validation.hallucinated_exercises)
        valid_str = ", ".join(valid_exercises)
        retry_additions.append(
            f"CRITICAL: You mentioned exercises not in the user's program: "
            f"{hallucinated_str}. Use ONLY these exercises: {valid_str}"
        )
    if validation.truncated:
        retry_additions.append(
            "CRITICAL: Be MORE concise. Each section: 2-3 sentences max. "
            "One line per exercise."
        )

    stricter_prompt = user_prompt + "\n\n" + "\n\n".join(retry_additions)
    text2, stop_reason2 = call_claude(system_prompt, stricter_prompt)
    validation2 = validate_brief(text2, stop_reason2, valid_exercises, engine_targets)
    logger.debug("Attempt 2 — valid=%s, missing=%s, hallucinated=%s, truncated=%s",
                 validation2.is_valid, validation2.missing_sections,
                 validation2.hallucinated_exercises, validation2.truncated)

    if validation2.is_valid:
        overridden_text2, _ = apply_weight_overrides(text2, engine_targets)
        return BriefResult(
            text=overridden_text2,
            source="claude_retry",
            validation=validation2,
        )

    # Fallback: template from engine data
    return BriefResult(
        text=build_fallback_brief(readiness, session_plan_text, body_comp_summary, engine_targets),
        source="fallback",
        validation=validation2,
    )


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

    # Sleep upgrade: yellow HRV (60ms, avg 63ms = 95%) + optimal absolute HRV + excellent sleep -> green
    r7 = compute_readiness(60.0, [63.0] * 14, sleep_hours=7.2, sleep_efficiency=90, sleep_quality_score=96)
    print(f"Upg:  {r7.status.value} | {r7.reasoning}")
    assert r7.base_status == ReadinessStatus.YELLOW, f"Expected yellow base, got {r7.base_status}"
    assert r7.status == ReadinessStatus.GREEN, f"Expected green after upgrade, got {r7.status}"
    assert r7.sleep_modifier_applied
    print("  PASSED: Yellow HRV + optimal zone + excellent sleep -> upgraded to green")

    # No upgrade when HRV is below optimal zone (e.g., 40ms)
    r8 = compute_readiness(40.0, [43.0] * 14, sleep_hours=7.5, sleep_quality_score=95)
    print(f"NoUp: {r8.status.value} | {r8.reasoning}")
    assert r8.status == ReadinessStatus.YELLOW, f"Expected yellow (no upgrade, HRV too low), got {r8.status}"
    print("  PASSED: Yellow HRV + below optimal zone -> stays yellow despite good sleep")

    # No upgrade when sleep quality is mediocre
    r9 = compute_readiness(55.0, [58.0] * 14, sleep_hours=6.5, sleep_quality_score=70)
    print(f"NoUp2: {r9.status.value} | {r9.reasoning}")
    assert r9.status == ReadinessStatus.YELLOW, f"Expected yellow (no upgrade, sleep only 70), got {r9.status}"
    print("  PASSED: Yellow HRV + optimal zone but mediocre sleep -> stays yellow")

    # Frozen — should raise
    try:
        r.status = ReadinessStatus.RED  # type: ignore[misc]
        assert False, "Should have raised FrozenInstanceError"
    except AttributeError:
        print("Frozen: OK")

    print("\nAll readiness tests passed")

    # -----------------------------------------------------------------------
    # Coaching engine smoke tests
    # -----------------------------------------------------------------------
    from datetime import date as _date

    # Test progressive overload with config exercises
    exercises = config.SESSIONS[sorted(config.SESSIONS.keys(), key=str)[0]]["exercises"]
    # Pick exercises that have progression_lbs (skip bodyweight ones)
    weight_exercises = [e for e in exercises if e.get("progression_lbs", 0) > 0]

    # Build sample last_sets for those exercises
    last_sets: dict[str, list[dict]] = {}
    for ex in weight_exercises[:2]:
        last_sets[ex["name"]] = [{"weight_kg": 81.6, "reps": 5, "set_type": "normal"}]

    targets = compute_overload_targets(weight_exercises[:2], last_sets, None)
    print(f"\nOverload targets ({len(targets)}):")
    for t in targets:
        print(f"  {t.reasoning}")
    assert len(targets) == 2
    assert targets[0].target_weight_lbs is not None, "Should have computed target"

    # Test with no previous data
    no_data_targets = compute_overload_targets(weight_exercises[:1], {}, None)
    assert no_data_targets[0].target_weight_kg is None, "No data should produce no target"
    assert "baseline" in no_data_targets[0].reasoning.lower() or "first" in no_data_targets[0].reasoning.lower()
    print(f"  No data: {no_data_targets[0].reasoning}")

    # Test stall detection -- genuine stall requires failure (reps dropping across sets)
    stall_history = {
        weight_exercises[0]["name"]: [
            {"best_weight_kg": 81.6, "best_reps": 5, "volume": 408.0},
            {"best_weight_kg": 81.6, "best_reps": 5, "volume": 408.0},
            {"best_weight_kg": 81.6, "best_reps": 5, "volume": 408.0},
        ]
    }
    # Genuine stall: flat weight+reps + reps dropping across sets in last session (failure)
    stall_sets_with_failure = {
        weight_exercises[0]["name"]: [
            {"weight_kg": 81.6, "reps": 8, "set_type": "normal"},
            {"weight_kg": 81.6, "reps": 7, "set_type": "normal"},
            {"weight_kg": 81.6, "reps": 5, "set_type": "normal"},  # dropped 3 from first -> failure
        ]
    }
    stall_targets = compute_overload_targets(
        weight_exercises[:1], stall_sets_with_failure, stall_history,
    )
    print(f"  Stall (genuine): {stall_targets[0].reasoning}")
    assert stall_targets[0].stalled, "Should detect genuine stall (flat + failure)"
    assert stall_targets[0].auto_deloaded, "Should auto-deload on genuine stall"
    assert stall_targets[0].target_weight_kg is not None
    assert stall_targets[0].target_weight_kg < 81.6, "Deloaded weight should be less than last"

    # --- New stall scenario tests (smarter progressive overload) ---

    # Scenario A: Stall with top-of-range reps in stall window -> INCREASE (not deload)
    # User hit max_reps in at least one of the last 3 sessions but weight didn't change
    ex_with_range = None
    for e in weight_exercises:
        if "-" in e.get("rep_range", ""):
            ex_with_range = e
            break
    if ex_with_range is not None:
        top_of_range_max = int(ex_with_range["rep_range"].split("-")[-1])
        stall_top_history = {
            ex_with_range["name"]: [
                {"best_weight_kg": 81.6, "best_reps": top_of_range_max, "volume": 81.6 * top_of_range_max},  # hit top!
                {"best_weight_kg": 81.6, "best_reps": top_of_range_max - 1, "volume": 0},
                {"best_weight_kg": 81.6, "best_reps": top_of_range_max - 1, "volume": 0},
            ]
        }
        stall_top_sets = {
            ex_with_range["name"]: [
                {"weight_kg": 81.6, "reps": top_of_range_max, "set_type": "normal"},
                {"weight_kg": 81.6, "reps": top_of_range_max, "set_type": "normal"},
                {"weight_kg": 81.6, "reps": top_of_range_max, "set_type": "normal"},
            ]
        }
        stall_top_targets = compute_overload_targets(
            [ex_with_range], stall_top_sets, stall_top_history,
        )
        print(f"  Stall+top-of-range: {stall_top_targets[0].reasoning}")
        assert not stall_top_targets[0].auto_deloaded, "Should NOT deload when top-of-range hit in stall window"
        assert "INCREASE" in stall_top_targets[0].reasoning, "Should recommend INCREASE when top-of-range hit"
        print("  PASSED: Stall + top-of-range -> INCREASE (not deload)")

    # Scenario B: Genuine stall (flat weight+reps + failure in last session) -> deload
    # Already covered by the updated stall test above, but verify reasoning explicitly
    assert "deload" in stall_targets[0].reasoning.lower(), "Genuine stall should mention deload in reasoning"
    print("  PASSED: Genuine stall (flat + failure) -> deload")

    # Scenario C: Stall with no failure (flat reps, consistent sets) -> repeat, no deload
    stall_no_failure_sets = {
        weight_exercises[0]["name"]: [
            {"weight_kg": 81.6, "reps": 6, "set_type": "normal"},
            {"weight_kg": 81.6, "reps": 6, "set_type": "normal"},
            {"weight_kg": 81.6, "reps": 6, "set_type": "normal"},  # consistent, no failure
        ]
    }
    stall_no_fail_history = {
        weight_exercises[0]["name"]: [
            {"best_weight_kg": 81.6, "best_reps": 6, "volume": 489.6},
            {"best_weight_kg": 81.6, "best_reps": 6, "volume": 489.6},
            {"best_weight_kg": 81.6, "best_reps": 6, "volume": 489.6},
        ]
    }
    stall_no_fail_targets = compute_overload_targets(
        weight_exercises[:1], stall_no_failure_sets, stall_no_fail_history,
    )
    print(f"  Stall+no-failure: {stall_no_fail_targets[0].reasoning}")
    assert not stall_no_fail_targets[0].auto_deloaded, "Should NOT deload when no failure detected"
    assert not stall_no_fail_targets[0].stalled, "Should NOT be marked stalled when no failure"
    print("  PASSED: Stall + no failure -> repeat (keep pushing, no deload)")

    # Test bodyweight / string progression exercise
    bw_exercises = [e for e in exercises if e.get("progression_lbs", 0) == 0 and "progression" in e]
    if bw_exercises:
        bw_targets = compute_overload_targets(bw_exercises[:1], {}, None)
        print(f"  BW: {bw_targets[0].reasoning}")
        assert bw_targets[0].increment_lbs == 0

    # Test _match_session_key
    first_key = str(sorted(config.SESSIONS.keys(), key=str)[0])
    first_name = config.SESSIONS[sorted(config.SESSIONS.keys(), key=str)[0]]["name"]
    matched = _match_session_key(first_name, config.SESSIONS)
    assert matched == first_key, f"Expected '{first_key}', got '{matched}'"
    print(f"\n  Title match: '{first_name}' -> key '{matched}'")

    # Substring match
    matched2 = _match_session_key(first_name + " (updated)", config.SESSIONS)
    assert matched2 == first_key, f"Substring match failed: got '{matched2}'"
    print(f"  Substring: '{first_name} (updated)' -> key '{matched2}'")

    # No match
    assert _match_session_key("Random Workout", config.SESSIONS) is None
    print("  No match: 'Random Workout' -> None")

    # Test determine_today_plan - workout day (2 days ago)
    plan = determine_today_plan(
        last_session_title=first_name,
        last_session_date=_date.today() - timedelta(days=2),
        sessions=config.SESSIONS,
        readiness_status="green",
        exercise_last_sets=last_sets,
    )
    print(f"\nToday's plan: {'rest' if plan.is_rest_day else plan.session_key}")
    print(f"  Reasoning: {plan.reasoning}")
    assert not plan.is_rest_day
    # Should rotate to next session
    expected_next = _rotate_session_key(first_key, config.SESSIONS)
    assert plan.session_key == expected_next, f"Expected '{expected_next}', got '{plan.session_key}'"

    # Test rest day (trained yesterday)
    plan2 = determine_today_plan(
        last_session_title=first_name,
        last_session_date=_date.today() - timedelta(days=1),
        sessions=config.SESSIONS,
        readiness_status="yellow",
    )
    print(f"\nYesterday plan: {'rest' if plan2.is_rest_day else plan2.session_key}")
    print(f"  Reasoning: {plan2.reasoning}")
    assert plan2.is_rest_day
    assert plan2.tomorrow_session_key is not None
    assert plan2.rest_day_suggestion != ""

    # Test rest day (trained today)
    plan2b = determine_today_plan(
        last_session_title=first_name,
        last_session_date=_date.today(),
        sessions=config.SESSIONS,
        readiness_status="green",
    )
    assert plan2b.is_rest_day
    assert "already trained today" in plan2b.reasoning
    print(f"  Trained today: {plan2b.reasoning}")

    # Test red readiness deload
    plan3 = determine_today_plan(
        last_session_title=first_name,
        last_session_date=_date.today() - timedelta(days=3),
        sessions=config.SESSIONS,
        readiness_status="red",
        exercise_last_sets=last_sets,
    )
    print(f"\nRed plan: deload={plan3.is_deload_suggested}, deload_targets={len(plan3.deload_targets)}")
    print(f"  Reasoning: {plan3.reasoning}")
    assert plan3.is_deload_suggested
    assert len(plan3.deload_targets) > 0
    # Verify deload targets are ~70% of normal
    if plan3.targets and plan3.deload_targets:
        for nt, dt in zip(plan3.targets, plan3.deload_targets):
            if nt.target_weight_kg is not None and dt.target_weight_kg is not None:
                ratio = dt.target_weight_kg / nt.target_weight_kg
                assert 0.65 <= ratio <= 0.75, f"Deload ratio {ratio} not ~70%"
        print("  Deload targets verified at ~70% of normal")

    # Test no history (first workout ever)
    plan4 = determine_today_plan(
        last_session_title=None,
        last_session_date=None,
        sessions=config.SESSIONS,
        readiness_status="green",
    )
    assert not plan4.is_rest_day
    assert plan4.session_key == first_key, f"No history should start at first session"
    print(f"\nFirst ever: session={plan4.session_key}, rest={plan4.is_rest_day}")

    # Test frozen dataclasses
    try:
        plan.is_rest_day = True  # type: ignore[misc]
        assert False, "SessionPlan should be frozen"
    except AttributeError:
        print("SessionPlan frozen: OK")

    try:
        targets[0].stalled = True  # type: ignore[misc]
        assert False, "ExerciseTarget should be frozen"
    except AttributeError:
        print("ExerciseTarget frozen: OK")

    print("\nAll coaching engine tests passed")
