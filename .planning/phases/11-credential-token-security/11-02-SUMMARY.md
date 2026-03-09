---
phase: 11
plan: 02
subsystem: security
tags: [tokens, keychain, oauth, migration]
depends_on:
  requires: [11-01]
  provides: ["All token I/O routed through token_manager (keychain-backed)"]
  affects: [12-02, 12-03]
tech-stack:
  added: []
  patterns: ["token_manager abstraction for all OAuth token persistence"]
key-files:
  created: []
  modified:
    - data_fetchers.py
    - drive_fetcher.py
    - fitbit_setup.py
    - withings_setup.py
    - google_setup.py
decisions:
  - "json and os imports removed from files where only used for token persistence"
  - "token_path params kept in drive_fetcher for backward compatibility"
metrics:
  duration: ~3min
  completed: 2026-03-09
---

# Phase 11 Plan 02: Wire Token Manager Into All Callsites Summary

All 9 direct token_store.json read/write callsites across 5 files migrated to use token_manager (keychain-backed storage from Plan 11-01). No code now reads or writes token_store.json directly except the migration function in token_manager.py.

## Task Commits

| Task | Name | Commit | Key Changes |
|------|------|--------|-------------|
| 1 | Migrate data_fetchers.py token functions | 76da75c | Replaced 4 token functions (Fitbit load/save, Withings load/save) with token_manager calls; removed json/os imports |
| 2 | Migrate drive_fetcher and setup scripts | 993a7bf | Replaced token I/O in drive_fetcher.py, fitbit_setup.py, withings_setup.py, google_setup.py with token_manager calls |

## What Changed

### data_fetchers.py
- `_load_tokens()` now calls `token_manager.load_tokens("fitbit")`
- `_save_tokens(token_dict)` now calls `token_manager.store_tokens("fitbit", token_dict)` -- signature preserved for python-fitbit refresh_cb
- `_load_withings_tokens()` now calls `token_manager.load_tokens("withings")`
- `_save_withings_tokens(tokens)` now calls `token_manager.store_tokens("withings", tokens)`
- Removed `import json` and `import os` (no longer needed)

### drive_fetcher.py
- `_load_google_tokens()` now calls `token_manager.load_tokens("google")`
- `_save_google_tokens()` now calls `token_manager.store_tokens("google", tokens)`
- token_path params kept with defaults for backward compatibility
- Removed `import json` (os still needed for CSV file operations)

### fitbit_setup.py
- Token saving replaced with `token_manager.store_tokens("fitbit", token_store)`
- Removed `import json` and `import os`

### withings_setup.py
- Token merge+write block replaced with single `token_manager.store_tokens("withings", withings_tokens)`
- Removed `import json` and `import os`

### google_setup.py
- Token merge+write block replaced with single `token_manager.store_tokens("google", google_tokens)`
- Removed `import json` and `import os`

## Verification Results

1. `grep token_store.json` across all 5 files: zero matches
2. `grep token_manager` across all 5 files: 14 references (target was >= 9)
3. `python -c "import data_fetchers; import drive_fetcher"`: imports OK
4. `_save_tokens(token_dict: dict) -> None` signature preserved for python-fitbit refresh_cb

## Deviations from Plan

None -- plan executed exactly as written.

## Decisions Made

1. Removed `import json` from data_fetchers.py, fitbit_setup.py, withings_setup.py, google_setup.py (only used for token persistence)
2. Kept `import os` in drive_fetcher.py (still used for `os.rename` in CSV download)
3. Kept `token_path` parameters in drive_fetcher.py with empty-string defaults for backward compatibility

## Next Phase Readiness

Phase 11 is now complete (all 3 plans: 11-01, 11-02, 11-03 done). SEC-01 (token security) is fully resolved -- all OAuth tokens stored in system keychain instead of plaintext JSON. Users can run `python token_manager.py --migrate` to migrate existing tokens, then delete token_store.json.

## Self-Check: PASSED
