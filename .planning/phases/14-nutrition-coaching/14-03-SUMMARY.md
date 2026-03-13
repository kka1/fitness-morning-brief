---
phase: 14-nutrition-coaching
plan: 03
subsystem: api, email
tags: [claude-prompt, email-html, nutrition, pipeline, fitbit]

# Dependency graph
requires:
  - phase: 14-01
    provides: NutritionData dataclass, fetch_nutrition(), store_nutrition(), get_nutrition_history()
  - phase: 14-02
    provides: MacroTargets dataclass, compute_macro_targets(), compute_nutrition_averages()
provides:
  - Full nutrition coaching pipeline (prompt integration, email card, pipeline wiring)
  - Claude system prompt with dynamic nutrition coaching instructions
  - Email nutrition card with progress bars (Gmail-safe table-based)
  - Pipeline wiring: fetch -> compute -> prompt -> Claude -> email
affects: [15-cardio-sauna (cardio recommendations will follow same prompt/email pattern)]

# Tech tracking
tech-stack:
  added: []
  patterns: [nutrition card with table-based progress bars, section parsing for nutrition_coaching, yesterday's day type from workout DB]

key-files:
  created: []
  modified: [engine.py, mailer.py, main.py, config.py, config.example.yaml, workout_store.py]

key-decisions:
  - "Restructured nutrition card: today's targets prominent at top, yesterday's recap as context below"
  - "Compensation uses yesterday's actual day type from workout DB (not blended avg)"
  - "Lowered compensation_rate from 0.5 to 0.3 for gentler adjustments"
  - "Added 50g carb floor to prevent dangerously low targets"
  - "Claude prompt includes yesterday's day type for accurate coaching copy"

patterns-established:
  - "Nutrition card pattern: today's targets first (prominent), yesterday's recap below (context)"
  - "Section parsing via is_header gate + keyword match (e.g., 'nutrition\\s+coaching')"
  - "Day type lookup from workout_store for compensation accuracy"

# Metrics
duration: ~30min
completed: 2026-03-13
---

# Phase 14 Plan 03: Prompt Integration and Email Nutrition Card Summary

**Claude prompt integration with nutrition coaching instructions, Gmail-safe email nutrition card with progress bars, and full pipeline wiring from Fitbit fetch through email delivery**

## Performance

- **Duration:** ~30 min (including checkpoint verification)
- **Started:** 2026-03-13
- **Completed:** 2026-03-13
- **Tasks:** 3/3 (2 auto + 1 checkpoint)
- **Files modified:** 6

## Accomplishments
- Claude system prompt updated: replaced hardcoded "120-130g/day" nutrition with dynamic instructions referencing pipeline-computed targets
- Claude user prompt includes NUTRITION section with yesterday's intake, today's targets, adjustments, and 7-day averages
- Email nutrition card with table-based progress bars (Gmail-safe) showing P/C/F actual vs target
- Full pipeline wiring in main.py: fetch nutrition -> store in SQLite -> compute targets -> build prompt -> call Claude -> format email
- max_tokens increased to 2000 for nutrition/cardio sections
- Compensation refined: uses yesterday's actual training day type from workout DB with gentler 0.3 rate

## Task Commits

Each task was committed atomically:

1. **Task 1: Update Claude prompts with nutrition coaching** - `1049802` (feat)
2. **Task 2: Email nutrition card with progress bars and pipeline wiring** - `d73ccda` (feat)
3. **Task 3: Verify nutrition coaching in morning brief** - checkpoint (user verified)

### Post-verification fixes (orchestrator corrections):

4. **Fix compensation baseline and add carb floor** - `baa6512` (fix)
5. **Restructure nutrition card layout** - `4f9cd0f` (fix)
6. **Use yesterday's actual day type from workout DB** - `47cb26d` (fix)
7. **Include yesterday's day type in Claude prompt** - `9a4992a` (fix)

## Files Created/Modified
- `engine.py` - Updated system prompt (dynamic nutrition coaching), user prompt (NUTRITION section), yesterday's day type in prompt
- `mailer.py` - Nutrition card with progress bars, _build_nutrition_card(), _macro_progress_bar(), section parsing for nutrition_coaching
- `main.py` - Pipeline wiring: fetch_nutrition, store_nutrition, compute_macro_targets, pass to prompt and email
- `config.py` - Nutrition config loading adjustments
- `config.example.yaml` - max_tokens bumped to 2000
- `workout_store.py` - Day type lookup for yesterday's training status

## Decisions Made
1. **Restructured nutrition card layout:** Today's targets placed prominently at top, yesterday's recap shown below as context. Original layout had yesterday first, which buried the actionable information.
2. **Compensation uses actual day type:** Instead of approximating yesterday's training status from today's schedule, query workout_store for yesterday's actual workout record. More accurate compensation.
3. **Lowered compensation_rate to 0.3:** Original 0.5 rate produced aggressive swings in macro targets. 0.3 provides gentler day-to-day adjustments that are more sustainable.
4. **Added 50g carb floor:** Beyond the existing 0g floor, raised minimum to 50g to prevent dangerously low carb targets that could affect training performance.
5. **Yesterday's day type in Claude prompt:** Added yesterday's actual training day type to the prompt so Claude's coaching copy accurately references whether yesterday was a training or rest day.

## Deviations from Plan

### Auto-fixed Issues (post-checkpoint verification)

**1. [Rule 1 - Bug] Compensation baseline used blended average instead of actual day type**
- **Found during:** Checkpoint verification
- **Issue:** Compensation was calculating against a blended average of training/rest targets, not the actual day type
- **Fix:** Changed to use yesterday's actual day type targets as baseline; added 50g carb floor
- **Files modified:** engine.py
- **Committed in:** `baa6512`

**2. [Rule 1 - Bug] Nutrition card layout buried actionable info**
- **Found during:** Checkpoint verification
- **Issue:** Yesterday's recap appeared first, pushing today's targets below the fold
- **Fix:** Restructured card: today's targets first (prominent), yesterday's recap below (context)
- **Files modified:** mailer.py
- **Committed in:** `4f9cd0f`

**3. [Rule 1 - Bug] Yesterday's training status approximated from today's schedule**
- **Found during:** Checkpoint verification
- **Issue:** Compensation assumed yesterday's day type matched today's, producing incorrect adjustments
- **Fix:** Query workout_store for yesterday's actual workout record; lowered compensation_rate to 0.3
- **Files modified:** engine.py, workout_store.py
- **Committed in:** `47cb26d`

**4. [Rule 1 - Bug] Claude prompt lacked yesterday's day type context**
- **Found during:** Checkpoint verification
- **Issue:** Claude's coaching copy couldn't accurately reference whether yesterday was a training or rest day
- **Fix:** Added yesterday's day type to the NUTRITION section of the user prompt
- **Files modified:** engine.py
- **Committed in:** `9a4992a`

---

**Total deviations:** 4 auto-fixed (4 bugs found during verification)
**Impact on plan:** All fixes improved accuracy of nutrition coaching. No scope creep -- all within plan's scope of "make nutrition coaching work correctly."

## Issues Encountered
None beyond the verification fixes documented above.

## User Setup Required
None - no external service configuration required. Users should ensure `max_tokens: 2000` in their config.yaml.

## Next Phase Readiness
- Phase 14 (Nutrition Coaching) is complete: all 3 plans delivered
- Full pipeline operational: Fitbit food API -> macro targets -> Claude prompt -> email card
- Ready for Phase 15 (Cardio + Sauna) which follows the same prompt/email integration pattern
- No blockers or concerns

## Self-Check: PASSED

---
*Phase: 14-nutrition-coaching*
*Completed: 2026-03-13*
