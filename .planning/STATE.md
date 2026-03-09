# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-03-04)

**Core value:** Remove morning decision fatigue -- wake up, open email, know exactly what to do with enough reasoning to trust or override the recommendation.
**Current focus:** Gap closure phases 10-13 added from v1 milestone audit. Security hardening + tech debt remaining.

## Current Position

Phase: 13 of 13 (Tech Debt Cleanup)
Plan: 2 of 2 in current phase
Status: PROJECT COMPLETE
Last activity: 2026-03-09 -- Completed 13-02-PLAN.md (E2E test rewrite)

Progress: [██████████████████████████████] 100% (30/30 plans complete)

## Performance Metrics

**Velocity:**
- Total plans completed: 30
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
| 6 | 3/3 | ~10min | ~3.3min |
| 7 | 2/2 | ~5min | ~2.5min |
| 8 | 3/3 | ~10min | ~3.3min |
| 9 | 2/2 | ~10min | ~5min |
| 10 | 2/2 | ~5min | ~2.5min |
| 11 | 3/3 | ~8min | ~2.7min |
| 12 | 1/1 | ~3min | ~3min |
| 13 | 2/2 | ~8min | ~4min |

**Recent Trend:**
- Last 5 plans: 12-01 ✓, 11-02 ✓, 13-01 ✓, 13-02 ✓
- Trend: 30/30 plans complete. PROJECT COMPLETE.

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
- [06-01]: 14-day rolling average replaces 7-day for HRV baseline (fixes bug in original compute_readiness)
- [06-01]: Sleep modifier can only downgrade readiness (green->yellow, yellow->red), never upgrade
- [06-01]: build_user_prompt updated to accept ReadinessResult dataclass (backward-compatible with dict)
- [06-02]: Subquery join pattern reused for get_exercise_attempt_history() best-set-per-session (same SQLite GROUP BY fix as 04-01)
- [06-03]: Config.yaml uses int keys (1/2/3) for sessions; _session_key_lookup() handles int/str transparently
- [06-03]: Bodyweight exercises (progression: "+1 rep") handled with increment_lbs=0, skip weight-based overload
- [06-03]: Stall detection uses weight comparison across 3 sessions (not volume), triggers 10% auto-deload
- [06-03]: determine_next_session() removed in 13-01; determine_today_plan() is the sole session planning function
- [13-01]: SessionPlan flows through entire pipeline: determine_today_plan -> format_session_plan -> build_user_prompt -> Claude prompt
- [13-01]: Rest days skip workout sync, use "Recovery Day Brief" email subject, include tomorrow's preview with stall/deload reasoning
- [13-01]: determine_next_session() and _per_exercise_advice() deleted from engine.py
- [07-01]: Claude config section is fully optional with defaults -- existing config.yaml files work without modification
- [07-01]: call_claude() returns (text, stop_reason) tuple -- callers updated in Plan 02
- [07-01]: Removed ## Daily Targets section from system prompt -- locked to 4 sections only
- [07-01]: Missing data labeled 'unavailable' instead of 'N/A' for Claude to skip gracefully
- [07-01]: PRs filtered to today's session exercises to keep prompt focused
- [07-02]: Fixed 5lb tolerance for weight overrides (covers standard 2.5-5lb progression increments)
- [07-02]: Fallback coaching note is simple -- stall info already embedded in session_plan_text
- [07-02]: body_comp_measured_date uses yesterday unconditionally (pipeline always fetches Withings for previous day)
- [07-02]: Weight overrides always applied even on valid briefs (engine targets more reliable than Claude)
- [08-01]: SMTP_SSL port 465 chosen over STARTTLS port 587 (simpler, TLS from start)
- [08-01]: GMAIL_APP_PASSWORD optional in config.py (empty string default) so existing setups don't break
- [08-01]: send_brief_smtp reads password from config module, not as parameter
- [08-02]: Logger namespace "fitness_brief" shared between main.py and mailer.py
- [08-02]: Dry-run HTML saved to logs/dry_run/ with date-stamped filename
- [08-02]: SMTP failure triggers save_brief_fallback() so brief is never lost
- [08-02]: Non-brief code paths unchanged (--fetch, --sync-workouts, standalone --dry-run)
- [08-03]: launchd plist uses StartCalendarInterval with UTC hour/minute converted from config.yaml local time
- [08-03]: Auto-wake tip added to setup output per user request (Mac must be powered on for launchd)
- [08-03]: Cloud deployment deferred to next milestone as user-requested todo
- [09-01]: Fitbit uses direct call (not retry_fetch) since fetch_all_biometrics catches errors internally; fallback to SQLite last-known values
- [09-01]: Retry delays (2s, 5s, 10s) for Workouts and Withings sources
- [09-01]: All-sources-failed sends error-only email, not a brief
- [09-01]: DATA AVAILABILITY section prepended to Claude prompt only when at least one source is non-OK
- [10-01]: Exercise name max_length=100, session title max_length=200, profile fields 10-50 chars for sanitization
- [10-02]: Shape validation logs warnings and returns defaults (no exceptions from validation)
- [10-02]: Unified 60s timeout across all external API calls (Fitbit, Withings, Hevy)
- [10-02]: signal.alarm(180) global timeout for pipeline (Unix-only, appropriate for macOS launchd)
- [post-phase]: Daily Targets section added as 5th brief section — Claude provides training/rest-day macros, hydration, step goal
- [post-phase]: Session duration estimate added to workout header (~Xmin | N exercises)
- [post-phase]: "None trend" replaced with human-readable fallback ("trend data building")
- [post-phase]: MAINTENANCE sessions reframed positively ("lock in form, hit top of rep ranges")
- [post-phase]: Coaching note prompt requires unique, data-specific insight (never generic)
- [post-phase]: System prompt enforces 120-130g protein minimum (up from 2.0g/kg)
- [post-phase]: Hallucination detector updated to strip bold/colons and filter nutrition terms (avoids false positives on Daily Targets)
- [post-phase]: Withings queries today first (not yesterday) so morning weigh-ins aren't marked stale
- [11-01]: ChainerBackend auto-selects best keyring (macOS Keychain on Mac, SecretService on Linux)
- [11-01]: CryptFileKeyring imported lazily only when primary keyring raises NoKeyringError/KeyringError
- [11-01]: Tokens stored as JSON strings via json.dumps/json.loads for keyring compatibility
- [12-01]: SEC-10: drive.readonly kept per user decision -- account isolation makes it acceptable
- [12-01]: SEC-14: Dedicated OS user marked optional for personal machines
- [11-03]: Double-quoted YAML for pygrep regex to avoid single-quote conflicts in pattern
- [11-03]: enforce_file_permissions() runs before load_dotenv() to lock files before reading
- [11-03]: requests-oauthlib pinned explicitly as transitive dep of fitbit library
- [11-02]: All 9 token_store.json callsites migrated to token_manager (keychain-backed)
- [11-02]: json/os imports removed from files where only used for token persistence
- [11-02]: drive_fetcher token_path params kept with defaults for backward compatibility
- [13-02]: No pytest dependency for E2E tests -- simple assert + custom runner for zero-dep black-box tests
- [13-02]: Degradation tests removed -- cannot mock across subprocess boundary

### Pending Todos

- [Next milestone]: Scope cloud deployment (cost/benefit) as alternative to local launchd — removes dependency on Mac being powered on.

### Blockers/Concerns

- Hevy API costs money -- user chose Strong CSV as primary data source (free). Hevy API code remains as optional upgrade.
- Gmail OAuth token expiry concern RESOLVED -- Phase 8 Plan 01 replaced Gmail API with SMTP + App Password.

## Session Continuity

Last session: 2026-03-09
Stopped at: PROJECT COMPLETE -- all 13 phases, 30 plans executed.
Resume file: None
