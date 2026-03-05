---
phase: 03-withings-integration
plan: 01
subsystem: withings-oauth
tags: [withings, oauth2, token-management, body-composition]
dependency_graph:
  requires: [01-01]
  provides: [withings-oauth-setup, withings-token-management]
  affects: [03-02]
tech_stack:
  added: []
  patterns: [withings-envelope-check, token-rotation, atomic-write]
key_files:
  created:
    - withings_setup.py
  modified:
    - data_fetchers.py
decisions:
  - id: "03-01-01"
    decision: "Port 8888 for Withings callback to avoid conflict with Fitbit's 8080"
  - id: "03-01-02"
    decision: "Withings tokens stored under 'withings' sub-key in shared token_store.json"
metrics:
  duration: "~1 min"
  completed: "2026-03-04"
---

# Phase 03 Plan 01: Withings OAuth Setup and Token Management Summary

**One-liner:** Withings OAuth2 setup script on port 8888 with auto-refresh token rotation in data_fetchers.py

## What Was Done

### Task 1: Create withings_setup.py OAuth setup script
- Created `withings_setup.py` following the Fitbit setup pattern adapted for Withings OAuth2
- Authorization URL points to `account.withings.com/oauth2_user/authorize2`
- Token exchange via `POST wbsapi.withings.net/v2/oauth2` with `action=requesttoken` (form-encoded)
- Local callback server on port 8888 (avoids Fitbit's 8080)
- Immediate code exchange after callback (Withings codes expire in 30 seconds)
- Withings API envelope check (`status == 0`) before accessing token body
- Preserves existing Fitbit tokens when writing to `token_store.json`
- Atomic write via tmp file + `os.rename`
- Saves `userid` from response for future API calls

### Task 2: Add Withings token management to data_fetchers.py
- Added four Withings token functions below existing Fitbit token section:
  - `_load_withings_tokens()` -- reads `data.get("withings")` from token_store.json
  - `_save_withings_tokens()` -- atomic write preserving Fitbit tokens
  - `_refresh_withings_token()` -- POST to Withings OAuth2 endpoint with `grant_type=refresh_token`, saves BOTH new access_token and new refresh_token (rotation)
  - `_ensure_valid_withings_token()` -- loads tokens, refreshes if within 60s of expiry, returns valid access_token
- Added `import time` and `import requests` to module imports
- All existing Fitbit code completely untouched

## Task Commits

| Task | Name | Commit | Key Files |
|------|------|--------|-----------|
| 1 | Create withings_setup.py | f5d8d8b | withings_setup.py |
| 2 | Add Withings token management | 412b6b9 | data_fetchers.py |

## Decisions Made

1. **Port 8888 for callback**: Avoids conflict with Fitbit setup's port 8080
2. **Shared token_store.json**: Withings tokens live under `"withings"` sub-key alongside top-level Fitbit tokens
3. **60-second refresh buffer**: Tokens refreshed if within 60s of expiry to avoid edge-case API failures

## Deviations from Plan

None -- plan executed exactly as written.

## Next Phase Readiness

Plan 03-02 can now proceed to implement `fetch_withings()` body composition data fetching using `_ensure_valid_withings_token()` for authenticated API calls.

## Self-Check: PASSED
