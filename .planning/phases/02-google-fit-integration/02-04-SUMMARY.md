---
phase: 02-google-fit-integration
plan: 04
subsystem: data-fetching
tags: [fitbit, oauth, biometrics, cli]

requires:
  - phase: 02-google-fit-integration/02-03
    provides: "Extended BiometricData and 6 new fetcher functions"
provides:
  - "main.py --fetch prints complete biometric suite with all phase 2 metrics"
  - "Fitbit OAuth scopes include all required permissions"
affects: [phase-5-body-composition, phase-6-readiness-engine, phase-7-ai-brief]

tech-stack:
  added: []
  patterns: ["sectioned CLI output for biometric data"]

key-files:
  created: []
  modified: [main.py, fitbit_setup.py]

key-decisions:
  - "fetch_all_biometrics() wiring already done by 02-03 -- verified correct, no changes needed"
  - "Added 5 new OAuth scopes to fix 403 errors: oxygen_saturation, respiratory_rate, temperature, cardio_fitness, electrocardiogram"
  - "Sleep stages and wake_count remain None -- Pixel Watch API limitation, not a code bug"

patterns-established:
  - "Sectioned --fetch output: Core biometrics, Sleep Biometrics, Heart & Fitness, ECG"

duration: ~5min
completed: 2026-03-05
---

# Phase 02 Plan 04: Pipeline Wiring and CLI Verification Summary

**One-liner:** Wired all 6 new Fitbit fetchers into --fetch CLI output and fixed 5 missing OAuth scopes to unblock SpO2, breathing rate, skin temp, VO2 Max, and ECG endpoints.

## Performance

- Duration: ~5 min
- Tasks: 3 planned (2 auto + 1 checkpoint)
- Deviations: 1 (OAuth scope fix — auto-resolved blocker)

## Accomplishments

1. **Verified fetch_all_biometrics() wiring** — Task 1 was already complete from 02-03. Inspection confirmed all 6 new fetchers (fetch_spo2, fetch_breathing_rate, fetch_skin_temp, fetch_azm, fetch_vo2_max, fetch_ecg) are called and all BiometricData fields are populated. No code changes required.

2. **Updated main.py --fetch output** — Added sectioned output printing every BiometricData field:
   - Core biometrics: HRV daily + deep RMSSD, resting HR, sleep hours + efficiency + wake count, steps
   - Sleep Biometrics section: breathing rate, SpO2 (avg/min/max), skin temp deviation
   - Heart & Fitness section: HR zones (fat burn/cardio/peak), active zone minutes, VO2 Max range
   - ECG section: reading count with classification and avg HR per reading

3. **Fixed OAuth scopes** — Discovered 403 errors during checkpoint verification caused by missing scopes. Added 5 scopes to fitbit_setup.py: oxygen_saturation, respiratory_rate, temperature, cardio_fitness, electrocardiogram. User re-authorized and all endpoints returned data.

4. **End-to-end verification** — User ran `python main.py --fetch` after re-auth and confirmed all metrics printing correctly with real Fitbit API data.

## Task Commits

| Task | Description | Commit | Files |
|------|-------------|--------|-------|
| 1 | Verify fetch_all_biometrics() wiring (already done by 02-03) | (no commit — no changes needed) | data_fetchers.py |
| 2 | Update --fetch output to print all biometric fields | `4122a51` | main.py |
| 3 | Checkpoint: human-verify | APPROVED | - |
| Fix | Add missing Fitbit OAuth scopes | `cfa8e47` | fitbit_setup.py |

## Files Modified

- **main.py** — Added HRV (deep), wake count, and three new sections (Sleep Biometrics, Heart & Fitness, ECG) to the --fetch output block
- **fitbit_setup.py** — Added 5 OAuth scopes: oxygen_saturation, respiratory_rate, temperature, cardio_fitness, electrocardiogram

## Verified Output (real Fitbit data)

```
HRV (daily):      37.9 ms
HRV (deep):       30.4 ms
Resting HR:       67 bpm
Sleep:            7.8 h
Sleep Efficiency: 93
Breathing Rate:   14.8 breaths/min
SpO2 Avg:         95.9%
SpO2 Min:         91.2%
SpO2 Max:         98.0%
Skin Temp Dev:    0.6 deg
HR Zone Fat Burn: 6 min
Active Zone Min:  6
VO2 Max:          39-43
ECG Readings:     None  (no readings taken -- expected)
Sleep stages:     None  (Pixel Watch limitation -- known from 02-02)
```

## Decisions Made

| Decision | Rationale |
|----------|-----------|
| Task 1 required no code changes | 02-03 had already wired fetch_all_biometrics() completely; verification confirmed correctness |
| Added 5 OAuth scopes rather than catching 403s silently | Scopes are required for correct operation -- fixing the root cause is cleaner than masking errors |
| Sleep stages remain None | Pixel Watch does not expose stage data via Fitbit Web API; this is a known platform limitation documented in 02-02 |

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Missing OAuth scopes caused 403 errors on new endpoints**

- **Found during:** Task 3 (checkpoint human-verify)
- **Issue:** SpO2, breathing rate, skin temp, VO2 Max, and ECG endpoints returned 403 Forbidden because fitbit_setup.py did not request the required OAuth scopes during initial authorization
- **Fix:** Added 5 scopes to SCOPES list in fitbit_setup.py; user re-ran `python fitbit_setup.py` to re-authorize with expanded permissions
- **Files modified:** fitbit_setup.py
- **Commit:** `cfa8e47`

## Issues for Future Phases

- Sleep stage data (deep/REM/light) remains unavailable from Fitbit API for Pixel Watch. If sleep stage breakdown is needed for the readiness engine (Phase 6), consider: (a) accept absence, (b) use sleep efficiency as proxy, or (c) investigate Health Connect direct API on-device.
- ECG readings returned None because no readings were taken on the test day. ECG data will appear when user uses the ECG app on their watch — the pipeline is ready.

## Next Phase Readiness

Phase 2 is now complete (4/4 plans). All Fitbit biometric data is flowing end-to-end:

- fetch_all_biometrics() calls all 10 fetcher functions
- BiometricData carries the full metric suite
- main.py --fetch prints everything in organized sections
- OAuth scopes cover all required Fitbit API endpoints
- Graceful None handling throughout -- no crashes on missing data

Ready for Phase 5 (Body Composition Analysis) and Phase 6 (Readiness Engine) which both consume BiometricData.

## Self-Check: PASSED
