---
phase: 13-tech-debt-cleanup
plan: 01
subsystem: api
tags: [python, refactoring, coaching-engine, session-planning, logging]

# Dependency graph
requires:
  - phase: 06-coaching-engine
    provides: determine_today_plan, compute_overload_targets, SessionPlan, ExerciseTarget
  - phase: 07-ai-brief-generation
    provides: build_user_prompt, format_session_plan, generate_brief
provides:
  - SessionPlan-based pipeline flow replacing determine_next_session
  - Rest day behavior (skip sync, recovery subject, tomorrow preview)
  - Stall/deload reasoning embedded in Claude prompts via ExerciseTarget
  - Withings error logging via logger.warning
affects: []

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "SessionPlan dataclass flows through entire pipeline (determine -> format -> prompt -> brief)"
    - "Conditional workout sync: skip on rest days, always read from persistent SQLite store"

key-files:
  created: []
  modified:
    - main.py
    - engine.py
    - data_fetchers.py

key-decisions:
  - "format_session_plan updated in Task 1 (not Task 2) to unblock pipeline testing"
  - "Legacy path kept in format_session_plan with simplified output (no _per_exercise_advice)"
  - "Withings print() scoped to only 2 error-path statements; CLI test prints left as-is"

patterns-established:
  - "SessionPlan as single source of truth for session planning in the pipeline"

# Metrics
duration: 5min
completed: 2026-03-09
---

# Phase 13 Plan 01: Pipeline Wiring & Cleanup Summary

**Wire determine_today_plan/SessionPlan into live pipeline, remove deprecated functions, fix Withings logging**

## Performance

- **Duration:** ~5 min
- **Started:** 2026-03-09T23:27:29Z
- **Completed:** 2026-03-09T23:32:56Z
- **Tasks:** 2
- **Files modified:** 3

## Accomplishments
- Rewired main.py --brief path to use determine_today_plan() and SessionPlan instead of determine_next_session()
- Rest days now skip workout sync, use "Recovery Day Brief" subject, include tomorrow's session preview with stall/deload reasoning
- Removed deprecated determine_next_session() and _per_exercise_advice() from engine.py
- Fixed 2 Withings error-path print() statements to use logger.warning()

## Task Commits

Each task was committed atomically:

1. **Task 1: Rewire main.py pipeline to use determine_today_plan and SessionPlan** - `0c9669b` (feat)
2. **Task 2: Update format_session_plan, remove old functions, fix Withings logging** - `4604dea` (refactor)

## Files Created/Modified
- `main.py` - Pipeline reordered: biometrics -> Withings -> readiness -> session plan -> conditional sync -> prompts -> brief -> email
- `engine.py` - format_session_plan accepts SessionPlan, build_user_prompt accepts session_plan, determine_next_session and _per_exercise_advice removed
- `data_fetchers.py` - 2 Withings error prints replaced with logger.warning()

## Decisions Made
- format_session_plan was updated in Task 1 (plan had it in Task 2) because main.py needed the session_plan parameter to run. This is a [Rule 3 - Blocking] deviation.
- Legacy path in format_session_plan simplified to basic exercise listing (no per-exercise advice) since _per_exercise_advice was removed. All live callers use the new SessionPlan path.
- Withings print() fix scoped to exactly 2 error-path statements per plan. CLI test function prints left as print() (appropriate for interactive CLI output).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] format_session_plan updated in Task 1 instead of Task 2**
- **Found during:** Task 1 (pipeline dry-run testing)
- **Issue:** main.py called format_session_plan(session_plan=session_plan) but the function didn't accept that parameter yet -- TypeError at runtime
- **Fix:** Added session_plan parameter and new SessionPlan-based code path to format_session_plan in the same commit as the main.py changes
- **Files modified:** engine.py
- **Verification:** Pipeline dry-run completed successfully
- **Committed in:** 0c9669b (Task 1 commit)

---

**Total deviations:** 1 auto-fixed (1 blocking)
**Impact on plan:** Task 2 still deleted the deprecated functions and fixed Withings logging as planned. The format_session_plan update was simply done earlier than planned.

## Issues Encountered
None

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- Pipeline is fully wired with SessionPlan-based flow
- All deprecated functions removed
- Ready for remaining Phase 13 plans (if any)

---
*Phase: 13-tech-debt-cleanup*
*Completed: 2026-03-09*

## Self-Check: PASSED
