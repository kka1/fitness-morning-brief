---
phase: 11-credential-token-security
plan: 01
subsystem: auth
tags: [keyring, keychain, cryptfile, oauth, token-storage, security]

# Dependency graph
requires:
  - phase: 10-runtime-security-hardening
    provides: "Runtime security foundation (input sanitization, timeouts)"
provides:
  - "token_manager.py: keychain-backed token storage abstraction"
  - "store_tokens/load_tokens/delete_tokens API for fitbit, withings, google"
  - "migrate_from_json() for legacy token_store.json migration"
affects: [11-02 (callsite updates), 11-03 (token rotation)]

# Tech tracking
tech-stack:
  added: [keyring, keyrings.cryptfile]
  patterns: [keychain-first with encrypted file fallback]

key-files:
  created: [token_manager.py]
  modified: [requirements.txt]

key-decisions:
  - "ChainerBackend auto-selects best keyring backend (macOS Keychain on Mac)"
  - "CryptFileKeyring fallback imported lazily only on keyring failure"
  - "Tokens serialized as JSON strings for keyring storage"

patterns-established:
  - "Provider-keyed token storage: store_tokens(provider, dict) pattern"
  - "Lazy fallback imports: cryptfile only loaded when system keychain unavailable"

# Metrics
duration: 3min
completed: 2026-03-09
---

# Phase 11 Plan 01: Token Manager Summary

**Keychain-backed token storage with keyrings.cryptfile fallback and JSON migration CLI**

## Performance

- **Duration:** ~3 min
- **Started:** 2026-03-09T22:33:18Z
- **Completed:** 2026-03-09T22:36:26Z
- **Tasks:** 1
- **Files modified:** 2

## Accomplishments
- Created token_manager.py with store/load/delete functions backed by system keychain
- Implemented CryptFileKeyring fallback for headless environments
- Built migrate_from_json() to move legacy token_store.json tokens to keychain
- CLI entry point with --migrate and --info modes
- All verification tests pass (round-trip, backend info, empty migration)

## Task Commits

Each task was committed atomically:

1. **Task 1: Create token_manager.py with keyring storage and cryptfile fallback** - `2bb7914` (feat)

**Plan metadata:** pending

## Files Created/Modified
- `token_manager.py` - Keychain-backed token storage with cryptfile fallback, migration CLI
- `requirements.txt` - Added keyring>=24.0 and keyrings.cryptfile>=1.3

## Decisions Made
- ChainerBackend auto-selects best available keyring (macOS Keychain on Mac, SecretService on Linux)
- CryptFileKeyring imported lazily only when primary keyring raises NoKeyringError/KeyringError
- Tokens stored as JSON strings via json.dumps/json.loads for keyring compatibility

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Added keyring and keyrings.cryptfile to requirements.txt**
- **Found during:** Task 1
- **Issue:** keyring was installed but not in requirements.txt; keyrings.cryptfile not installed at all
- **Fix:** pip installed keyrings.cryptfile, added both packages to requirements.txt
- **Files modified:** requirements.txt
- **Verification:** Both imports succeed
- **Committed in:** 2bb7914 (Task 1 commit)

---

**Total deviations:** 1 auto-fixed (1 blocking)
**Impact on plan:** Essential for dependency tracking. No scope creep.

## Issues Encountered
None

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- token_manager.py ready for Plan 11-02 to update all callsites (data_fetchers.py, fitbit_setup.py, withings_setup.py)
- Users with existing token_store.json can run `python token_manager.py --migrate` after Plan 11-02

---
*Phase: 11-credential-token-security*
*Completed: 2026-03-09*

## Self-Check: PASSED
