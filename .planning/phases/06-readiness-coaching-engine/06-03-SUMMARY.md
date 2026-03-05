# Phase 6 Plan 3: Session Rotation & Progressive Overload Summary

**One-liner:** Session rotation tracker with rest day enforcement, progressive overload calculator with stall detection/auto-deload, and red readiness deload option.

## Task Commits

| Task | Name | Commit | Key Files |
|------|------|--------|-----------|
| 1 | Session rotation with rest day detection, title matching, and deload option | 73894f1 | engine.py |
| 2 | Progressive overload calculator with stall detection and smoke tests | e353ac4 | engine.py |

## What Was Built

### ExerciseTarget dataclass
Frozen dataclass carrying per-exercise progressive overload data: last performance (kg + lbs), target weight/reps, increment from config, stall detection (count + boolean), auto-deload flag, deload weight (70%), and human-readable reasoning string.

### SessionPlan dataclass
Frozen dataclass for complete daily plan: workout vs rest day, session key/name, readiness status, normal targets, deload targets (for red days), tomorrow's session preview (for rest days), active recovery suggestion, and reasoning.

### `_match_session_key(workout_title, sessions)`
Maps workout titles to config session keys. Tries exact match first ("Full Body 1" -> "1"), then substring match ("Full Body 1 (updated)" -> "1"). Returns None if no match.

### `determine_today_plan()`
Core coaching function combining:
- **Rest day enforcement**: Trained today or yesterday -> rest day (minimum 1 day between sessions)
- **Session rotation**: Match last title -> rotate to next key (1->2->3->1)
- **Red readiness deload**: Both normal targets and 70% deload targets in SessionPlan
- **Rest day preview**: Tomorrow's session key, name, and overload targets + active recovery suggestion

### `compute_overload_targets()`
Progressive overload calculator:
- **Normal progression**: last_weight + increment_kg (from config progression_lbs per exercise)
- **Failed set detection**: stall_count 1-2 -> repeat same weight/rep target
- **Stall detection**: 3 consecutive sessions at same/lower weight -> auto-deload (10% weight drop)
- **Bodyweight exercises**: Handles string progression (e.g., "+1 rep") gracefully with increment_lbs=0
- **Deload support**: deload_pct parameter (0.70 for red readiness days)
- **Dual units**: All weights in both kg and lbs

## Decisions Made

| Decision | Rationale |
|----------|-----------|
| Config uses int keys (1/2/3), not string keys (A/B/C) | User's actual config.yaml uses integer session keys; `_session_key_lookup()` handles both int and str keys transparently |
| Bodyweight/string progression exercises get increment_lbs=0 | Some exercises use `progression: "+1 rep"` instead of `progression_lbs`; these skip weight-based overload calculation |
| Keep `determine_next_session()` for backward compatibility | Phase 7 prompt builder references it; new `determine_today_plan()` is the upgraded replacement |
| Stall detection uses weight comparison (not volume) | Simpler and more robust: if best_weight_kg hasn't increased across 3 sessions, it's a stall |
| Rest day shows tomorrow's targets, not today's skipped session | More actionable: user sees what's coming next, can mentally prepare |

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] YAML int key handling**
- **Found during:** Task 1
- **Issue:** Config.yaml parses session keys 1/2/3 as Python ints, but plan assumed string keys "A"/"B"/"C"
- **Fix:** Added `_session_key_lookup()` to convert between str and int keys transparently, and used `key=str` in all `sorted()` calls
- **Files modified:** engine.py
- **Commit:** 73894f1

**2. [Rule 2 - Missing Critical] Bodyweight exercise handling**
- **Found during:** Task 2
- **Issue:** Some exercises (Pull Up Negative, Ball Deadbug) use `progression: "+1 rep"` without `progression_lbs` -- would crash compute_overload_targets()
- **Fix:** Added check for `progression_lbs == 0` case, generates appropriate reasoning string using the `progression` field
- **Files modified:** engine.py
- **Commit:** e353ac4

## Verification Results

1. `python engine.py` -- all smoke tests pass (readiness + session rotation + overload + stall + deload)
2. `python -c "from engine import SessionPlan, ExerciseTarget, compute_overload_targets, determine_today_plan; print('All imports OK')"` -- succeeds
3. SessionPlan.is_rest_day correctly True when last workout was yesterday or today
4. ExerciseTarget.reasoning includes "last X lb x Y -> target Z lb x W" format
5. Red readiness produces both targets and deload_targets at ~70%
6. Stall detection handles edge cases (no history, fewer than 3 attempts, bodyweight exercises)
7. Frozen dataclass enforcement verified for both SessionPlan and ExerciseTarget

## Self-Check: PASSED
