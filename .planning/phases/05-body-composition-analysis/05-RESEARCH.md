# Phase 5: Body Composition Analysis - Research

**Researched:** 2026-03-05
**Domain:** Python numerical computation on body composition time-series data
**Confidence:** HIGH

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- Flag both rapid weight loss AND rapid weight gain at symmetric 1% body weight per week threshold
- Flags include a human-readable explanation, e.g., "RAPID_LOSS: -1.2% BW this week (threshold: 1%)"
- Format: flag enum/label + explanation string (not just a boolean)
- 7-day rolling average as the primary window
- Weekly rate of change compares current 7-day average to previous 7-day average
- Separate trend label for each metric (weight, body fat %, muscle mass)

### Claude's Discretion
- **Body fat % flagging**: Whether body fat % rate of change gets its own threshold flag, or just trend labels
- **Muscle mass flagging**: Whether muscle mass drops get their own alert threshold
- **Calculation method**: Week-over-week average comparison vs linear regression slope
- **Data gap handling**: Whether to use available-data-only or carry-forward for missing weigh-in days
- **Minimum data threshold**: How many readings in 7 days before showing "limited data" note
- **Longer-term window**: Whether to add a 30-day trend alongside 7-day
- **Trend granularity**: 3 labels vs 5 labels
- **Stability band**: What % change per week counts as "stable"
- **Streak duration**: Whether trend labels include how long the trend has been going
- **Recomp pattern detection**: Whether to pre-compute pattern labels or let Claude interpret
- **Goal comparison**: Whether to compare against user-defined targets in config.yaml
- **Output content**: Whether analysis output bundles raw values with computed trends
- **Pipeline placement**: Where analyze_body_composition() lives

### Deferred Ideas (OUT OF SCOPE)
None -- discussion stayed within phase scope.
</user_constraints>

## Summary

This phase adds body composition analysis (rolling averages, rate of change, trend flags) on top of Withings data already fetched in Phase 3. The implementation is pure Python computation with no new external dependencies. All needed data structures (BodyComposition dataclass, config thresholds) already exist in the codebase.

