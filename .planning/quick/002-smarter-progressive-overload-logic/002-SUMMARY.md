---
phase: quick-002
plan: 01
subsystem: coaching-engine
tags: [progressive-overload, failure-detection, stall-detection, engine.py]

# Dependency graph
requires:
  - phase: quick-001
    provides: nutrition removed, pipeline stabilized
provides:
  - Smarter stall detection in compute_overload_targets() with failure detection
  - _detect_failure() helper detecting rep drop-off across working sets
  - _hit_top_in_stall_window() helper checking top-of-range reps in stall window
  - Three-condition true stall: flat + failure + never hit top of range
affects: [mailer.py, main.py, any consumer of ExerciseTarget.auto_deloaded]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Failure = significant rep drop (>= 2) from first to last working set in same session"
    - "True deload requires: 3 flat sessions AND failure detected AND never hit top of rep range"
    - "Top-of-range during stall window -> INCREASE, not deload"

key-files:
  created: []
  modified:
    - engine.py

key-decisions:
  - "True stall requires all 3 conditions: flat 3 sessions + failure + no top-of-range hit"
  - "Failure detection uses >= 2 rep drop from first to last working set (not 1 rep fluctuation)"
  - "Stall with no failure = repeat recommendation, not deload (keep pushing)"
  - "stall_override_increase flag used when top-of-range hit during stall window -> INCREASE path"
  - "No changes to ExerciseTarget dataclass (backward compatible with mailer.py)"

patterns-established:
  - "Stall override check always precedes the stalled branch in target computation"

# Metrics
duration: 12min
completed: 2026-03-17
---

# Quick Task 002: Smarter Progressive Overload Logic Summary

**Failure detection + three-condition stall logic: deloads only trigger when user is genuinely struggling (flat 3 sessions + reps dropping across sets + never hit top of range)**

## Performance

- **Duration:** ~12 min
- **Started:** 2026-03-17T18:17:00Z
- **Completed:** 2026-03-17T18:29:35Z
- **Tasks:** 1
- **Files modified:** 1

## Accomplishments

- Added `_detect_failure()`: detects when reps drop >= 2 from first to last working set in a session (e.g., 8,8,5 = failure; 8,7 = not failure)
- Added `_hit_top_in_stall_window()`: returns True if any session in the last 3 had `best_reps >= max_reps`
- Rewrote stall detection block: genuine deload now requires all three conditions (flat + failure + no top-of-range)
- Added `stall_override_increase` flag: when top-of-range was hit during stall window, recommend INCREASE instead of deload
- Added "no-failure flat" path: flat 3 sessions with consistent reps -> repeat recommendation, not deload
- Updated existing stall smoke test to use multi-set data with failure; added 3 new scenario tests

## Task Commits

1. **Task 1: Add failure detection and fix stall/deload logic** - `edfe442` (feat)

## Files Created/Modified

- `engine.py` - Added `_detect_failure()` and `_hit_top_in_stall_window()` helpers; rewrote stall detection and target computation blocks; updated/added smoke tests

## Decisions Made

- Failure threshold is >= 2 rep drop from first to last working set (ignores 1-rep fluctuation as normal fatigue within a session)
- "No failure" means user should keep trying at same weight, not auto-deload — repeated for up to 3 sessions
- Stall window = last 3 sessions (matches existing `stall_count = 3` threshold)
- Warmup sets (set_type == "warmup") excluded from failure detection; missing set_type treated as working set

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Updated existing stall smoke test to require failure for deload**
- **Found during:** Task 1 (running smoke tests after implementation)
- **Issue:** Existing stall test used a single-set last_sets with reps=5; under new logic this would NOT trigger deload (1 set = can't detect failure), breaking the test assertion
- **Fix:** Changed stall test's last_sets to a multi-set array with reps dropping [8, 7, 5] to represent genuine failure
- **Files modified:** engine.py
- **Verification:** All smoke tests pass with exit code 0
- **Committed in:** edfe442 (Task 1 commit)

---

**Total deviations:** 1 auto-fixed (Rule 1 - test data updated to match new semantics)
**Impact on plan:** Necessary to keep existing test semantically correct under new logic. No scope creep.

## Issues Encountered

None - logic implemented cleanly in a single pass.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Progressive overload logic is smarter and backward-compatible (ExerciseTarget fields unchanged)
- Cable Crunch (hitting 8 reps in a 5-8 range consistently) will now get INCREASE recommendation
- Romanian Deadlift (consistent sets, no failure) will not auto-deload
- Genuine stalls (failure + flat + no top-of-range) still deload as before

---
*Phase: quick-002*
*Completed: 2026-03-17*
