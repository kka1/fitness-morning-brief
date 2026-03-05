# Phase 6: Readiness & Coaching Engine - Research

**Researched:** 2026-03-05
**Domain:** HRV-based readiness scoring, session rotation, progressive overload computation
**Confidence:** HIGH

## Summary

Phase 6 builds pure computation logic that sits between raw data (Phases 2-5) and the AI prompt builder (Phase 7). The domain is well-understood: HRV readiness scoring with configurable thresholds, A/B/C session rotation tracking, and per-exercise progressive overload calculation. All decisions are locked in CONTEXT.md. The existing codebase already has skeleton implementations of `compute_readiness()` and `determine_next_session()` in `engine.py` that need upgrading, plus a `WorkoutStore` with SQLite-backed workout history that provides the data foundation.

The key technical challenge is that `WorkoutStore` lacks a method to query the last performance for a specific exercise (needed for progressive overload targets), and the stall detection feature (3 consecutive failures) requires tracking per-exercise attempt history across sessions.

**Primary recommendation:** Upgrade the existing `engine.py` functions in-place, add new frozen dataclasses for structured output, and extend `WorkoutStore` with a `get_last_exercise_performance()` query method.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- 14-day rolling average as HRV baseline (not 7-day)
- HRV sets base verdict (green >105%, yellow 85-105%, red <85% of baseline)
- Sleep acts as modifier: poor sleep (<6h or low efficiency) can downgrade verdict one level (e.g., green -> yellow)
- Missing HRV data -> default to yellow ("train as planned")
- Cold start (first 14 days): always yellow, but show preliminary HRV numbers with caveat like "baseline incomplete (day 5/14)"
- Strict sequential rotation: A -> B -> C -> A regardless of gaps between sessions
- Next session determined by looking up the last completed session type
- Minimum 1 rest day between sessions -- if trained yesterday, today is rest
- Red readiness -> suggest deload option (session at ~70% of normal targets)
- Configurable increments per exercise type in config.yaml, with defaults: compound +5lb, isolation +2.5lb or +1 rep
- Failed set handling: repeat same weight/rep target next session until achieved
- Stall detection: 3 consecutive failures on same exercise -> auto-deload (drop weight 10%, rebuild)
- Full reasoning chain in readiness output: HRV value, 14-day baseline, % deviation, sleep modifier applied, final verdict
- Progressive overload targets include last performance + target: "Squat: last 180lb x 5 -> target 185lb x 5"
- Frozen dataclasses for all engine outputs
- On red/deload days: output both normal targets AND deload targets (70%)

### Claude's Discretion
- Active recovery suggestions for rest days (context-aware vs generic)
- Exercise compound/isolation classification approach
- Exact deload percentage (noted ~70% as guideline)
- How to present cold start caveat messaging

### Deferred Ideas (OUT OF SCOPE)
None -- discussion stayed within phase scope
</user_constraints>

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python stdlib `dataclasses` | 3.12+ | Frozen dataclasses for engine outputs | Already used throughout codebase (BiometricData, BodyComposition, ExerciseSet) |
| Python stdlib `statistics` | 3.12+ | `mean()` for rolling averages | Already used in engine.py body comp analysis |
| Python stdlib `enum` | 3.12+ | ReadinessStatus enum | Already used (TrendDirection, AlertFlag) |
| Python stdlib `datetime` | 3.12+ | Date math for rest day detection | Already used throughout |
| `sqlite3` | stdlib | Workout history queries | Already used in WorkoutStore |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `pytest` | existing | Unit tests for engine logic | All three sub-plans need thorough tests |

### Alternatives Considered
None -- this phase is pure Python computation with no external dependencies needed.

## Architecture Patterns

### Existing Code to Modify

```
engine.py (MODIFY)
├── compute_readiness()     # Upgrade: 7-day -> 14-day baseline, add sleep modifier, cold start, reasoning chain
├── determine_next_session() # Upgrade: add rest day detection, deload option
├── NEW: ReadinessResult     # Frozen dataclass replacing current dict return
├── NEW: SessionPlan         # Frozen dataclass for session rotation output
├── NEW: OverloadTarget      # Frozen dataclass for per-exercise targets
├── NEW: compute_overload_targets()  # Progressive overload calculator
└── (body comp analysis)     # Phase 5, untouched

workout_store.py (MODIFY)
├── get_last_sessions()      # EXISTS - returns last N sessions
├── get_exercise_prs()       # EXISTS - returns PRs
├── NEW: get_last_exercise_sets()  # Query last performance for specific exercises
└── NEW: get_exercise_attempt_history()  # Query consecutive attempts for stall detection

config.py (MINOR MODIFY)
├── HRV_BASELINE_DAYS       # EXISTS (already 14)
├── HRV_THRESHOLDS          # EXISTS
├── SESSIONS                # EXISTS with progression_lbs per exercise
└── NEW: SLEEP_THRESHOLDS   # Poor sleep cutoffs for downgrade
```

