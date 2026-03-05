---
status: passed
score: 5/5
date: 2026-03-05
---

# Phase 6: Readiness & Coaching Engine Verification Report

**Phase Goal:** Pipeline produces a readiness verdict with reasoning, knows which session is next, and calculates specific overload targets per exercise
**Verified:** 2026-03-05
**Status:** passed
**Re-verification:** No — initial verification

## Goal Achievement

### Observable Truths

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | Given HRV data, engine outputs green/yellow/red readiness with a plain-English sentence explaining why | VERIFIED | `compute_readiness(62.0, [54.0]*14)` produces `green \| HRV 62ms is 15% above your 14-day average of 54ms -- push hard today`. Smoke test passes. |
| 2 | During first 14 days (cold start), engine always returns yellow with a "building your baseline" message | VERIFIED | Branch 2 fires when `len(hrv_history) < baseline_days` (14). Returns `ReadinessStatus.YELLOW` with reasoning `"Building your baseline (day N/14)..."`. Smoke test with 5-day history confirmed. |
| 3 | Engine correctly identifies whether today is a workout day (A/B/C) or rest day based on workout history and rotation | VERIFIED | `determine_today_plan()` enforces rest when trained today or yesterday. Rotates session key via `_rotate_session_key()`. Session title matching via `_match_session_key()`. All confirmed by smoke tests. |
| 4 | For workout days, engine outputs per-exercise targets: last performance + overload increment | VERIFIED | `compute_overload_targets()` produces `ExerciseTarget` with `reasoning` like `"Romanian Deadlift: last 179.9lb x 5 -> target 185.0lb x 5-8"`. Smoke test with weight exercises confirmed. |
| 5 | For rest days, engine outputs active recovery suggestion and tomorrow's session preview with targets | VERIFIED | `SessionPlan.rest_day_suggestion` populated when `is_rest_day=True`. `tomorrow_targets` computed via `compute_overload_targets()`. Smoke test with `last_session_date=today-1` confirmed both fields. |

**Score:** 5/5 truths verified

---

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `engine.py` | `ReadinessStatus` enum, `ReadinessResult` frozen dataclass | VERIFIED | Lines 18-41. `str, Enum` with GREEN/YELLOW/RED. 12-field frozen dataclass. |
| `engine.py` | `compute_readiness()` with 14-day baseline and sleep modifier | VERIFIED | Lines 44-164. Three branches: no HRV, cold start, full scoring. Sleep downgrade-only modifier. |
| `engine.py` | `ExerciseTarget` frozen dataclass | VERIFIED | Lines 387-408. 15 fields including reasoning string, stall detection, deload weights. |
| `engine.py` | `SessionPlan` frozen dataclass | VERIFIED | Lines 411-426. Rest/workout day, targets, deload_targets, tomorrow preview. |
| `engine.py` | `determine_today_plan()` | VERIFIED | Lines 478-597. Rest day enforcement, session rotation via `_match_session_key` + `_rotate_session_key`, overload targets, red-readiness deload option. |
| `engine.py` | `compute_overload_targets()` | VERIFIED | Lines 622-777. Normal progression, stall detection (3 consecutive), auto-deload (10%), bodyweight exercise handling, deload_pct parameter. |
| `engine.py` | `_match_session_key()` | VERIFIED | Lines 447-465. Exact match then substring match. Handles YAML int keys transparently via `_session_key_lookup()`. |
| `workout_store.py` | `get_last_exercise_sets()` | VERIFIED | Lines 331-394. Two-query approach: find workout IDs, fetch sets. Returns grouped by session. |
| `workout_store.py` | `get_exercise_attempt_history()` | VERIFIED | Lines 396-439. Subquery join pattern for correct best-set-per-session aggregation. |
| `workout_store.py` | `get_last_session_info()` | VERIFIED | Lines 441-473. Returns title, start_date, session_key (A/B/C or 1/2/3 extraction). None for empty DB. |
| `config.py` | `SLEEP_THRESHOLDS`, `HRV_BASELINE_DAYS` | VERIFIED | Line 112-113. `HRV_BASELINE_DAYS = 14` (with default). `SLEEP_THRESHOLDS = {"min_hours": 6.0, "min_efficiency_pct": 75}`. |

---

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `compute_readiness()` | `config.HRV_THRESHOLDS` | dict lookup for green/yellow_low/red | VERIFIED | Lines 105-111. Thresholds applied to hrv_ratio. |
| `compute_readiness()` | `config.SLEEP_THRESHOLDS` | dict lookup for min_hours/min_efficiency_pct | VERIFIED | Lines 114-121. Sleep modifier branch reads both thresholds. |
| `determine_today_plan()` | `compute_overload_targets()` | Direct call with session exercises + last sets | VERIFIED | Lines 535-537 (rest day tomorrow preview), lines 571-582 (workout day targets + deload). |
| `compute_overload_targets()` | `config.SESSIONS` exercise `progression_lbs` | `ex.get("progression_lbs", 0)` per exercise | VERIFIED | Line 653. Falls back to 0 for string-based progressions. |
| `compute_overload_targets()` | `exercise_last_sets` parameter | Best working set extraction by weight*reps | VERIFIED | Lines 659-673. Dict and ExerciseSet attribute access both handled. |
| `compute_overload_targets()` | `exercise_history` parameter | 3-session stall detection | VERIFIED | Lines 676-702. Checks consecutive sessions at same/lower weight, triggers 10% auto-deload. |
| `ReadinessResult` | `ReadinessStatus` enum | `.status` field typed as `ReadinessStatus` | VERIFIED | Line 31. Enum used in downgrade_map dict at line 124. |

