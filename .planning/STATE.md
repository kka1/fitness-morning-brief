# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-03-04)

**Core value:** Remove morning decision fatigue -- wake up, open email, know exactly what to do with enough reasoning to trust or override the recommendation.
**Current focus:** Phases 1-5 complete. Next: Phase 6 (Readiness & Coaching Engine).

## Current Position

Phase: 5 of 9 (Body Composition Analysis)
Plan: 1 of 1 in current phase
Status: Phase complete — verified (6/6 must-haves)
Last activity: 2026-03-05 -- Phase 5 complete and verified

Progress: [██████░░░░] 55%

## Performance Metrics

**Velocity:**
- Total plans completed: 11
- Average duration: -
- Total execution time: -

**By Phase:**

| Phase | Plans | Total | Avg/Plan |
|-------|-------|-------|----------|
| 1 | 2/2 | - | - |
| 2 | 4/4 | - | - |
| 3 | 2/2 | - | - |
| 4 | 3/3 | - | - |
| 5 | 1/1 | ~2min | ~2min |

**Recent Trend:**
- Last 5 plans: 04-02 ✓, 04-03 ✓, 02-03 ✓, 02-04 ✓, 05-01 ✓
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
- [02-03]: fetch_hrv and fetch_resting_hr return dicts (not scalars) to carry extra data from same API response
- [02-03]: fetch_ecg strips waveform samples to keep payload small for prompt builder
- [04-01]: WorkoutStore uses datetime.now(timezone.utc) instead of deprecated utcnow()
- [04-01]: PR query uses subquery join to get correct reps at max weight (avoids SQLite GROUP BY quirk)
- [04-02]: Hevy API uses api-key header (not Bearer token) per their API spec
- [04-02]: 7-day re-fetch window on incremental sync catches edited workouts via upsert
- [04-02]: Graceful degradation: API errors return collected data, empty key returns 0
- [04-03]: Running counter for set_index instead of raw CSV Set Order (handles "F" failure sets)
- [04-03]: Sources never mixed in single sync run; Hevy -> Strong CSV -> cached SQLite fallback
- [02-04]: fetch_all_biometrics() wiring was already complete from 02-03 -- verified correct, no changes needed
- [02-04]: Added 5 OAuth scopes to fitbit_setup.py to fix 403 errors on SpO2, breathing rate, skin temp, VO2 Max, ECG endpoints
- [02-04]: Sleep stages remain None -- Pixel Watch API limitation, not a code bug; use sleep efficiency as proxy in readiness engine
- [05-01]: Weight gets 5-label trend with rapid threshold alerts; fat/muscle get 3-label (no rapid labels)
- [05-01]: Alert format: AlertFlag enum + human-readable message string (per user locked decision)
- [05-01]: 0.3% stability band for trend direction; MIN_READINGS=2 for data sufficiency

### Pending Todos

None yet.

### Blockers/Concerns

- Hevy API costs money — user chose Strong CSV as primary data source (free). Hevy API code remains as optional upgrade.
- Gmail OAuth testing-mode tokens may expire after 7 days. Phase 8 should consider SMTP with App Password as alternative.

## Session Continuity

Last session: 2026-03-05
Stopped at: Completed 05-01-PLAN.md -- Phase 5 complete (1/1 plans). fetch_withings_history() and analyze_body_composition() with trend analysis ready for prompt integration.
Resume file: None
