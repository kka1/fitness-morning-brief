---
phase: 15-zone2-cardio-sauna
plan: 02
subsystem: engine
tags: [cardio, karvonen, zone2, readiness, ramp-up, sauna]

# Dependency graph
requires:
  - phase: 15-zone2-cardio-sauna
    plan: 01
    provides: "CARDIO_CONFIG with modalities, Karvonen params, ramp schedule"
provides:
  - "CardioRecommendation frozen dataclass for cardio decision output"
  - "compute_zone2_hr() Karvonen formula for zone 2 HR range"
  - "compute_cardio_plan() full recommendation engine with readiness gating, ramp-up, and caps"
affects:
  - 15-03 (prompt integration wires compute_cardio_plan into build_prompt and pipeline)

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Karvonen formula for zone 2 HR: resting_hr + (intensity * HRR)"
    - "Readiness-gated recommendation with green/yellow/red behavior scaling"
    - "Ramp schedule lookup with post-ramp adaptive cap"

key-files:
  created: []
  modified:
    - engine.py

key-decisions:
  - "Sauna suggested on all rest days regardless of readiness (per locked decision)"
  - "Yellow readiness gets 30 min duration and no high-intensity modalities"
  - "Post-ramp cap: 3 if >=60% green days, else 2 (conservative default)"
  - "Resting HR falls back to 70 bpm when None (per RESEARCH.md pitfall guidance)"

patterns-established:
  - "CardioRecommendation as frozen dataclass with skip_reason pattern for skip/recommend decisions"
  - "Modality filtering by intensity level based on readiness status"

# Metrics
duration: 2min
completed: 2026-03-13
---

# Phase 15 Plan 02: Cardio Recommendation Engine Summary

**Karvonen zone 2 HR calculation, CardioRecommendation dataclass, and compute_cardio_plan() with readiness gating, ramp-up schedule, weekly caps, and modality filtering**

## Performance

- **Duration:** 2 min
- **Started:** 2026-03-13T22:11:36Z
- **Completed:** 2026-03-13T22:13:04Z
- **Tasks:** 2
- **Files modified:** 1

## Accomplishments
- CardioRecommendation frozen dataclass with all fields for cardio decision output
- compute_zone2_hr() implements Karvonen formula (60-70% HRR) with resting HR fallback
- compute_cardio_plan() handles full decision flow: rest day check, readiness gating, ramp schedule, weekly cap, duration scaling, modality filtering, and sauna suggestion

## Task Commits

Each task was committed atomically:

1. **Task 1: CardioRecommendation dataclass and Karvonen formula** - `e901a46` (feat)
2. **Task 2: compute_cardio_plan() with ramp-up and readiness gating** - `b384a99` (feat)

## Files Created/Modified
- `engine.py` - Added CardioRecommendation dataclass, compute_zone2_hr(), and compute_cardio_plan()

## Decisions Made
- Sauna suggestion tied directly to is_rest_day (simplest correct mapping of locked decision)
- Primary modality selection prefers moderate intensity; alts are up to 2 remaining filtered options
- Post-ramp with no readiness_distribution defaults to cap=2 (conservative)
- Resting HR fallback to 70 bpm when None passed (prevents crash, per RESEARCH.md)

## Deviations from Plan
None - plan executed exactly as written.

## Issues Encountered
None

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- compute_cardio_plan() ready for Plan 03 to wire into build_prompt() and pipeline
- CardioRecommendation provides all fields needed for prompt section and email card
- Ramp state persistence (workout_store.py from 15-01) ready for caller to read/write

## Self-Check: PASSED

---
*Phase: 15-zone2-cardio-sauna*
*Completed: 2026-03-13*
