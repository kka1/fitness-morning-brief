---
phase: 06-readiness-coaching-engine
plan: 02
subsystem: workout-data
tags: [sqlite, workout-store, query-methods, coaching-engine]
depends_on:
  requires: [04-01]
  provides: [get_last_exercise_sets, get_exercise_attempt_history, get_last_session_info]
  affects: [06-03]
tech-stack:
  added: []
  patterns: [subquery-join-for-correct-aggregation]
key-files:
  created: []
  modified: [workout_store.py]
decisions:
  - id: "06-02-01"
    decision: "Subquery join pattern for best-set-per-session (same as PR query in 04-01) to avoid SQLite GROUP BY returning arbitrary row"
metrics:
  duration: ~3min
  completed: 2026-03-05
---

# Phase 06 Plan 02: WorkoutStore Coaching Query Methods Summary

**One-liner:** Three new WorkoutStore query methods for progressive overload lookup, stall detection history, and session rotation tracking.

## What Was Done

### Task 1: Add get_last_exercise_sets(), get_exercise_attempt_history(), get_last_session_info()

Added three methods to WorkoutStore after the existing read methods:

1. **get_last_exercise_sets(exercise_name, n_sessions)** - Returns sets from last N sessions containing a specific exercise, grouped by session with ExerciseSet objects. Uses two-query approach: find workout IDs first, then fetch sets.

2. **get_exercise_attempt_history(exercise_name, n_attempts)** - Returns best set (max weight*reps product) per session for stall detection. Uses subquery join pattern (same as PR query from 04-01) to get correct row at max volume.

3. **get_last_session_info()** - Returns most recent workout title, date, and extracted session key (A/B/C or 1/2/3 suffix). Returns None for empty DB.

All methods tested in smoke test block with assertions covering: multi-session lookup, single-session exercise, non-existent exercise (empty result), empty database.

## Task Commits

| Task | Commit | Description |
|------|--------|-------------|
| 1 | 4c7b93a | feat(06-02): add coaching engine query methods to WorkoutStore |

## Decisions Made

1. **Subquery join for attempt history** (06-02-01): Used inner join on subquery with MAX(weight_kg * reps) to get the correct best set per session, avoiding SQLite's non-deterministic GROUP BY behavior. Same pattern established in 04-01 for PR queries.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed SQL approach for get_exercise_attempt_history**
- **Found during:** Task 1
- **Issue:** Initial HAVING-based SQL returned arbitrary rows due to SQLite GROUP BY quirk (same issue solved in 04-01)
- **Fix:** Switched to subquery join pattern matching the established PR query approach
- **Files modified:** workout_store.py
- **Commit:** 4c7b93a

## Verification

- `python workout_store.py` passes all smoke tests including new methods
- `python -c "from workout_store import WorkoutStore; store = WorkoutStore(':memory:'); print(type(store.get_last_session_info()))"` prints `<class 'NoneType'>`
- All existing methods (get_last_sessions, get_exercise_prs, etc.) unchanged and working

## Self-Check: PASSED
