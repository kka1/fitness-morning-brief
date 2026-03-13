# Phase 15: Zone 2 Cardio & Sauna - Research

**Researched:** 2026-03-13
**Domain:** Fitbit activity API, Karvonen HR formula, cardio recommendation engine
**Confidence:** HIGH

## Summary

This phase adds zone 2 cardio recommendations on rest days and optional sauna suggestions. The implementation involves three main areas: (1) fetching completed cardio sessions from the Fitbit Activity Log API to track weekly sessions, (2) computing personalized zone 2 HR targets via the Karvonen formula using age from config and resting HR from Fitbit, and (3) extending the existing prompt/engine to include cardio recommendations gated by readiness and weekly session count.

The codebase already has all the infrastructure needed. The `data_fetchers.py` already uses `client.make_request(url)` for direct Fitbit API calls, `engine.py` has the `SessionPlan` dataclass and `determine_today_plan()` function that handles rest days, and `config.py` loads from `config.yaml`. The work is primarily: new config keys, a new Fitbit fetch function, a new cardio planning function, and prompt/system prompt updates.

**Primary recommendation:** Build a `CardioState` dataclass and `compute_cardio_plan()` function in `engine.py` that takes readiness, weekly cardio count, ramp-up week, and RHR to produce a complete cardio recommendation (or None if not applicable). Feed this into the existing prompt builder alongside `SessionPlan`.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- HR target shown as range only (e.g., "Keep HR between 124-138 bpm") -- no percentage or formula context
- Cardio section lives inside the existing "Today's Session" section -- on rest days, this becomes the cardio recommendation instead of a lifting prescription
- No mention of cardio on training days -- lifting days focus purely on lifting
- Claude picks modalities contextually based on readiness, recent history, and whatever reasoning is relevant
- High-intensity modalities (stairmaster, outdoor run) excluded on yellow readiness -- only available on green days
- All configured modalities: treadmill, walking pad + weighted vest, outdoor run, elliptical, stairmaster
- Completed cardio sessions detected from Fitbit logged workouts (not Strong/Hevy)
- Week boundary: Monday to Sunday (calendar week, counter resets every Monday)
- 4-week ramp schedule: week 1-2 -> 1 session/week, week 3-4 -> 2 sessions/week, then up to 3/week
- If user misses the target sessions in a ramp-up week, repeat that week (conservative -- don't advance until target is met)
- Post-ramp: readiness-gated weekly cap -- 2/week if mostly yellow, 3/week if mostly green
- Sauna: suggested on any rest day, simple one-line nudge, no frequency tracking
- Sauna appears at the end of the cardio/session section as a recovery note
- Modality presentation: "Recommended: [primary] -- or: [alt1], [alt2]" format (not bullet list)
- Ramp-up is completion-gated, not time-gated

### Claude's Discretion
- Exact Karvonen formula implementation details
- How to determine "mostly yellow" vs "mostly green" for post-ramp cap
- Duration scaling specifics within the 45-min ceiling
- Cardio workout type detection from Fitbit activity logs

### Deferred Ideas (OUT OF SCOPE)
None -- discussion stayed within phase scope
</user_constraints>

## Standard Stack

### Core (already in project)
| Library | Purpose | Why Standard |
|---------|---------|--------------|
| python-fitbit | Fitbit API client with OAuth refresh | Already used for HRV, sleep, RHR, nutrition |
| anthropic | Claude API calls | Already used for brief generation |
| SQLite (workout_store.py) | Persistent state (ramp-up week tracking) | Already used for biometrics, nutrition, workouts |

### No New Dependencies
This phase requires zero new libraries. Everything is built on:
- `data_fetchers.py` pattern: `client.make_request(url)` for Fitbit endpoints
- `engine.py` pattern: dataclass + compute function + prompt integration
- `config.py` pattern: YAML config keys exposed as module constants
- `workout_store.py` pattern: SQLite table + store/get methods

## Architecture Patterns

### Recommended Changes by File

```
config.yaml / config.py      # New cardio config keys
data_fetchers.py              # New fetch_activity_log() function
engine.py                     # New CardioState, compute_cardio_plan(), prompt updates
workout_store.py              # New cardio_weekly table + ramp state methods
main.py                       # Wire cardio fetch + plan into pipeline
```

### Pattern 1: Fitbit Activity Log Fetch (data_fetchers.py)

**What:** New function to fetch recent activity logs from Fitbit and identify cardio sessions.
**When to use:** Every pipeline run, to count completed cardio sessions this week.

```python
# Endpoint: GET /1/user/-/activities/list.json
# Parameters: afterDate, sort=asc, limit=20, offset=0
# Response: { "activities": [ { "activityName": "Walk", "activityTypeId": 90013,
#             "duration": 1800000, "startTime": "2026-03-10T08:00:00",
#             "averageHeartRate": 130, "logType": "auto_detected" }, ... ] }

def fetch_activity_log(
    client: fitbit.Fitbit,
    after_date: date,
    limit: int = 20,
) -> list[dict]:
    """Fetch activity log entries from Fitbit after a given date.

    Returns list of activity dicts with activityName, duration (ms),
    startTime, averageHeartRate, logType, etc.
    """
    date_str = after_date.strftime("%Y-%m-%dT00:00:00")
    url = (
        f"https://api.fitbit.com/1/user/-/activities/list.json"
        f"?afterDate={date_str}&sort=asc&limit={limit}&offset=0"
    )
    resp = client.make_request(url)
    # Validate response shape
    if not isinstance(resp, dict):
        return []
    return resp.get("activities", [])
```

**Confidence:** HIGH -- matches the existing `client.make_request()` pattern used throughout `data_fetchers.py`.

### Pattern 2: Cardio Detection from Activity Logs

**What:** Identify which Fitbit-logged activities count as "cardio" sessions.
**Key insight:** Match by `activityName` against a configurable set of cardio activity names. The Fitbit API returns the activity name as a string (e.g., "Walk", "Treadmill", "Run", "Elliptical", "Stair Stepper").

```python
# Default cardio activity names to match against Fitbit logs
CARDIO_ACTIVITY_NAMES = {
    "walk", "treadmill", "run", "outdoor run", "elliptical",
    "stair stepper", "stairmaster", "cycling", "bike",
}

def is_cardio_activity(activity: dict, cardio_names: set[str] | None = None) -> bool:
    """Check if a Fitbit activity log entry is a cardio session."""
    names = cardio_names or CARDIO_ACTIVITY_NAMES
    activity_name = activity.get("activityName", "").lower()
    # Check for substring match (handles "Outdoor Run" matching "run")
    return any(name in activity_name for name in names)
```

**Confidence:** MEDIUM -- Activity names depend on how Fitbit categorizes them. The user should validate actual activity names from their Fitbit logs. The approach should be case-insensitive substring matching to be resilient.

**Recommendation for Claude's Discretion:** Use `activityName` string matching rather than `activityTypeId` numeric matching. Names are human-readable, debuggable, and configurable. Add a `cardio_activity_names` list to config.yaml so users can customize if needed.

### Pattern 3: Karvonen Formula (engine.py)

**What:** Compute personalized zone 2 HR range.
**Formula (verified from multiple sources):**

```python
def compute_zone2_hr(age: int, resting_hr: int) -> tuple[int, int]:
    """Compute zone 2 heart rate range using Karvonen formula.

    Zone 2 = 60-70% of Heart Rate Reserve (HRR).
    HRR = Max HR - Resting HR
    Target HR = Resting HR + (intensity% * HRR)

    Returns (low_bpm, high_bpm) tuple.
    """
    max_hr = 220 - age
    hrr = max_hr - resting_hr  # Heart Rate Reserve
    low = round(resting_hr + 0.60 * hrr)
    high = round(resting_hr + 0.70 * hrr)
    return (low, high)

# Example: age=32, RHR=62 -> max=188, HRR=126, zone2=(138, 150)
```

**Confidence:** HIGH -- Karvonen formula is well-established. Zone 2 at 60-70% HRR is the standard definition.

**Key data sources:** `age` comes from `config.USER_PROFILE["age"]`, `resting_hr` comes from `bio.resting_hr` (Fitbit data already fetched). If RHR is missing, use a default (e.g., 70 bpm) with a warning note in the brief.

### Pattern 4: CardioState + compute_cardio_plan() (engine.py)

**What:** Central function that combines all cardio logic into a single recommendation.

```python
@dataclass(frozen=True)
class CardioRecommendation:
    """Complete cardio recommendation for today."""
    should_recommend: bool          # False if training day, weekly cap hit, or red readiness
    hr_range: tuple[int, int] | None  # (low_bpm, high_bpm) from Karvonen
    duration_minutes: int | None    # Scaled by readiness, capped at 45
    primary_modality: str | None    # e.g., "Treadmill"
    alt_modalities: list[str]       # e.g., ["walking pad + weighted vest", "elliptical"]
    sessions_this_week: int         # Completed count
    weekly_cap: int                 # Current cap (1, 2, or 3)
    ramp_week: int                  # Current ramp-up week (1-4, then 0 = post-ramp)
    sauna_suggestion: bool          # True on rest days
    reasoning: str                  # Why this recommendation
    skip_reason: str                # Why skipped (empty if should_recommend=True)
```

**Confidence:** HIGH -- follows the existing `SessionPlan`, `ReadinessResult`, `MacroTargets` dataclass pattern.

### Pattern 5: Ramp-up State Tracking (workout_store.py)

**What:** New SQLite table to track ramp-up progress across pipeline runs.

```sql
CREATE TABLE IF NOT EXISTS cardio_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),  -- singleton row
    ramp_week INTEGER NOT NULL DEFAULT 1,    -- current ramp-up week (1-4, 0=post-ramp)
    ramp_week_start_date TEXT NOT NULL,      -- Monday of current ramp week
    updated_at TEXT NOT NULL
);
```

**Key logic:**
- Each Monday, check if the previous week met its session target
- If met: advance ramp_week (1->2->3->4->0 where 0=post-ramp)
- If not met: stay at same ramp_week (repeat the week)
- Weekly session count: query activity_log for Monday-Sunday of current week

**Confidence:** HIGH -- follows the existing SQLite patterns (biometrics, nutrition_daily tables).

### Pattern 6: Duration Scaling by Readiness

**What:** Scale cardio duration based on readiness status.

**Recommendation (Claude's Discretion):**
```python
# Green readiness: full duration
# Yellow readiness: reduced duration
# Red readiness: no cardio recommended

DURATION_BY_READINESS = {
    "green": 45,   # Full 45 min
    "yellow": 30,  # Reduced to 30 min
    "red": 0,      # No cardio (but sauna still suggested)
}
```

**Confidence:** MEDIUM -- these are reasonable defaults. The exact numbers are Claude's discretion per CONTEXT.md.

### Pattern 7: "Mostly Yellow" vs "Mostly Green" Post-Ramp Cap

**What:** After ramp-up completes, determine weekly cap from recent readiness history.

**Recommendation (Claude's Discretion):**
```python
def compute_post_ramp_cap(readiness_history: list[str], lookback_days: int = 7) -> int:
    """Determine post-ramp weekly cardio cap from recent readiness.

    If >= 60% of recent days were green: cap = 3
    Otherwise: cap = 2
    """
    if not readiness_history:
        return 2  # conservative default
    green_count = sum(1 for r in readiness_history if r == "green")
    green_pct = green_count / len(readiness_history)
    return 3 if green_pct >= 0.6 else 2
```

**Confidence:** MEDIUM -- the 60% threshold is reasonable. Requires storing readiness results in SQLite (biometrics table already has `hrv_rmssd` but not the computed readiness status). Options:
1. Add `readiness_status` column to biometrics table
2. Recompute readiness from stored HRV/sleep data on the fly
3. Use a simpler heuristic (e.g., today's readiness only)

**Recommendation:** Add `readiness_status TEXT` column to biometrics table (lightweight schema migration). This also benefits future analytics.

### Pattern 8: Prompt Integration

**What:** Feed cardio recommendation into the existing prompt builder.

The cardio section should be injected into the user prompt where the rest-day plan currently lives. Currently on rest days, `format_session_plan()` returns:
```
Rest day: Rest day: trained yesterday. Minimum 1 rest day between sessions.
Recovery: Active recovery: 20-30 min light cardio or mobility work.
Tomorrow's preview: ...
```

The change: when `CardioRecommendation.should_recommend` is True, replace the generic "Active recovery" text with the structured cardio recommendation.

**System prompt addition:**
```
- On rest days with cardio recommendations, prescribe the zone 2 session using the provided HR range,
  duration, and modality options. Format as: "Recommended: [modality] ([duration] min) -- or: [alt1], [alt2]"
- NEVER mention Karvonen formula, heart rate reserve, or percentage calculations to the user.
  Just state the HR range directly (e.g., "Keep HR between 138-150 bpm").
- Sauna suggestions: include as a brief recovery note when provided.
```

**Confidence:** HIGH -- follows the exact pattern used for nutrition coaching in Phase 14.

### Anti-Patterns to Avoid
- **Do NOT create a separate email card/section for cardio:** Per CONTEXT.md, cardio lives inside "Today's Session" on rest days. Do not add a new section header.
- **Do NOT show formula details to user:** Only show "Keep HR between X-Y bpm". No percentages, no "Karvonen", no "HRR".
- **Do NOT track cardio in the Strong CSV / workout_store workouts table:** Cardio comes from Fitbit activity logs only.
- **Do NOT recommend cardio on training days:** Lifting days are purely lifting.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Fitbit API auth | Custom OAuth flow | `client.make_request(url)` | Already handles token refresh |
| Week boundaries | Manual date math | `date.isocalendar()` or Monday calculation | Python stdlib handles ISO weeks |
| HR zone calculation | Custom formula | Karvonen (3 lines of code) | Well-established, simple |
| Activity type matching | Regex parser | Simple `in` check on `activityName.lower()` | Fitbit names are plain text |

## Common Pitfalls

### Pitfall 1: Fitbit Activity Names Vary
**What goes wrong:** Hardcoding exact activity names that don't match what Fitbit actually returns.
**Why it happens:** Fitbit auto-detected activities may have different names than manually logged ones (e.g., "Walk" vs "Walking", "Treadmill" vs "Treadmill Run").
**How to avoid:** Use case-insensitive substring matching. Add a `--list-activities` debug flag to dump actual Fitbit activity names for the user's account.
**Warning signs:** Cardio sessions show as 0 even though user is doing cardio.

### Pitfall 2: Ramp-up Week Advancement on No Data
**What goes wrong:** If the pipeline doesn't run for a week (vacation, etc.), ramp-up week tracking gets confused.
**Why it happens:** The system compares current date against ramp_week_start_date.
**How to avoid:** When the gap between now and ramp_week_start_date is > 7 days, treat it as a reset or hold (conservative). Don't auto-advance multiple weeks.
**Warning signs:** User returns from vacation and gets 3 sessions/week immediately.

### Pitfall 3: RHR Missing Breaks HR Calculation
**What goes wrong:** If Fitbit doesn't return resting HR for today, Karvonen formula fails.
**Why it happens:** RHR data can be delayed or missing.
**How to avoid:** Fall back to last known RHR from biometrics table, or use config default (70 bpm). Always note in the recommendation if using a fallback.
**Warning signs:** KeyError or None multiplication in compute_zone2_hr.

### Pitfall 4: Red Readiness + Rest Day = No Cardio, But Still Show Sauna
**What goes wrong:** Accidentally suppressing sauna suggestion when cardio is not recommended.
**Why it happens:** Coupling sauna to cardio recommendation.
**How to avoid:** Sauna suggestion is independent of cardio recommendation. It triggers on ANY rest day per CONTEXT.md.

### Pitfall 5: Monday-to-Sunday Week Boundary Off-by-One
**What goes wrong:** Counting activities from Sunday instead of Monday, or including next Monday's activity.
**Why it happens:** Date arithmetic bugs.
**How to avoid:** Use `date.weekday()` (Monday=0) to compute Monday of current week:
```python
monday = today - timedelta(days=today.weekday())
sunday = monday + timedelta(days=6)
```

### Pitfall 6: config.yaml Migration for Existing Users
**What goes wrong:** Existing config.yaml breaks when new required keys are missing.
**Why it happens:** Phase 15 adds new config keys that didn't exist before.
**How to avoid:** All new config keys must have sensible defaults in `config.py`. Only add to `config.example.yaml` as documentation. Never make them required in validation.

## Code Examples

### Karvonen Formula (verified)
```python
# Source: https://www.omnicalculator.com/health/karvonen-formula
# Zone 2 = 60-70% Heart Rate Reserve
# HRR = (220 - age) - resting_hr
# Target = resting_hr + (intensity * HRR)

def compute_zone2_hr(age: int, resting_hr: int) -> tuple[int, int]:
    max_hr = 220 - age
    hrr = max_hr - resting_hr
    low = round(resting_hr + 0.60 * hrr)
    high = round(resting_hr + 0.70 * hrr)
    return (low, high)

# For user: age=32, RHR=62 -> max=188, HRR=126 -> zone2=(138, 150)
```

### Fitbit Activity Log Fetch
```python
# Source: https://dev.fitbit.com/build/reference/web-api/activity/get-activity-log-list/
# GET /1/user/-/activities/list.json?afterDate=2026-03-10T00:00:00&sort=asc&limit=20&offset=0
# Response: {"activities": [{"activityName": "Walk", "activityTypeId": 90013,
#            "duration": 1800000, "startTime": "2026-03-10T08:00:00.000",
#            "averageHeartRate": 130, "logType": "auto_detected"}, ...]}
```

### Weekly Cap Logic
```python
# Ramp schedule: weeks 1-2 -> cap 1, weeks 3-4 -> cap 2, post-ramp -> 2 or 3
def get_weekly_cap(ramp_week: int, readiness_history: list[str] | None = None) -> int:
    if ramp_week in (1, 2):
        return 1
    elif ramp_week in (3, 4):
        return 2
    else:  # post-ramp (ramp_week = 0)
        if readiness_history:
            green_pct = sum(1 for r in readiness_history if r == "green") / len(readiness_history)
            return 3 if green_pct >= 0.6 else 2
        return 2
```

### Config.yaml Additions
```yaml
# Zone 2 Cardio (Phase 15)
cardio:
  modalities:
    - name: "Treadmill"
      intensity: "moderate"     # available on green + yellow
    - name: "Walking pad + weighted vest"
      intensity: "low"          # available on green + yellow
    - name: "Outdoor run"
      intensity: "high"         # green only
    - name: "Elliptical"
      intensity: "moderate"     # available on green + yellow
    - name: "Stairmaster"
      intensity: "high"         # green only
  max_duration_minutes: 45
  zone2_intensity_low: 0.60     # Karvonen low bound
  zone2_intensity_high: 0.70    # Karvonen high bound
  ramp_schedule:                # completion-gated, not time-gated
    - { weeks: [1, 2], cap: 1 }
    - { weeks: [3, 4], cap: 2 }
  post_ramp_cap_green_threshold: 0.6  # >= 60% green days -> cap 3, else cap 2
  cardio_activity_names:        # Fitbit activity names that count as cardio
    - "walk"
    - "treadmill"
    - "run"
    - "outdoor run"
    - "elliptical"
    - "stair stepper"
    - "cycling"
    - "bike"
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Generic "Active recovery" on rest days | Structured zone 2 cardio recommendation | Phase 15 | Rest days become productive training days |
| No cardio tracking | Fitbit activity log + weekly counter | Phase 15 | Progressive cardio volume management |

**Current rest day handling (to be modified):**
- `determine_today_plan()` returns `SessionPlan(is_rest_day=True, rest_day_suggestion="Active recovery: 20-30 min light cardio or mobility work.")`
- This generic suggestion gets replaced with a structured cardio recommendation when applicable

## Open Questions

1. **Fitbit activity name validation**
   - What we know: Fitbit uses `activityName` strings like "Walk", "Run", "Treadmill"
   - What's unclear: The exact names for all modalities the user might log (depends on device and how activities are started)
   - Recommendation: Add a `--list-activities` debug command that dumps the user's recent Fitbit activity names. Use substring matching for resilience.

2. **Ramp-up start date**
   - What we know: Ramp-up begins at week 1, advances when weekly target is met
   - What's unclear: When does ramp-up start? First pipeline run with cardio config? Explicit user trigger?
   - Recommendation: Start ramp-up automatically when the cardio config section first appears. Initialize `cardio_state` table on first run with `ramp_week=1` and `ramp_week_start_date=<this Monday>`.

3. **Duration scaling granularity**
   - What we know: Max 45 min, scaled by readiness
   - What's unclear: Should yellow always be 30 min, or should it scale by "how yellow" (closer to green vs closer to red)?
   - Recommendation: Keep it simple -- green=45, yellow=30. The HRV ratio already captures severity. Claude can add nuance in the brief text.

## Sources

### Primary (HIGH confidence)
- Fitbit Activity Log List API: https://dev.fitbit.com/build/reference/web-api/activity/get-activity-log-list/
- Karvonen formula: https://www.omnicalculator.com/health/karvonen-formula, https://www.topendsports.com/fitness/karvonen-formula.htm
- Existing codebase: engine.py, data_fetchers.py, config.py, workout_store.py, main.py

### Secondary (MEDIUM confidence)
- Fitbit activity type names: inferred from API docs and community posts (exact names may vary by device)

### Tertiary (LOW confidence)
- None

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- no new libraries, extends existing patterns
- Architecture: HIGH -- follows established dataclass + compute + prompt pattern
- Karvonen formula: HIGH -- well-established, verified from multiple sources
- Fitbit activity log API: HIGH -- official Fitbit docs verified
- Activity name matching: MEDIUM -- exact names depend on user's device/logging method
- Ramp-up state machine: HIGH -- straightforward state tracking in SQLite

**Research date:** 2026-03-13
**Valid until:** 2026-04-13 (stable domain, no fast-moving dependencies)
