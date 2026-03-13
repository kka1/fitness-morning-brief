---
phase: 14-nutrition-coaching
plan: 02
subsystem: engine
tags: [macro-targets, carb-cycling, compensation, nutrition]

# Dependency graph
requires:
  - phase: 14-01
    provides: NutritionData dataclass, NUTRITION_CONFIG, fetch_nutrition()
provides:
  - MacroTargets frozen dataclass
  - compute_macro_targets() with carb cycling and compensation
  - compute_nutrition_averages() for weekly rolling averages
affects: [14-03 prompt and email integration]

# Tech tracking
tech-stack:
  added: []
  patterns: [carb cycling split by training/rest day, 50% compensation rate, flat defaults when data missing]

key-files:
  created: []
  modified: [engine.py]

key-decisions:
  - "Yesterday's training status approximated using today's is_training_day for compensation calc"
  - "Carbs floor at 0g added to prevent negative values after heavy compensation"

patterns-established:
  - "Flat defaults: average of training/rest calorie and carb percentages when no tracking data"
  - "Floor enforcement order: protein >= 100g, fat >= 50g, carbs >= 0g, then recalculate calories"

# Metrics
duration: ~5min
completed: 2026-03-13
---

# Phase 14 Plan 02: Macro Targets Engine Summary

**MacroTargets dataclass with carb cycling (training vs rest day splits), 50% compensation from yesterday's overage, protein/fat/carbs floors, and weekly rolling averages**

## Performance

- **Duration:** ~5 min
- **Started:** 2026-03-13
- **Completed:** 2026-03-13
- **Tasks:** 1/1
- **Files modified:** 1

## Accomplishments
- MacroTargets frozen dataclass with calories, protein_g, carbs_g, fat_g, adjustments dict
- compute_macro_targets() produces carb-cycled targets when yesterday data available
- Flat defaults (identical for training/rest) when no tracking data or partial logging
- 50% compensation rate halves yesterday's overage/underage
- Protein floor (100g), fat floor (50g), carbs floor (0g) always enforced
- compute_nutrition_averages() computes rolling averages from SQLite nutrition history
- Adjustments dict provides human-readable strings for Claude coaching context

## Task Commits

Each task was committed atomically:

1. **Task 1: MacroTargets dataclass and compute_macro_targets() function** - `5c1855a` (feat)

## Files Created/Modified
- `engine.py` - Added MacroTargets dataclass, compute_macro_targets(), compute_nutrition_averages(); imported NutritionData from data_fetchers

## Decisions Made
1. Yesterday's training status approximated using today's is_training_day for compensation calculation (documented in code comment)
2. Carbs floor at 0g added to prevent negative values after heavy compensation on rest days

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Added carbs floor at 0g**
- **Found during:** Task 1 verification
- **Issue:** Heavy compensation on rest days could produce negative carbs (e.g., -26g when yesterday's carbs were 280g over a ~100g rest day target)
- **Fix:** Added `carbs_g = max(carbs_g, 0)` in both flat defaults and compensation paths
- **Files modified:** engine.py
- **Commit:** 5c1855a

## Issues Encountered
None.

## Next Phase Readiness
- Macro targets engine complete: compute_macro_targets() and compute_nutrition_averages() ready
- Ready for 14-03: Prompt builder and email template can now call these functions to include nutrition coaching in the morning brief
- No blockers or concerns

## Self-Check: PASSED

---
*Phase: 14-nutrition-coaching*
*Completed: 2026-03-13*
