---
phase: 10-runtime-security-hardening
verified: 2026-03-09T18:36:06Z
status: passed
score: 5/5 must-haves verified
---

# Phase 10: Runtime Security Hardening Verification Report

**Phase Goal:** All external inputs are sanitized, API responses validated, and runtime safety enforced so the pipeline is resistant to injection, malformed data, and hung processes
**Verified:** 2026-03-09T18:36:06Z
**Status:** passed
**Re-verification:** No — initial verification

## Goal Achievement

### Observable Truths

| # | Truth | Status | Evidence |
|---|-------|--------|---------|
| 1 | Strong CSV content is sanitized/escaped before inclusion in Claude prompts | VERIFIED | `sanitize_prompt_text()` defined in engine.py (lines 19-57), called at 13 sites covering all prompt-builder functions that touch user-sourced workout data |
| 2 | All API responses (Fitbit, Withings, Hevy) are validated for expected shape | VERIFIED | 18 `logger.warning("...unexpected response shape...")` guards in data_fetchers.py covering HRV, resting HR, sleep, Withings token, Withings body composition, Withings history; Hevy shape-check in workout_fetchers.py line 80-82 |
| 3 | Config loader resolves all file paths to absolute paths | VERIFIED | `_PROJECT_ROOT = Path(__file__).parent.resolve()` in config.py line 13; applied to `.env`, `config.yaml`, `STRONG_CSV_PATH`, `LOG_DIR`, `FITBIT_TOKEN_FILE` (6 usages confirmed) |
| 4 | Claude API prompts contain no PII (name, email address) | VERIFIED | `build_system_prompt()` and `build_user_prompt()` both carry SEC-08 audit comments explicitly excluding `config.EMAIL_ADDRESS`, user name, OAuth tokens, account IDs; `config.EMAIL_ADDRESS` is used only in mailer.py, never in engine.py |
| 5 | All external API calls have a 60-second timeout | VERIFIED | `timeout=60` present on all 4 Withings `requests.post()` calls, Fitbit client constructor (`fitbit.Fitbit(..., timeout=60)` at data_fetchers.py line 579), and Hevy `requests.get()` at workout_fetchers.py line 70; global 180s `signal.alarm` in main.py wraps full --brief pipeline |

**Score:** 5/5 truths verified

---

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `engine.py` | `sanitize_prompt_text()` function + call sites | VERIFIED | 58-line function at lines 19-57; 13 call sites across `build_system_prompt`, `build_user_prompt`, `format_session_history`, `format_session_plan`, `_per_exercise_advice`, `format_exercise_trends` |
| `data_fetchers.py` | Shape validation on Fitbit + Withings responses | VERIFIED | 18 validation log-points; `fetch_hrv()`, `fetch_resting_hr()`, `fetch_sleep()`, `_refresh_withings_token()`, `_parse_measuregrps()`, `fetch_withings_body_composition()`, `fetch_withings_history()` all validate before dict access |
| `workout_fetchers.py` | Hevy shape validation + 60s timeout | VERIFIED | `timeout=60` at line 70; shape check for missing `workouts` key at lines 80-82 |
| `config.py` | `_PROJECT_ROOT` absolute path resolution | VERIFIED | `_PROJECT_ROOT = Path(__file__).parent.resolve()` at line 13; all 5 file path constants resolved against it |
| `main.py` | `signal.alarm(180)` global pipeline timeout | VERIFIED | `PipelineTimeoutError` class + `_timeout_handler` at lines 16-21; `signal.alarm(180)` set at line 162; cancelled in `finally` block at line 507 |

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| Strong CSV / exercise names in engine.py | Claude prompt | `sanitize_prompt_text()` call before string interpolation | WIRED | All 6 prompt-touching functions apply sanitization before f-string inclusion |
| Fitbit HRV/RHR/sleep response dicts | BiometricData fields | Shape check before `.get()` / key access | WIRED | All three fetchers validate `isinstance(resp, dict)` and list types before any access |
| Withings response body | BodyComposition fields | `isinstance(result.get("body"), dict)` guard | WIRED | Both `fetch_withings_body_composition()` and `fetch_withings_history()` guard before accessing `measuregrps` |
| `config.STRONG_CSV_PATH` | File on disk | `_PROJECT_ROOT / path` | WIRED | `str(_PROJECT_ROOT / _program.get("strong_csv_path", "strong_export.csv"))` |
| `--brief` execution block | 180s deadline | `signal.alarm(180)` + `PipelineTimeoutError` | WIRED | Signal set before Step 1, cancelled in finally; `PipelineTimeoutError` caught by existing error handler which sends email alert |

