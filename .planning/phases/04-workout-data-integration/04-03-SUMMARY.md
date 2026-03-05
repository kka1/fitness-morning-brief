---
phase: 04-workout-data-integration
plan: 03
subsystem: data-fetchers
tags: [csv-parser, strong-app, fallback-chain, sqlite, workout-data]

# Dependency graph
requires:
  - phase: 04-01
    provides: WorkoutStore, ExerciseSet, WorkoutSession dataclasses and SQLite persistence
  - phase: 04-02
    provides: Hevy API client (fetch_hevy_workouts, sync_hevy_workouts)
provides:
  - parse_strong_csv() Strong CSV parser with semicolon delimiter handling
  - sync_strong_csv() for upserting CSV data into WorkoutStore
  - sync_workouts() unified fallback chain (Hevy -> Strong CSV -> cached SQLite)
  - Updated --sync-workouts CLI flag with source tracking
affects: [06-coaching-engine, 07-pipeline-orchestration]

# Tech tracking
tech-stack:
  added: []  # csv is stdlib
  patterns:
    - "Fallback chain pattern: try sources in priority order, never mix"
    - "Running counter for set_index uniqueness (handles non-numeric Set Order values)"

key-files:
  created: []
  modified:
    - workout_fetchers.py
    - main.py

key-decisions:
  - "Use running counter per exercise for set_index instead of raw CSV Set Order (handles 'F' failure sets)"
  - "Treat weight_kg == 0.0 as None (bodyweight exercises in Strong export)"
  - "Sources never mixed in a single sync run (per user decision)"

patterns-established:
  - "Fallback chain: Hevy API -> Strong CSV -> cached SQLite, with source tracking dict"
  - "CSV column lookup via dynamic index map for resilience to column order changes"

# Metrics
duration: 8min
completed: 2026-03-05
---

# Phase 4 Plan 3: Strong CSV Parser and Fallback Chain Summary

**Strong CSV parser with semicolon delimiter, Rest Timer filtering, and Hevy -> CSV -> cached SQLite fallback chain in sync_workouts()**

## Performance

- **Duration:** 8 min
- **Started:** 2026-03-05T17:29:22Z
- **Completed:** 2026-03-05T17:37:00Z
- **Tasks:** 2
- **Files modified:** 2

## Accomplishments
- parse_strong_csv() reads semicolon-delimited Strong export, filters Rest Timer rows, handles empty fields as None
- sync_workouts() implements the complete Hevy -> Strong CSV -> cached SQLite fallback chain
- --sync-workouts CLI flag updated to use unified fallback chain with source reporting
- Successfully parsed 35 workout sessions from existing strong_export.csv

## Task Commits

Each task was committed atomically:

1. **Task 1: Strong CSV parser** - `c78cb31` (feat)
2. **Task 2: Unified fallback chain and CLI wiring** - `bc9d738` (feat)

## Files Created/Modified
- `workout_fetchers.py` - Added parse_strong_csv(), sync_strong_csv(), sync_workouts() fallback chain, updated CLI with --csv/--hevy flags
- `main.py` - Updated --sync-workouts to use sync_workouts() with source tracking output

## Decisions Made
- Used running counter per exercise for set_index instead of raw CSV "Set Order" value. Strong CSV contains non-numeric values like "F" (failure sets) which caused UNIQUE constraint violations when multiple "F" sets existed for the same exercise.
- Treat weight_kg == 0.0 as None for bodyweight exercises (Strong exports 0 for bodyweight moves).
- Column lookup via dynamic index map (`col = {name: i for i, name in enumerate(header)}`) for resilience to future CSV format changes.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed set_index uniqueness for non-numeric Set Order values**
- **Found during:** Task 2 (running --sync-workouts)
- **Issue:** Strong CSV has "F" (failure) Set Order values. Multiple "F" sets per exercise caused SQLite UNIQUE constraint violations on (workout_id, exercise_name, set_index).
- **Fix:** Replaced raw Set Order parsing with running counter per exercise within each workout. Guarantees unique (exercise_name, set_index) per workout.
- **Files modified:** workout_fetchers.py
- **Verification:** All 35 workouts upserted without errors
- **Committed in:** bc9d738 (Task 2 commit)

---

**Total deviations:** 1 auto-fixed (1 bug)
**Impact on plan:** Essential fix for correctness. No scope creep.

## Issues Encountered
None beyond the auto-fixed set_index bug above.

## User Setup Required
None - no external service configuration required. Strong CSV is read from the file path in config.yaml (defaults to "strong_export.csv").

## Next Phase Readiness
- Phase 4 (Workout Data Integration) is now complete: WorkoutStore (04-01), Hevy API (04-02), Strong CSV + fallback chain (04-03)
- sync_workouts() is ready for use by Phase 6 (coaching engine) and Phase 7 (pipeline orchestration)
- Pipeline always has workout data available from at least one source or cache

## Self-Check: PASSED

---
*Phase: 04-workout-data-integration*
*Completed: 2026-03-05*