### Pattern 1: Frozen Dataclass Output Contracts
**What:** Every engine function returns a frozen dataclass, not a dict
**When to use:** All engine outputs
**Example:**
```python
from dataclasses import dataclass
from enum import Enum

class ReadinessStatus(str, Enum):
    GREEN = "green"
    YELLOW = "yellow"
    RED = "red"

@dataclass(frozen=True)
class ReadinessResult:
    status: ReadinessStatus
    hrv_today: float | None
    hrv_baseline: float | None  # 14-day rolling average
    hrv_ratio: float | None     # today / baseline
    sleep_modifier_applied: bool
    sleep_hours: float | None
    sleep_efficiency: int | None
    base_status: ReadinessStatus  # before sleep modifier
    final_status: ReadinessStatus  # after sleep modifier
    cold_start: bool
    cold_start_days: int  # e.g., 5 out of 14
    reasoning: str  # human-readable explanation
```

### Pattern 2: Sleep Modifier as Post-Processing
**What:** Compute HRV verdict first, then conditionally downgrade based on sleep
**When to use:** Readiness scoring
**Example:**
```python
def compute_readiness(hrv_today, hrv_history, sleep_hours, sleep_efficiency):
    # Step 1: HRV-based verdict
    base_status = _hrv_verdict(hrv_today, hrv_history)

    # Step 2: Sleep modifier (can only downgrade, never upgrade)
    final_status = base_status
    modifier_applied = False
    if sleep_hours is not None and sleep_hours < 6.0:
        final_status = _downgrade(base_status)
        modifier_applied = True
    elif sleep_efficiency is not None and sleep_efficiency < 75:  # example threshold
        final_status = _downgrade(base_status)
        modifier_applied = True

    return ReadinessResult(
        status=final_status,
        base_status=base_status,
        sleep_modifier_applied=modifier_applied,
        ...
    )
```

### Pattern 3: Exercise Classification via Config
**What:** Use `progression_lbs` value in config.yaml to infer compound vs isolation
**When to use:** Progressive overload increment decisions
**Rationale:** The config already has `progression_lbs` per exercise. No need for a separate classification system -- the progression increment IS the classification. Exercises with `progression_lbs: 5` are compounds, `progression_lbs: 2.5` are isolation. This is already in config.yaml.

```python
# No classification needed -- progression_lbs already encodes the intent:
# config.yaml says "Barbell Squat: progression_lbs: 5" -> use +5lb
# config.yaml says "Barbell Curl: progression_lbs: 2.5" -> use +2.5lb
# The config IS the classification. Just read it.
```

### Pattern 4: Rest Day Detection via Workout History Date
**What:** Check if last workout was today or yesterday to enforce minimum 1 rest day
**When to use:** Session rotation logic
**Example:**
```python
def determine_today_plan(last_session_date, last_session_key, sessions, readiness):
    today = date.today()

    # Minimum 1 rest day
    if last_session_date and (today - last_session_date).days < 2:
        return SessionPlan(is_rest_day=True, ...)

    # Normal rotation
    next_session = _next_in_rotation(last_session_key, sessions)

    # Deload option on red
    if readiness.status == ReadinessStatus.RED:
        return SessionPlan(
            is_rest_day=False,
            normal_targets=_compute_targets(next_session, ...),
            deload_targets=_compute_targets(next_session, ..., deload_pct=0.70),
            ...
        )

    return SessionPlan(is_rest_day=False, normal_targets=..., ...)
```

### Anti-Patterns to Avoid
- **Returning dicts from engine functions:** Use frozen dataclasses. The current `compute_readiness()` returns a dict -- upgrade to dataclass.
- **Hardcoding threshold values:** Use `config.py` constants. Sleep thresholds should be configurable.
- **Mixing computation and formatting:** Engine outputs structured data. String formatting for the prompt is Phase 7's job.
- **Querying WorkoutStore inside engine functions:** Pass data in as parameters to keep engine functions pure and testable.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Rolling average | Custom sliding window | `statistics.mean(history[-14:])` | Already used in codebase, handles edge cases |
| Date arithmetic | Manual day counting | `datetime.timedelta` + `date.today()` | Already used throughout |
| Enum string mapping | String constants | `str, Enum` pattern | Already established with TrendDirection, AlertFlag |

