# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-03-04)

**Core value:** Remove morning decision fatigue -- wake up, open email, know exactly what to do with enough reasoning to trust or override the recommendation.
**Current focus:** Phases 1, 2, 3 complete. Phase 4 in progress (Workout Data Integration).

## Current Position

Phase: 4 of 9 (Workout Data Integration)
Plan: 2 of 3 in current phase
Status: In progress
Last activity: 2026-03-05 -- Completed 04-02-PLAN.md

Progress: [████░░░░░░] 40%

## Performance Metrics

**Velocity:**
- Total plans completed: 8
- Average duration: -
- Total execution time: -

**By Phase:**

| Phase | Plans | Total | Avg/Plan |
|-------|-------|-------|----------|
| 1 | 2/2 | - | - |
| 2 | 2/2 | - | - |
| 3 | 2/2 | - | - |
| 4 | 2/3 | - | - |

**Recent Trend:**
- Last 5 plans: 03-01 ✓, 03-02 ✓, 02-02 ✓, 04-01 ✓, 04-02 ✓
- Trend: -

*Updated after each plan completion*

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions table.
Recent decisions affecting current work:

- [01-02]: Fitbit Web API confirmed working for Pixel Watch biometrics (HRV, RHR, sleep). No fallback needed.
- [01-01]: PyPI package name is `fitbit` not `python-fitbit`
- [01-01]: Config.yaml uses session keys 1/2/3 (not A/B/C); validation adapted accordingly
- [Roadmap]: Hevy API primary, Strong CSV fallback for workout data
- [Roadmap]: Phases 2, 3, 4 can run in parallel after Phase 1 completes
- [02-01]: BiometricData frozen dataclass as typed contract for biometric readings
- [02-01]: fetch_all_biometrics defaults to yesterday (pipeline runs 7 AM for overnight data)
- [02-01]: sleep_score not available via Fitbit Web API -- field always None
- [02-01]: Fitbit token lifetime is 8hr (28800s), not 1hr
- [03-01]: Withings OAuth uses port 8888 callback (Fitbit uses 8080)
- [03-01]: Withings tokens stored under "withings" sub-key in shared token_store.json
- [03-02]: Omit meastype parameter from Withings API -- returns all types, filter client-side
- [03-02]: BodyComposition frozen dataclass mirrors BiometricData pattern
- [02-02]: Sleep stage data (deep/REM/light/wake) returns None from Fitbit API -- may need different endpoint or not available for Pixel Watch
- [04-01]: WorkoutStore uses datetime.now(timezone.utc) instead of deprecated utcnow()
- [04-01]: PR query uses subquery join to get correct reps at max weight (avoids SQLite GROUP BY quirk)
- [04-02]: Hevy API uses api-key header (not Bearer token) per their API spec
- [04-02]: 7-day re-fetch window on incremental sync catches edited workouts via upsert
- [04-02]: Graceful degradation: API errors return collected data, empty key returns 0

### Pending Todos

None yet.

### Blockers/Concerns

- Hevy API availability/pricing unverified. Phase 4 may need to pivot to Strong CSV as primary.
- Gmail OAuth testing-mode tokens may expire after 7 days. Phase 8 should consider SMTP with App Password as alternative.

## Session Continuity

Last session: 2026-03-05
Stopped at: Completed 04-02-PLAN.md. Hevy API client done. Next: 04-03 (Strong CSV parser).
Resume file: None