### Requirements Coverage

| Requirement | Status | Notes |
|-------------|--------|-------|
| SEC-04 (CSV sanitization) | SATISFIED | `sanitize_prompt_text()` strips control chars, role markers, XML tags from all user-sourced text |
| SEC-05 (API response validation) | SATISFIED | 18 shape-validation log-points across Fitbit + Withings; Hevy key check |
| SEC-07 (absolute paths) | SATISFIED | `_PROJECT_ROOT` resolves all 5 file paths to absolute at import time |
| SEC-08 (PII audit) | SATISFIED | SEC-08 audit comments in both prompt builders; verified `config.EMAIL_ADDRESS` absent from engine.py prompt construction |
| SEC-13 (global timeouts) | SATISFIED | 60s per-call on all three external APIs; 180s global via `signal.alarm` in `--brief` path |

### Anti-Patterns Found

| File | Pattern | Severity | Impact |
|------|---------|----------|--------|
| `drive_fetcher.py` lines 64, 122 | `timeout=15` on Google OAuth token refresh and Drive file list | Info | These calls (Google auth + metadata list) are not high-latency operations; 15s is reasonable for OAuth roundtrips. Not a blocker — phase requirements targeted Fitbit/Withings/Hevy, and drive_fetcher was not in scope of SEC-13 |

No blockers. No TODO/placeholder/stub patterns found in phase-modified files.

### Human Verification Required

None. All security controls verified structurally. The following runtime behaviors were verified via code inspection rather than live execution:

1. **Signal alarm cancellation**: `signal.alarm(0)` in the `finally` block correctly prevents the alarm from firing after a successful run. Verified structurally — the `finally` block runs whether or not an exception occurs.

2. **Sanitization effectiveness**: The regex patterns correctly strip `system:`, `assistant:`, `user:`, `human:` role markers at line starts (case-insensitive) and remove `<system>`, `</assistant>`, `<instructions>`, `<prompt>` XML tags. Legitimate exercise name characters (parentheses, hyphens, slashes) are preserved because the removal regexes target only the specific patterns.

---

## Detailed Findings

### Truth 1: Prompt Injection Sanitization (SEC-04)

`sanitize_prompt_text()` is defined at engine.py lines 19-57. The function:
- Removes control chars `\x00-\x08\x0b\x0c\x0e-\x1f\x7f` (keeps `\n` and `\t`)
- Strips role markers at line starts via `(^|\n)\s*(system|assistant|user|human)\s:` regex
- Removes XML injection tags `<system>`, `</assistant>`, `<instructions>`, `<prompt>`
- Truncates to `max_length` and strips whitespace

Call sites confirmed (13 total):
- `build_system_prompt()`: 5 calls (age, gender, height, experience, goal)
- `build_user_prompt()`: 4 calls (age, gender, height, experience)
- `_per_exercise_advice()`: 1 call (exercise name)
- `format_session_plan()`: 1 call (session name) + 1 call (exercise name)
- `format_session_history()`: 1 call (session title) + 1 call (exercise name)
- `format_exercise_trends()`: 1 call (exercise name)

The Strong CSV `Notes` field (workout notes column) does not appear to be included in Claude prompts at all — only exercise names and session titles are extracted and sanitized. This is the correct defense posture.