## Common Pitfalls

### Pitfall 1: Last Session Date vs Last Session Key
**What goes wrong:** The current `determine_next_session()` takes `last_session_key` but has no concept of WHEN that session happened. Rest day detection requires the date.
**Why it happens:** The existing WorkoutStore method `get_last_sessions()` returns full WorkoutSession objects including `start_time`, but the engine function signature only takes the key string.
**How to avoid:** Pass both `last_session_key` and `last_session_date` to the upgraded function, or pass the full last WorkoutSession object.
**Warning signs:** Tests pass for rotation but fail for rest day enforcement.

### Pitfall 2: Stall Detection Requires Multi-Session Exercise History
**What goes wrong:** To detect 3 consecutive failures, you need the last 3 attempts at a specific exercise across separate sessions.
**Why it happens:** `get_last_sessions(3)` returns last 3 sessions but those sessions may not all contain the same exercise (e.g., Squat appears in sessions A and C but not B).
**How to avoid:** Add a `WorkoutStore` method that queries by exercise name: "give me the last N sessions that contain exercise X". Or query all recent sessions and filter in Python.
**Warning signs:** Stall detection works in tests but misses failures that span non-adjacent sessions.

### Pitfall 3: Weight Units (kg vs lbs)
**What goes wrong:** WorkoutStore stores weight_kg. Config.yaml specifies progression_lbs. Overload targets should display in the user's preferred unit.
**Why it happens:** Mixed units throughout the system.
**How to avoid:** Store everything in kg internally. Convert at the output boundary. The ExerciseSet dataclass already has a `weight_lbs` property. Overload targets should carry both `weight_kg` and `weight_lbs`.
**Warning signs:** Targets showing +2.27kg instead of +5lb.

### Pitfall 4: "Failed Set" Definition
**What goes wrong:** Need to define what counts as a "failed" set for stall detection.
**Why it happens:** A set might have fewer reps than target, or the exercise might not appear at all in a session.
**How to avoid:** Define failure as: the best set for that exercise in the session had weight below target OR reps below the low end of rep_range. Compare against the previous session's target (which is the same as the current target if they failed).
**Warning signs:** Stall detection triggers incorrectly when user intentionally deloads.

### Pitfall 5: Cold Start HRV History Storage
**What goes wrong:** `compute_readiness()` receives `hrv_history` as a list, but where does this history come from? The Fitbit API only fetches one day at a time.
**Why it happens:** No HRV history persistence exists yet.
**How to avoid:** This is a data collection gap. Options: (a) fetch 14 days of HRV from Fitbit at each run (Fitbit supports date range queries), or (b) persist daily HRV readings locally. Option (a) is simpler since Fitbit stores the history.
**Warning signs:** Cold start logic works in tests but in production the history list is always length 0 or 1.

### Pitfall 6: Session Title Matching for Rotation
**What goes wrong:** Workout titles in the WorkoutStore (e.g., "Full Body A") need to map back to config session keys ("A").
**Why it happens:** Strong CSV exports use free-text workout names. Hevy uses user-defined titles.
**How to avoid:** The existing `get_last_sessions()` returns `WorkoutSession.title`. Need a mapping function from title to session key, or store the session key separately. Currently `determine_next_session()` takes a `last_session_key` string -- the caller must extract it.
**Warning signs:** Rotation logic returns wrong next session because title "Morning Workout" doesn't match any session key.

## Code Examples

