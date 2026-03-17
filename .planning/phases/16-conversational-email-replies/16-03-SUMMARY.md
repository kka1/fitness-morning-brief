---
phase: 16-conversational-email-replies
plan: 03
subsystem: engine
tags: [system-prompt, mode-aware, sick-mode, vacation-mode, pipeline]

requires:
  - phase: 16-01
    provides: "user_modes table with get/set/clear_user_mode in WorkoutStore"
provides:
  - "Mode-aware build_system_prompt (sick/vacation overrides)"
  - "get_active_mode() helper with auto-expiry"
  - "Pipeline mode check wired into morning brief flow"
affects: [16-04, reply-watcher]

tech-stack:
  added: []
  patterns:
    - "Mode override appended to system prompt (additive, not replacing)"
    - "Auto-expiry check at pipeline start via date comparison"

key-files:
  created: []
  modified:
    - engine.py
    - main.py

key-decisions:
  - "Mode text appended to existing system prompt rather than replacing it"
  - "Readiness/biometric sections preserved in all modes for full context"
  - "Auto-expiry uses simple ISO date string comparison"

patterns-established:
  - "Mode override pattern: append mode-specific guidance after base prompt assembly"

duration: 5min
completed: 2026-03-17
---

# Phase 16 Plan 03: Mode-Aware Morning Pipeline Summary

**Sick/vacation mode overrides in build_system_prompt with auto-expiry and pipeline wiring**

## Performance

- **Duration:** 5 min
- **Started:** 2026-03-17T19:04:00Z
- **Completed:** 2026-03-17T19:09:00Z
- **Tasks:** 2
- **Files modified:** 2

## Accomplishments
- build_system_prompt now accepts optional mode parameter for sick/vacation overrides
- Sick mode produces rest/recovery-focused brief with no training
- Vacation mode produces bodyweight-only hotel-room workouts under 30 minutes
- Both modes include "Reply BACK" prompt for mode deactivation
- get_active_mode() helper auto-expires modes past their expires_at date
- Pipeline checks mode after workout sync and passes to prompt builder
- Data fetching and readiness scoring continue normally in all modes

## Task Commits

Each task was committed atomically:

1. **Task 1: Add mode-aware system prompt to engine.py** - `644dd2e` (feat)
2. **Task 2: Wire mode check into morning pipeline in main.py** - `c11be92` (feat)

## Files Created/Modified
- `engine.py` - build_system_prompt accepts mode param, appends sick/vacation guidance
- `main.py` - get_active_mode() helper + pipeline mode check at Step 3b

## Decisions Made
- Mode text is appended to the existing system prompt (additive), not replacing any section. Readiness-aware loading advice and exercise rules remain for full context.
- Auto-expiry uses simple ISO date string comparison (lexicographic ordering of YYYY-MM-DD strings).

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

None.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness
- Mode-aware prompts ready for reply_watcher (16-02) to set modes via user replies
- Plan 16-04 (integration testing) can verify end-to-end mode flow

---
*Phase: 16-conversational-email-replies*
*Completed: 2026-03-17*

## Self-Check: PASSED