The primary challenge is fetching 14 days of historical Withings data (current fetcher only gets single-day data) and computing meaningful trends from sparse, irregular weigh-in data (users don't weigh in every day). The analysis function should live in `engine.py` alongside `compute_readiness()`, following the same pattern: take raw data in, return a structured dict out.

**Primary recommendation:** Build `analyze_body_composition()` in engine.py that takes a list of BodyComposition readings (14 days), computes 7-day rolling averages, week-over-week rate of change, trend labels, and alert flags. Add a multi-day Withings fetch helper in data_fetchers.py. Use 5-label trend granularity (rapid loss / losing / stable / gaining / rapid gain) since it aligns with the symmetric flagging thresholds.

## Standard Stack

### Core
No new libraries needed. This phase uses only Python stdlib.

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python stdlib | 3.12+ | `dataclasses`, `datetime`, `statistics` | Already in use; no external deps needed for averaging and rate-of-change math |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `enum` (stdlib) | - | Trend direction and flag enums | For type-safe trend labels and flag types |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Manual averaging | pandas/numpy | Massive overkill for averaging 7-14 float values; adds unnecessary dependency |
| Enum for trends | String constants | Enum is more robust, prevents typos, better IDE support |

**Installation:**
```bash
# No new packages needed
```

## Architecture Patterns

### Recommended Approach

The analysis function mirrors `compute_readiness()` -- a pure function that takes data in and returns a structured result.

### Data Flow
```
data_fetchers.py                    engine.py                      engine.py
fetch_withings_history(14 days) --> analyze_body_composition() --> build_user_prompt()
  returns List[BodyComposition]       returns BodyCompAnalysis         formats for Claude
```

### Key Design Decisions (Discretion Recommendations)

**Calculation method: Week-over-week average comparison (not linear regression).**
Rationale: Simpler, more explainable, matches the user's locked decision of "current 7-day avg vs previous 7-day avg." Linear regression adds complexity for marginal benefit with only 7-14 data points.

**Data gap handling: Use available data only (no carry-forward).**
Rationale: Carry-forward creates false precision. If user only weighed in 3 times in 7 days, average those 3 readings. This is honest and matches the roadmap requirement ("use available data with note").

**Minimum data threshold: 2 readings in a 7-day window.**
Rationale: 1 reading is just a single data point (not an average). With 2+, you at least have some smoothing. Below 2, flag "limited data."

**Trend granularity: 5 labels.**
Use `RAPID_LOSS / LOSING / STABLE / GAINING / RAPID_GAIN`. This aligns naturally with the symmetric 1% flagging thresholds and gives Claude richer context.

**Stability band: +/- 0.3% body weight per week.**
Rationale: Day-to-day weight fluctuations of 0.5-1kg are normal (water, food timing). A 0.3% threshold (roughly 0.25kg/week for an 80kg person) filters noise while catching real trends.

**Body fat % flagging: Trend labels only, no threshold flag.**
Rationale: Body fat % from consumer scales (including Withings) has significant measurement error (+/- 3-5%). Flagging rate of change on an already noisy metric creates false alarms. Trend labels are useful directional signals; threshold alerts would be misleading.

**Muscle mass flagging: Trend labels only, no threshold flag.**
Same rationale as body fat % -- bioimpedance muscle mass is too noisy for threshold alerts. Let Claude interpret the trend.

**Recomp pattern detection: Let Claude interpret.**
Rationale: Pre-computing labels like "recomping" requires defining arbitrary thresholds on already noisy data. Claude can interpret "weight stable + fat trending down + muscle trending up = recomp" better from raw trends.

**Goal comparison: Skip for now.**
Rationale: No goal targets exist in config.yaml yet. Adding config schema changes is scope creep. The trend data alone is valuable.

**Longer-term window: Skip 30-day for now.**
Rationale: The 7-day window satisfies both BODY-01 and BODY-02 requirements. Adding 30-day increases API calls (30+ days of Withings data) and complexity. Can be added later.

**Streak duration: Skip.**
Rationale: Adds complexity without clear benefit for the Claude prompt. The trend label itself is sufficient.

**Output content: Bundle raw latest values WITH computed trends.**
Rationale: build_user_prompt() needs both the latest weight/fat/muscle values AND the trend analysis. One return object is cleaner than two separate calls.

**Pipeline placement: engine.py.**
Rationale: Follows the established pattern (compute_readiness is in engine.py). Analysis is computation, not data fetching.

### Output Data Structure

```python
from dataclasses import dataclass
from enum import Enum

class TrendDirection(str, Enum):
    RAPID_LOSS = "rapid_loss"
    LOSING = "losing"
    STABLE = "stable"
    GAINING = "gaining"
    RAPID_GAIN = "rapid_gain"

class AlertFlag(str, Enum):
    RAPID_LOSS = "RAPID_LOSS"
    RAPID_GAIN = "RAPID_GAIN"

@dataclass(frozen=True)
class MetricTrend:
    current_avg: float | None        # 7-day rolling average
    previous_avg: float | None       # prior 7-day rolling average
    rate_of_change_pct: float | None # week-over-week % change
    direction: TrendDirection | None
    readings_count: int              # how many readings in current window
    limited_data: bool               # True if < minimum threshold

@dataclass(frozen=True)
class BodyCompAnalysis:
    # Latest raw values (for prompt)
    latest_weight_kg: float | None
    latest_fat_pct: float | None
    latest_muscle_kg: float | None
    latest_date: datetime | None
    is_stale: bool

    # Trend analysis per metric
    weight_trend: MetricTrend
    fat_trend: MetricTrend
    muscle_trend: MetricTrend

    # Alert flags (only for weight -- symmetric 1% threshold)
    alerts: list  # list of dicts: {"flag": AlertFlag, "message": str}

    # Overall data quality
    has_sufficient_data: bool
    data_note: str  # e.g., "Limited data: only 2 readings in past 7 days"
```

### Anti-Patterns to Avoid
- **Don't store computed trends in a file/database.** Recompute fresh each run from raw Withings data. This avoids stale state bugs.
- **Don't use carry-forward for missing days.** This creates false precision. Average what you have.
- **Don't threshold-flag body fat or muscle mass.** Consumer bioimpedance is too noisy for alerts -- trend labels only.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Rolling averages | Custom window logic | Simple list slicing + `statistics.mean()` | stdlib is sufficient for 7-14 floats |
| Enum labels | Magic strings | `enum.Enum` subclass | Prevents typos, enables pattern matching |
| Percentage change | Manual math | `((new - old) / old) * 100` | Standard formula, but handle division by zero |

**Key insight:** This is simple arithmetic on small datasets (7-14 floats max). No libraries needed -- just careful handling of edge cases (no data, single reading, division by zero).

## Common Pitfalls

### Pitfall 1: Withings Single-Day Fetcher
**What goes wrong:** Current `fetch_withings_body_composition()` only fetches one day. Analysis needs 14 days of history.
**Why it happens:** Phase 3 built the fetcher for "today's reading" use case.
**How to avoid:** Add a `fetch_withings_history(days=14)` function that queries a date range and returns `List[BodyComposition]` -- one per measurement group, not one per day (a day may have 0 or multiple weigh-ins).
**Warning signs:** Getting only 1 BodyComposition back when expecting 14 days.

### Pitfall 2: _parse_measuregrps Returns Only Latest
**What goes wrong:** Current `_parse_measuregrps()` does `max(measuregrps, key=...)` and returns only the latest group.
**Why it happens:** Designed for single-reading use case.
**How to avoid:** Add a `_parse_all_measuregrps()` that returns a list of BodyComposition objects, one per measurement group.

### Pitfall 3: Division by Zero on Rate of Change
**What goes wrong:** If previous_avg is 0 or None, rate_of_change_pct calculation crashes.
**Why it happens:** No data in the previous 7-day window.
**How to avoid:** Guard with `if previous_avg and previous_avg > 0` before computing. Return None for rate_of_change when previous window has no data.

### Pitfall 4: Multiple Weigh-ins Per Day
**What goes wrong:** User weighs in morning and evening; two readings for same day inflate the average.
**Why it happens:** Withings records every step-on.
**How to avoid:** When computing daily values, average multiple same-day readings into one value per day before computing the 7-day rolling average.

### Pitfall 5: Confusing "7-day average" Windows
**What goes wrong:** Off-by-one errors in date windowing. "Current 7 days" overlaps with "previous 7 days."
**Why it happens:** Ambiguous boundary definitions.
**How to avoid:** Define clearly: current window = days -6 to 0 (today), previous window = days -13 to -7. No overlap.

### Pitfall 6: Fat Ratio vs Fat Percentage
**What goes wrong:** Withings returns fat_ratio (e.g., 22.5 meaning 22.5%), but code calls it fat_pct. Confusion about units.
**Why it happens:** Withings API naming vs our field naming.
**How to avoid:** The existing BodyComposition already uses `fat_pct` consistently. Just be aware that the Withings "fat ratio" IS a percentage (not a 0-1 ratio).

## Code Examples

### Multi-Day Withings Fetch (new function needed)
```python
# data_fetchers.py
def fetch_withings_history(days: int = 14, target_date: date | None = None) -> list[BodyComposition]:
    """Fetch multiple days of Withings body composition data.

    Returns a list of BodyComposition objects, one per measurement group.
    Sorted by date ascending.
    """
    try:
        access_token = _ensure_valid_withings_token()
        target = target_date or date.today()

        end_dt = datetime.combine(target + timedelta(days=1), datetime.min.time())
        start_dt = datetime.combine(target - timedelta(days=days - 1), datetime.min.time())

        resp = requests.post(
            WITHINGS_MEASURE_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "action": "getmeas",
                "category": 1,
                "startdate": int(start_dt.timestamp()),
                "enddate": int(end_dt.timestamp()),
            },
        )
        resp.raise_for_status()
        result = resp.json()

        if result.get("status") != 0:
            raise RuntimeError(f"Withings API error: {result}")

        measuregrps = result.get("body", {}).get("measuregrps", [])
        if not measuregrps:
            return []

        # Parse each measurement group into a BodyComposition
        readings = []
        for grp in measuregrps:
            measure_date = datetime.fromtimestamp(grp["date"])
            values = {}
            for measure in grp.get("measures", []):
                mtype = measure.get("type")
                if mtype in MEASURE_TYPES:
                    values[MEASURE_TYPES[mtype]] = _decode_withings_value(
                        measure["value"], measure["unit"]
                    )
            readings.append(BodyComposition(
                date=measure_date,
                weight_kg=values.get("weight_kg"),
                fat_pct=values.get("fat_pct"),
                muscle_kg=values.get("muscle_kg"),
                bone_kg=values.get("bone_kg"),
            ))

        return sorted(readings, key=lambda r: r.date)

    except Exception as e:
        print(f"Withings history fetch error: {e}")
        return []
```

### Analysis Function Pattern (engine.py)
```python
# engine.py
from enum import Enum
from statistics import mean
from datetime import datetime, timedelta
from dataclasses import dataclass

class TrendDirection(str, Enum):
    RAPID_LOSS = "rapid_loss"
    LOSING = "losing"
    STABLE = "stable"
    GAINING = "gaining"
    RAPID_GAIN = "rapid_gain"

MIN_READINGS = 2  # Minimum readings for a window to be meaningful
STABILITY_BAND_PCT = 0.3  # +/- 0.3% per week = "stable"

def _compute_metric_trend(
    current_values: list[float],
    previous_values: list[float],
    rapid_threshold_pct: float | None = None,
) -> MetricTrend:
    """Compute trend for a single metric across two 7-day windows."""
    current_avg = mean(current_values) if current_values else None
    previous_avg = mean(previous_values) if previous_values else None
    limited = len(current_values) < MIN_READINGS

    rate = None
    direction = None

    if current_avg is not None and previous_avg is not None and previous_avg > 0:
        rate = ((current_avg - previous_avg) / previous_avg) * 100

        if rapid_threshold_pct and rate <= -rapid_threshold_pct:
            direction = TrendDirection.RAPID_LOSS
        elif rate < -STABILITY_BAND_PCT:
            direction = TrendDirection.LOSING
        elif rate > rapid_threshold_pct if rapid_threshold_pct else rate > STABILITY_BAND_PCT:
            direction = TrendDirection.RAPID_GAIN if rapid_threshold_pct and rate >= rapid_threshold_pct else TrendDirection.GAINING
        else:
            direction = TrendDirection.STABLE

    return MetricTrend(
        current_avg=round(current_avg, 2) if current_avg else None,
        previous_avg=round(previous_avg, 2) if previous_avg else None,
        rate_of_change_pct=round(rate, 2) if rate else None,
        direction=direction,
        readings_count=len(current_values),
        limited_data=limited,
    )


def analyze_body_composition(
    readings: list,  # List[BodyComposition]
    threshold_pct: float = 1.0,  # from config.MAX_WEEKLY_WEIGHT_LOSS_PCT
) -> BodyCompAnalysis:
    """Analyze body composition trends from historical Withings readings.

    Expects 14 days of readings. Computes 7-day rolling averages,
    week-over-week rate of change, trend directions, and alert flags.
    """
    today = datetime.now()
    day_7_ago = today - timedelta(days=7)

    # Split into current (0-6 days ago) and previous (7-13 days ago) windows
    # Average multiple same-day readings first
    # ... (implementation detail)
```

### Alert Flag Generation
```python
def _generate_alerts(weight_trend: MetricTrend, threshold_pct: float) -> list[dict]:
    """Generate human-readable alert flags for weight rate of change."""
    alerts = []
    rate = weight_trend.rate_of_change_pct

    if rate is None:
        return alerts

    if rate <= -threshold_pct:
        alerts.append({
            "flag": "RAPID_LOSS",
            "message": f"RAPID_LOSS: {rate:+.1f}% BW this week (threshold: {threshold_pct}%)",
        })
    elif rate >= threshold_pct:
        alerts.append({
            "flag": "RAPID_GAIN",
            "message": f"RAPID_GAIN: {rate:+.1f}% BW this week (threshold: {threshold_pct}%)",
        })

    return alerts
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Single-day Withings fetch | Need multi-day fetch for analysis | This phase | Must add fetch_withings_history() |
| Raw values in prompt | Computed trends + raw values | This phase | Richer Claude context |

**Existing infrastructure that this phase builds on:**
- `BodyComposition` dataclass (Phase 3)
- `config.MAX_WEEKLY_WEIGHT_LOSS_PCT` (already in config)
- `compute_readiness()` pattern in engine.py (same structure to follow)
- `build_user_prompt()` already has weight/fat/muscle placeholders

## Open Questions

1. **Withings API rate limits for 14-day range query**
   - What we know: Single `getmeas` call with startdate/enddate should return all measurements in range
   - What's unclear: Whether Withings paginates large result sets
   - Recommendation: Test with actual API; 14 days of daily weigh-ins is only ~14 records, well within any reasonable limit

2. **How build_user_prompt() should change**
   - What we know: Currently uses `getattr(bio, "weight_kg", None)` etc. for raw values
   - What's unclear: Exact prompt format for trend data (this is a Phase 6 concern for prompt integration)
   - Recommendation: This phase should output the BodyCompAnalysis struct; updating build_user_prompt() to consume it can be a task in this phase or deferred to Phase 6

## Sources

### Primary (HIGH confidence)
- Codebase inspection: engine.py, data_fetchers.py, config.py, config.example.yaml -- direct code review
- CONTEXT.md: User decisions and discretion areas

### Secondary (MEDIUM confidence)
- Withings API behavior: Based on existing fetch_withings_body_composition() implementation and Withings API documentation patterns already used in Phase 3

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- no new libraries, pure Python stdlib
- Architecture: HIGH -- follows established compute_readiness() pattern in engine.py
- Pitfalls: HIGH -- identified from direct codebase inspection (single-day fetcher, _parse_measuregrps limitation)
- Computation logic: HIGH -- simple arithmetic (averages, percentages), well-understood domain

**Research date:** 2026-03-05
**Valid until:** 2026-04-05 (stable -- no external dependencies to go stale)