### Upgraded Readiness Scoring (verified against existing code)
```python
@dataclass(frozen=True)
class ReadinessResult:
    status: ReadinessStatus
    hrv_today: float | None
    hrv_baseline: float | None
    hrv_ratio: float | None
    base_status: ReadinessStatus
    sleep_modifier_applied: bool
    sleep_hours: float | None
    sleep_efficiency: int | None
    cold_start: bool
    cold_start_days: int
    baseline_days_needed: int
    reasoning: str

def compute_readiness(
    hrv_today: float | None,
    hrv_history: list[float],
    sleep_hours: float | None = None,
    sleep_efficiency: int | None = None,
) -> ReadinessResult:
    baseline_days = config.HRV_BASELINE_DAYS  # 14
    thresholds = config.HRV_THRESHOLDS

    # Missing HRV
    if hrv_today is None:
        return ReadinessResult(
            status=ReadinessStatus.YELLOW,
            hrv_today=None, hrv_baseline=None, hrv_ratio=None,
            base_status=ReadinessStatus.YELLOW,
            sleep_modifier_applied=False,
            sleep_hours=sleep_hours, sleep_efficiency=sleep_efficiency,
            cold_start=False, cold_start_days=len(hrv_history),
            baseline_days_needed=baseline_days,
            reasoning="No HRV data available -- defaulting to yellow (train as planned)",
        )

    # Cold start
    if len(hrv_history) < baseline_days:
        return ReadinessResult(
            status=ReadinessStatus.YELLOW,
            hrv_today=hrv_today, hrv_baseline=None, hrv_ratio=None,
            base_status=ReadinessStatus.YELLOW,
            sleep_modifier_applied=False,
            sleep_hours=sleep_hours, sleep_efficiency=sleep_efficiency,
            cold_start=True,
            cold_start_days=len(hrv_history),
            baseline_days_needed=baseline_days,
            reasoning=(
                f"Building your baseline (day {len(hrv_history)}/{baseline_days}). "
                f"Today's HRV: {hrv_today:.0f}ms. Defaulting to yellow."
            ),
        )

    # Full readiness scoring
    hrv_baseline = mean(hrv_history[-baseline_days:])
    ratio = hrv_today / hrv_baseline if hrv_baseline > 0 else None

    # HRV verdict
    if ratio and ratio > thresholds["green"]:
        base_status = ReadinessStatus.GREEN
    elif ratio and ratio >= thresholds["yellow_low"]:
        base_status = ReadinessStatus.YELLOW
    else:
        base_status = ReadinessStatus.RED

    # Sleep modifier (downgrade only)
    final_status = base_status
    modifier_applied = False
    POOR_SLEEP_HOURS = 6.0
    POOR_SLEEP_EFFICIENCY = 75  # percent

    if (sleep_hours is not None and sleep_hours < POOR_SLEEP_HOURS) or \
       (sleep_efficiency is not None and sleep_efficiency < POOR_SLEEP_EFFICIENCY):
        if base_status == ReadinessStatus.GREEN:
            final_status = ReadinessStatus.YELLOW
            modifier_applied = True
        elif base_status == ReadinessStatus.YELLOW:
            final_status = ReadinessStatus.RED
            modifier_applied = True

    # Build reasoning
    pct = round((ratio - 1) * 100, 1) if ratio else 0
    direction = "above" if pct >= 0 else "below"
    base_msg = f"HRV {hrv_today:.0f}ms is {abs(pct)}% {direction} your 14-day average of {hrv_baseline:.0f}ms"

    if modifier_applied:
        sleep_reason = []
        if sleep_hours is not None and sleep_hours < POOR_SLEEP_HOURS:
            sleep_reason.append(f"only {sleep_hours:.1f}h sleep")
        if sleep_efficiency is not None and sleep_efficiency < POOR_SLEEP_EFFICIENCY:
            sleep_reason.append(f"{sleep_efficiency}% sleep efficiency")
        reasoning = f"{base_msg}, but downgraded due to {' and '.join(sleep_reason)}"
    else:
        verdict_msg = {
            ReadinessStatus.GREEN: "push hard today",
            ReadinessStatus.YELLOW: "train as planned",
            ReadinessStatus.RED: "consider deload or rest",
        }
        reasoning = f"{base_msg} -- {verdict_msg[final_status]}"

    return ReadinessResult(
        status=final_status,
        hrv_today=hrv_today,
        hrv_baseline=round(hrv_baseline, 1),
        hrv_ratio=round(ratio, 3) if ratio else None,
        base_status=base_status,
        sleep_modifier_applied=modifier_applied,
        sleep_hours=sleep_hours,
        sleep_efficiency=sleep_efficiency,
        cold_start=False,
        cold_start_days=len(hrv_history),
        baseline_days_needed=baseline_days,
        reasoning=reasoning,
    )
```

