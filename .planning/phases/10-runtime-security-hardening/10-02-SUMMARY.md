---
phase: 10
plan: 02
subsystem: security
tags: [api-validation, timeouts, absolute-paths, cron-safety]
dependency-graph:
  requires: []
  provides: [SEC-05-response-validation, SEC-07-absolute-paths, SEC-13-pipeline-timeout]
  affects: [11-tech-debt, 12-observability]
tech-stack:
  added: []
  patterns: [response-shape-validation, signal-alarm-timeout, project-root-resolution]
key-files:
  created: []
  modified: [data_fetchers.py, workout_fetchers.py, config.py, main.py]
decisions:
  - id: "10-02-01"
    description: "Shape validation logs warnings and returns defaults (no exceptions raised from validation)"
  - id: "10-02-02"
    description: "Unified 60s timeout across all external API calls (Fitbit, Withings, Hevy)"
  - id: "10-02-03"
    description: "signal.alarm used for global timeout (Unix-only, appropriate for macOS launchd target)"
metrics:
  duration: ~3min
  completed: 2026-03-09
---

# Phase 10 Plan 02: API Response Validation, Absolute Paths, and Pipeline Timeout Summary

**One-liner:** Response shape validation on all Fitbit/Withings dict access, 60s per-call timeouts, absolute path resolution via _PROJECT_ROOT, and 180s global pipeline timeout via signal.alarm.

## Task Commits

| Task | Name | Commit | Key Changes |
|------|------|--------|-------------|
| 1 | API response shape validation + 60s timeouts | e47ee37 | data_fetchers.py, workout_fetchers.py |
| 2 | Absolute path resolution + global pipeline timeout | 06f1ac9 | config.py, main.py |

## What Was Done

### Task 1: API Response Shape Validation + 60s Timeouts

**Timeouts (SEC-13 per-call):**
- Added `timeout=60` to all 4 Withings `requests.post()` calls (_refresh_withings_token, _fetch_latest_withings, fetch_withings_body_composition, fetch_withings_history)
- Added `timeout=60` to Fitbit client constructor (`fitbit.Fitbit(..., timeout=60)`)
- Updated Hevy API timeout from 30s to 60s for consistency

**Shape Validation (SEC-05):**
- `fetch_hrv()`: Validates resp is dict, hrv_data is list, first item has "value" key
- `fetch_resting_hr()`: Validates resp is dict, activities-heart is list, first item and value are dicts
- `fetch_sleep()`: Validates resp is dict, sleep is list, main_sleep is dict, levels is dict before accessing summary
- `_refresh_withings_token()`: Validates body is dict with required keys (access_token, refresh_token, expires_in)
- `_parse_measuregrps()`: Validates measure group has "date" key, each measure has type/value/unit keys
- `fetch_withings_body_composition()`: Validates body is dict before accessing measuregrps
- `fetch_withings_history()`: Validates body is dict, each measure group and measure entry has required keys

All validation uses `logger.warning("...: unexpected response shape: %s", ...)` and returns the function's default value.

### Task 2: Absolute Path Resolution + Global Pipeline Timeout

**Absolute Paths (SEC-07):**
- Added `_PROJECT_ROOT = Path(__file__).parent.resolve()` constant
- Resolved `STRONG_CSV_PATH` against _PROJECT_ROOT
- Resolved `LOG_DIR` against _PROJECT_ROOT
- Updated `FITBIT_TOKEN_FILE` to use _PROJECT_ROOT
- Updated `.env` and `config.yaml` loading to use _PROJECT_ROOT

**Global Timeout (SEC-13):**
- Added `PipelineTimeoutError` exception class
- Added `_timeout_handler` signal handler
- Wrapped `--brief` execution in `signal.alarm(180)` / `signal.alarm(0)` with proper cleanup in finally block
- PipelineTimeoutError caught by existing error handler which sends email alert

## Decisions Made

1. **Shape validation returns defaults, never raises** -- Consistent with existing graceful degradation pattern. Malformed API responses get logged but don't crash the pipeline.
2. **Unified 60s timeout** -- All external API calls (Fitbit, Withings, Hevy) use 60s timeout for consistency. Hevy was previously 30s.
3. **signal.alarm for global timeout** -- Unix-only but appropriate since target platform is macOS launchd. The handler raises PipelineTimeoutError which flows through existing error handling.

## Deviations from Plan

None -- plan executed exactly as written.

## Verification Results

- `python -c "import data_fetchers"` -- OK
- `python -c "import main"` -- OK
- `timeout=60` in data_fetchers.py: 5 occurrences (4 Withings + 1 Fitbit)
- `timeout=60` in workout_fetchers.py: 1 occurrence (Hevy)
- `unexpected response shape` in data_fetchers.py: 18 validation log points
- `_PROJECT_ROOT` in config.py: 6 occurrences
- `signal.alarm` in main.py: 2 occurrences (set + cancel)
- All config paths are absolute (verified start with `/`)

## Self-Check: PASSED
