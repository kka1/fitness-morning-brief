---
phase: 02-google-fit-integration
plan: 03
subsystem: biometric-data-fetchers
tags: [fitbit, spo2, breathing-rate, skin-temp, azm, vo2-max, ecg, biometrics]
requires: ["02-01", "02-02"]
provides: ["Complete BiometricData with 14 new fields", "6 new fetcher functions for full biometric suite"]
affects: ["05-readiness-engine", "06-prompt-builder"]
tech-stack:
  added: []
  patterns: ["dict-return for multi-value fetchers", "graceful None degradation"]
key-files:
  created: []
  modified: ["data_fetchers.py"]
key-decisions:
  - "fetch_hrv and fetch_resting_hr return dicts instead of scalars to carry extra data"
  - "fetch_ecg strips waveform samples to keep payload small"
  - "fetch_azm tries total AZM first then falls back to summing individual zones"
patterns-established:
  - "Dict return pattern for fetchers that extract multiple values from one API response"
duration: "~2 minutes"
completed: "2026-03-05"
---

# Phase 2 Plan 3: Gap Closure -- BiometricData Extension and New Fetchers

**One-liner:** Extended BiometricData with 14 fields and added 6 new Fitbit fetchers (SpO2, breathing rate, skin temp, AZM, VO2 Max, ECG) to close all phase 2 verification gaps.

## Performance

- Duration: ~2 minutes
- Tasks: 2/2
- Deviations: 1 (updated fetch_all_biometrics and test output -- Rule 2, missing critical)

## Accomplishments

1. **BiometricData extended** with 14 new optional fields covering HRV deep RMSSD, breathing rate, SpO2, skin temperature, wake count, HR zones, Active Zone Minutes, VO2 Max, and ECG readings.

2. **Existing fetchers enhanced** -- fetch_hrv() now returns both dailyRmssd and deepRmssd; fetch_resting_hr() now returns resting HR and heart rate zone minutes; fetch_sleep() now extracts wake_count. No additional API calls needed.

3. **Six new fetcher functions** added: fetch_spo2(), fetch_breathing_rate(), fetch_skin_temp(), fetch_azm(), fetch_vo2_max(), fetch_ecg(). All follow the established pattern with try/except and graceful None returns.

4. **fetch_all_biometrics() updated** to call all new fetchers and populate every BiometricData field. Test output updated to display all 24 fields.

## Task Commits

| Task | Name | Commit | Key Changes |
|------|------|--------|-------------|
| 1 | Extend BiometricData and modify existing fetchers | 4e2f01e | 14 new fields, fetch_hrv/resting_hr return dicts, fetch_sleep extracts wake_count |
| 2 | Add new fetcher functions | ac09f00 | fetch_spo2, fetch_breathing_rate, fetch_skin_temp, fetch_azm, fetch_vo2_max, fetch_ecg |

## Files Modified

- `data_fetchers.py` -- Extended BiometricData, modified 3 existing fetchers, added 6 new fetchers, updated fetch_all_biometrics and test output

## Decisions Made

1. **Dict returns for multi-value fetchers** -- fetch_hrv() and fetch_resting_hr() now return dicts instead of scalars. This avoids extra API calls by extracting all available data from existing responses.

2. **ECG strips waveform data** -- fetch_ecg() returns only summary fields (start_time, avg_hr, classification) to keep payload manageable for downstream prompt building.

3. **AZM fallback strategy** -- fetch_azm() first checks for totalActiveZoneMinutes, then falls back to summing fat_burn + cardio + peak zone minutes.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Updated fetch_all_biometrics and test output**
- **Found during:** Task 1
- **Issue:** fetch_all_biometrics() still used old scalar returns from fetch_hrv/fetch_resting_hr and did not call new fetchers
- **Fix:** Updated to use dict returns, call all 6 new fetchers, populate all BiometricData fields. Updated test_fitbit_connection() output to display all fields.
- **Files modified:** data_fetchers.py
- **Commit:** 4e2f01e (included in Task 1 commit)

## Issues Encountered

None.

## Next Phase Readiness

- BiometricData now has all fields needed by the readiness engine (phase 5) and prompt builder (phase 6)
- All fetchers degrade gracefully -- missing device features or API errors return None without crashing
- Plan 02-04 (if any remaining integration tasks) can proceed

## Self-Check: PASSED