### WorkoutStore Extension for Last Exercise Performance
```python
# Add to WorkoutStore class
def get_last_exercise_sets(
    self, exercise_name: str, n_sessions: int = 3
) -> list[dict]:
    """Get the last N sessions containing a specific exercise.

    Returns list of dicts: [{"session_date": ..., "sets": [ExerciseSet, ...]}]
    Ordered most-recent-first.
    """
    self.conn.row_factory = sqlite3.Row
    rows = self.conn.execute(
        """SELECT w.start_time, es.set_index, es.weight_kg, es.reps,
                  es.set_type
           FROM exercise_sets es
           JOIN workouts w ON w.id = es.workout_id
           WHERE es.exercise_name = ?
           ORDER BY w.start_time DESC, es.set_index""",
        (exercise_name,),
    ).fetchall()
    self.conn.row_factory = None

    # Group by session, limit to n_sessions
    sessions = []
    seen_dates = set()
    for row in rows:
        start = row["start_time"]
        if start not in seen_dates:
            if len(seen_dates) >= n_sessions:
                break
            seen_dates.add(start)
            sessions.append({"session_date": start, "sets": []})
        sessions[-1]["sets"].append({
            "weight_kg": row["weight_kg"],
            "reps": row["reps"],
            "set_type": row["set_type"],
        })

    return sessions
```

### Progressive Overload Target Computation
```python
@dataclass(frozen=True)
class OverloadTarget:
    exercise_name: str
    last_weight_kg: float | None
    last_weight_lbs: float | None
    last_reps: int | None
    target_weight_kg: float | None
    target_weight_lbs: float | None
    target_reps: int | None
    increment_lbs: float
    stalled: bool
    stall_count: int  # consecutive failures (0-3)
    auto_deloaded: bool  # true if stall triggered 10% deload
    deload_weight_kg: float | None  # 70% of target, for red days
    deload_weight_lbs: float | None
    reasoning: str
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| 7-day HRV rolling avg | 14-day rolling avg | User decision | More stable baseline, less noise |
| HRV-only readiness | HRV + sleep modifier | User decision | Catches good-HRV-but-bad-sleep days |
| Dict returns from engine | Frozen dataclass returns | Phase 6 upgrade | Type safety, IDE support, matches codebase pattern |

## Open Questions

1. **HRV History Source**
   - What we know: Fitbit API can fetch HRV for specific dates; `fetch_hrv()` takes a `target_date` parameter
   - What's unclear: Whether to fetch 14 days of history each run or persist locally
   - Recommendation: Fetch 14 days from Fitbit each run (simpler, no local state). The Fitbit HRV endpoint supports date ranges. If this proves too slow, add local caching later.

2. **Session Key Extraction from Workout Titles**
   - What we know: WorkoutStore stores free-text titles ("Full Body A"). Config uses keys ("A").
   - What's unclear: Whether title matching is reliable (user might rename workouts in Strong/Hevy)
   - Recommendation: Match against `sessions[key]["name"]` from config. If no match found, fall back to session A (first run behavior). Log a warning.

3. **Sleep Efficiency Threshold**
   - What we know: User locked "poor sleep (<6h or low efficiency)" as downgrade trigger
   - What's unclear: Exact efficiency percentage to use as "low"
   - Recommendation: Use 75% as default (this is a commonly cited threshold for poor sleep quality). Make it configurable in config.yaml.

4. **"Failed Set" for Stall Detection**
   - What we know: Need to track 3 consecutive failures per exercise
   - What's unclear: Exact definition of failure -- is it any set below target, or the best set?
   - Recommendation: Define failure as: the best working set (max weight * reps product) for that exercise in the session is below the overload target. Compare best set against target, not every set.

## Sources

### Primary (HIGH confidence)
- Existing codebase: `engine.py`, `workout_store.py`, `data_fetchers.py`, `config.py`, `config.example.yaml` -- direct inspection of current implementation
- CONTEXT.md -- all user decisions locked

### Secondary (MEDIUM confidence)
- Prior phase decisions from STATE.md -- confirmed BiometricData fields, WorkoutStore API, sleep stage limitations

### Tertiary (LOW confidence)
- Sleep efficiency 75% threshold -- based on general sleep science knowledge, not verified against a specific source for this context

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - pure Python stdlib, no new dependencies
- Architecture: HIGH - upgrading existing patterns already in codebase
- Pitfalls: HIGH - identified from direct code inspection of gaps
- Progressive overload logic: MEDIUM - stall detection specifics need validation during implementation

**Research date:** 2026-03-05
**Valid until:** 2026-04-05 (stable domain, no external API changes expected)