---

### Requirements Coverage

| Requirement | Status | Notes |
|-------------|--------|-------|
| COACH-01: Readiness score green/yellow/red with plain-English reasoning | SATISFIED | `compute_readiness()` returns `ReadinessResult.reasoning` string with specific numbers. e.g., "HRV 62ms is 15% above your 14-day average of 54ms -- push hard today". Sleep modifier append: "but downgraded due to only 5.0h sleep". |
| COACH-02: Yellow default with "building your baseline" during 14-day cold start | SATISFIED | Branch 2 in `compute_readiness()` fires when `len(hrv_history) < 14`. Always returns YELLOW with "Building your baseline (day N/14)" message. |
| COACH-03: A/B/C session rotation from workout history | SATISFIED | `determine_today_plan()` calls `_match_session_key()` on last workout title, then `_rotate_session_key()` to advance. Handles 1/2/3 and A/B/C keys transparently. |
| COACH-04: Progressive overload targets per exercise (+5lb compound, +2.5lb isolation or +1 rep) | SATISFIED | `compute_overload_targets()` reads `progression_lbs` from config per exercise (user sets 5 for compounds, 2.5 for isolation). String progressions ("+1 rep") handled gracefully. |
| COACH-05: Rest days include active recovery suggestion and tomorrow's session preview with targets | SATISFIED | `SessionPlan.rest_day_suggestion` set to active recovery text. `tomorrow_targets` computed by calling `compute_overload_targets()` on next session's exercises. |

---

### Anti-Patterns Found

| File | Pattern | Severity | Impact |
|------|---------|----------|--------|
| `main.py` line 88 | Uses old `determine_next_session(None, ...)` in `--brief` path | Info | main.py `--brief` path does not use `determine_today_plan()` or `compute_overload_targets()`. This is intentional per STATE.md — the backward-compatible function is kept, and full pipeline wiring is Phase 7's responsibility. No impact on Phase 6 goal. |
| `main.py` line 79 | `hrv_history = [bio.hrv_rmssd]` — single value, always cold start | Info | `--brief` passes a single-element hrv_history, which will always trigger cold start. This is a known limitation noted in the comment "no history storage yet". Phase 7 wiring will address. Not a Phase 6 gap. |

No stub patterns, placeholder text, or empty returns found in the phase 6 deliverables (`engine.py` coaching functions, `workout_store.py` query methods).

---

### Human Verification Required

None. All success criteria are verifiable programmatically. The engine smoke tests (`python engine.py`) cover all 5 observable truths end-to-end.

---

## Summary

Phase 6 goal is fully achieved. The coaching engine delivers:

1. **Readiness scoring** — `compute_readiness()` with 14-day baseline, sleep downgrade modifier, and a human-readable reasoning string matching the exact format specified (e.g., "HRV 62ms is 15% above your 14-day average of 54ms -- push hard today"). Cold start returns yellow with "Building your baseline" for any history shorter than 14 days. Smoke tests confirm all 6 scenarios.

2. **Session rotation** — `determine_today_plan()` correctly identifies workout vs. rest days (minimum 1 rest day enforced), rotates A/B/C or 1/2/3 sessions by matching the last workout title to a config key, and advances to the next key. Edge cases covered: first-ever workout starts at session 1, trained-today triggers rest, no-history starts fresh.

3. **Progressive overload targets** — `compute_overload_targets()` produces per-exercise `ExerciseTarget` dataclasses with last performance, target weight/reps, and reasoning string. Stall detection (3 consecutive sessions at same/lower weight) triggers 10% auto-deload. Bodyweight/string-progression exercises handled without crashing. Deload_pct parameter enables 70% red-readiness targets.

4. **Rest day output** — `SessionPlan` for rest days populates `rest_day_suggestion` (active recovery text) and `tomorrow_targets` (full overload computation for the upcoming session), satisfying COACH-05.

5. **Data layer** — Three new `WorkoutStore` methods (`get_last_exercise_sets`, `get_exercise_attempt_history`, `get_last_session_info`) provide the query interface the coaching engine needs.

The `determine_today_plan()` and `compute_overload_targets()` functions are not yet wired into `main.py`'s `--brief` execution path — that wiring is explicitly deferred to Phase 7. This is not a Phase 6 gap; it is documented in STATE.md and the phase goal is scoped to the engine's capabilities, not pipeline integration.

---

_Verified: 2026-03-05_
_Verifier: Claude (gsd-verifier)_