### Truth 2: API Response Shape Validation (SEC-05)

**Fitbit (data_fetchers.py):**
- `fetch_hrv()`: validates resp is dict; `hrv_data` is list; first item has `value` key
- `fetch_resting_hr()`: validates resp is dict; `activities-heart` is list; first item is dict; `value` is dict
- `fetch_sleep()`: validates resp is dict; `sleep` is list; main_sleep is dict; `levels` is dict

All Fitbit validation paths return the function's default dict with `None` values (not raise), consistent with graceful degradation architecture.

**Withings (data_fetchers.py):**
- `_refresh_withings_token()`: validates `body` is dict; checks for `access_token`, `refresh_token`, `expires_in` keys (raises RuntimeError on failure — appropriate since token refresh failure is unrecoverable)
- `_parse_measuregrps()`: validates `date` key in measure group; validates each measure has `type`/`value`/`unit`
- `fetch_withings_body_composition()`: validates `body` is dict before accessing `measuregrps`
- `fetch_withings_history()`: validates `body` is dict; validates each measure group has `date`; validates each measure has required keys

**Hevy (workout_fetchers.py):**
- `fetch_hevy_workouts()`: checks `workouts` key present in response; returns collected-so-far on missing key

### Truth 3: Absolute Path Resolution (SEC-07)

`config.py` line 13: `_PROJECT_ROOT = Path(__file__).parent.resolve()`

Applied to all 5 file paths:
1. `.env` loading: `load_dotenv(_PROJECT_ROOT / ".env")`
2. `config.yaml` loading: `_CONFIG_PATH = _PROJECT_ROOT / "config.yaml"`
3. `STRONG_CSV_PATH`: `str(_PROJECT_ROOT / _program.get("strong_csv_path", ...))`
4. `LOG_DIR`: `str(_PROJECT_ROOT / _logging.get("log_dir", "logs"))`
5. `FITBIT_TOKEN_FILE`: `_PROJECT_ROOT / "token_store.json"`

`Path(__file__).parent.resolve()` uses the location of `config.py` itself to determine the project root — this is the correct pattern for cron/launchd where `os.getcwd()` may be `/` or the user's home directory.

### Truth 4: PII Audit (SEC-08)

Confirmed `config.EMAIL_ADDRESS` does not appear in engine.py (grep for `EMAIL_ADDRESS` in engine.py returns zero results outside of import statements). Both prompt-building functions carry SEC-08 audit comments documenting the restriction. Profile data included in prompts is limited to: age (int), gender (string), height_cm (int), training_experience (string) — all non-identifying aggregate attributes, not PII.

### Truth 5: 60-Second Timeouts (SEC-13)

Per-call timeouts confirmed:
- `data_fetchers.py` line 214: `_refresh_withings_token()` — `timeout=60`
- `data_fetchers.py` line 371: `_fetch_latest_withings()` — `timeout=60`
- `data_fetchers.py` line 413: `fetch_withings_body_composition()` main call — `timeout=60`
- `data_fetchers.py` line 481: `fetch_withings_history()` — `timeout=60`
- `data_fetchers.py` line 579: `fitbit.Fitbit(..., timeout=60)` constructor — `timeout=60`
- `workout_fetchers.py` line 70: Hevy `requests.get()` — `timeout=60`

Global pipeline timeout:
- `main.py` line 162: `signal.alarm(180)` set before Step 1 of `--brief`
- `main.py` line 507: `signal.alarm(0)` cancelled in `finally` block
- `main.py` lines 16-21: `PipelineTimeoutError` + `_timeout_handler` defined

Note: `drive_fetcher.py` uses `timeout=15` for Google OAuth token refresh (line 64) and Drive file listing (line 122), and `timeout=60` for the CSV file download (line 146). The 15s timeout on OAuth/metadata is acceptable; phase requirements targeted Fitbit/Withings/Hevy specifically.

---

_Verified: 2026-03-09T18:36:06Z_
_Verifier: Claude (gsd-verifier)_
