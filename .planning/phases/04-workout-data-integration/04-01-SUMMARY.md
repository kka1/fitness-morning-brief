---
phase: 04-workout-data-integration
plan: 01
subsystem: database
tags: [sqlite, dataclasses, workout-store, frozen-dataclass]

# Dependency graph
requires:
  - phase: 01-config-and-project-setup
    provides: config.py, project structure, .gitignore
provides:
  - WorkoutStore class with SQLite schema and query methods
  - ExerciseSet and WorkoutSession frozen dataclasses
  - Upsert with idempotent update semantics
  - Query methods for last sessions, PRs, weekly volume
affects: [04-workout-data-integration (plans 02/03 write to this store), 06-coaching-engine (reads from this store)]

# Tech tracking
tech-stack:
  added: []
  patterns: [WorkoutStore SQLite wrapper, frozen dataclass data contracts with to_dict/properties]

key-files:
  created: [workout_store.py]
  modified: [.gitignore]

key-decisions:
  - "Used datetime.now(timezone.utc) instead of deprecated datetime.utcnow()"
  - "PR query uses subquery join to get correct reps at max weight (avoids SQLite GROUP BY quirk)"
  - "Exercises stored as tuple on WorkoutSession (immutable, matches frozen dataclass pattern)"

patterns-established:
  - "WorkoutStore: persistent connection with WAL mode, foreign keys, close() method"
  - "Upsert pattern: INSERT OR REPLACE for workout row + DELETE/re-INSERT for sets in single transaction"

# Metrics
duration: 2min
completed: 2026-03-05
---

# Phase 4 Plan 1: SQLite Workout Store Summary

**WorkoutStore with frozen dataclasses (ExerciseSet, WorkoutSession), SQLite schema, upsert, and 5 query methods for morning brief pipeline**

## Performance

- **Duration:** 2 min
- **Started:** 2026-03-05T17:23:02Z
- **Completed:** 2026-03-05T17:25:13Z
- **Tasks:** 2
- **Files modified:** 2

## Accomplishments
- ExerciseSet and WorkoutSession frozen dataclasses with weight_lbs property and to_dict() methods, matching existing BiometricData/BodyComposition pattern
- WorkoutStore class with SQLite schema creation (workouts + exercise_sets tables with indexes)
- Full query API: upsert_workout, get_last_sessions, get_exercise_prs, get_weekly_volume, get_last_sync_time, get_workout_count
- Built-in smoke test verifying all methods including upsert idempotency

## Task Commits

Each task was committed atomically:

1. **Task 1: Frozen dataclasses and WorkoutStore with schema** - `6e1cb7e` (feat)
2. **Task 2: Upsert and query methods** - `4751f38` (feat)

## Files Created/Modified
- `workout_store.py` - SQLite-backed workout store with ExerciseSet/WorkoutSession dataclasses, schema creation, upsert, and query methods
- `.gitignore` - Added workout_data.db to ignored files

## Decisions Made
- Used `datetime.now(timezone.utc)` instead of deprecated `datetime.utcnow()` for synced_at timestamps
- PR query uses subquery join (`INNER JOIN` on exercise_name + MAX weight) to get the correct reps at max weight, avoiding the SQLite GROUP BY non-deterministic column quirk noted in RESEARCH.md
- Exercises stored as `tuple[ExerciseSet, ...]` on WorkoutSession for immutability (frozen dataclass)
- `get_weekly_volume` uses parameterized day offset (`-{days} days`) for flexibility

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed datetime.utcnow() deprecation**
- **Found during:** Task 2 (smoke test)
- **Issue:** `datetime.utcnow()` is deprecated in Python 3.12+ and scheduled for removal
- **Fix:** Replaced with `datetime.now(timezone.utc)` throughout
- **Files modified:** workout_store.py
- **Verification:** Smoke test runs without deprecation warnings
- **Committed in:** 4751f38 (Task 2 commit)

---

**Total deviations:** 1 auto-fixed (1 bug)
**Impact on plan:** Minor fix for forward-compatibility. No scope creep.

## Issues Encountered
None

## User Setup Required
None - no external service configuration required. sqlite3 is Python stdlib.

## Next Phase Readiness
- WorkoutStore is ready for Hevy API fetcher (04-02) and Strong CSV parser (04-03) to write to
- All query methods tested with in-memory SQLite, ready for coaching engine (Phase 6) to consume
- No blockers for remaining Phase 4 plans

## Self-Check: PASSED

---
*Phase: 04-workout-data-integration*
*Completed: 2026-03-05*
