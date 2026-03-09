---
phase: 09
plan: 01
subsystem: pipeline-resilience
tags: [retry, degradation, error-handling, stale-data, email]
requires: [phase-08]
provides: [per-source-fetch-status, retry-with-backoff, stale-data-fallback, degradation-email-notices, all-failed-error-email]
affects: [09-02]
tech-stack:
  added: []
  patterns: [FetchResult-wrapping, retry-with-backoff, last-known-value-fallback, inline-degradation-notices]
key-files:
  created: []
  modified:
    - data_fetchers.py
    - workout_store.py
    - main.py
    - engine.py
    - mailer.py
decisions:
  - "Fitbit uses direct call (not retry_fetch) since fetch_all_biometrics catches errors internally; fallback to SQLite last-known values"
  - "Retry delays (2s, 5s, 10s) for Workouts and Withings sources"
  - "All-sources-failed sends error-only email via send_all_failed_email, not a brief"
  - "Degradation notices use amber/warning style (#fff8e1 bg, #ffc107 border) for inline email display"
  - "DATA AVAILABILITY section prepended to Claude prompt only when at least one source is non-OK"
metrics:
  duration: ~4.5min
  completed: 2026-03-09
---

# Phase 9 Plan 01: Graceful Degradation & Retry Summary

**Per-source FetchResult wrapping with retry, stale-data fallback from SQLite, inline degradation notices in HTML email, and all-sources-failed error email**

## What Was Done

### Task 1: FetchResult dataclass, retry helper, error classification, last-known biometrics query
**Commit:** a15ce3a

Added to `data_fetchers.py`:
- `SourceStatus` enum (OK, STALE, FAILED) for per-source status tracking
- `FetchResult` frozen dataclass with status, data, error_hint, last_available timestamp, retries_attempted
- `retry_fetch(fn, source_name, delays)` -- calls fn with retries on failure, exponential backoff (2s, 5s, 10s), structured logging via `fitness_brief` logger
- `_classify_error(error)` -- maps exception text to user-facing hints (auth token expired, service timeout, network error, rate limited, service error)

Added to `workout_store.py`:
- `WorkoutStore.get_last_biometrics()` -- queries biometrics table for most recent row with non-NULL hrv_rmssd or resting_hr, returns dict or None

### Task 2: Pipeline restructure with degradation threading
**Commit:** 5f031a8

**main.py** -- Restructured the `--brief` pipeline path:
- Step 1 (Workouts): Wrapped in `retry_fetch()`, produces `FetchResult`
- Step 2 (Fitbit): Calls `fetch_all_biometrics()` directly, on failure retrieves last-known values via `get_last_biometrics()`, builds `BiometricData` from stored data with STALE status and "using last available reading from N days ago" hint
- Step 3 (Withings): Wrapped in `retry_fetch()`, produces `FetchResult` with STALE detection from `BodyComposition.is_stale`
- All-sources-failed check: If all three FetchResults are FAILED, calls `send_all_failed_email()` and returns early
- `source_status` dict threaded to `build_user_prompt()` and `format_brief_html()`
- Workout failure forces rest day (next_session=None, sessions_history="Workout data unavailable")

**engine.py** -- `build_user_prompt()`:
- New `source_status` parameter (optional, backward-compatible)
- When any source is non-OK, prepends DATA AVAILABILITY section listing per-source status with stale-data timestamps
- Instructs Claude to acknowledge gaps and not hallucinate missing values

**mailer.py** -- Three additions:
- `_degradation_notice(message)` -- renders amber-styled inline notice (Gmail-safe table layout)
- `format_brief_html()` -- new `source_status` parameter; inserts degradation notices into readiness card (Fitbit), session card (Workouts), and recomp card (Withings)
- `send_all_failed_email(errors, to)` -- sends formatted error email with red header, per-source error table, and troubleshooting suggestions

## Deviations from Plan

None -- plan executed exactly as written.

## Decisions Made

1. **Fitbit retry strategy**: fetch_all_biometrics catches errors internally, so retry_fetch would not see exceptions. Instead, check `bio.has_any_data` and fall back to SQLite last-known values with STALE status.
2. **Withings last_available date**: Uses `body_comp_latest.date` (datetime from API response) for the FetchResult timestamp, handling both datetime and date types.
3. **Degradation notice placement**: Notices inserted inside card content (not separate cards) so they appear contextually next to the affected data.

## Task Commits

| Task | Name | Commit | Key Files |
|------|------|--------|-----------|
| 1 | FetchResult, retry, error classification, last-known biometrics | a15ce3a | data_fetchers.py, workout_store.py |
| 2 | Pipeline restructure with degradation threading | 5f031a8 | main.py, engine.py, mailer.py |

## Next Phase Readiness

Plan 09-02 can proceed. The `source_status` dict and `FetchResult` contract are available for any end-to-end testing or further degradation improvements.

## Self-Check: PASSED
