# Roadmap: Fitness Morning Brief

## Overview

This roadmap delivers an automated daily pipeline that pulls biometric and workout data from three sources (Fitbit Web API, Withings, Hevy/Strong), computes readiness and coaching insights, sends everything to Claude for a personalized morning brief, and emails it at 8:30 AM CST. The pipeline is built source-by-source with a shared foundation, then layered with analysis, AI generation, and operational hardening. Phase 1 validates the Fitbit Web API connection before committing to the architecture.

## Phases

**Phase Numbering:**
- Integer phases (1, 2, 3): Planned milestone work
- Decimal phases (2.1, 2.2): Urgent insertions (marked with INSERTED)

Decimal phases appear between their surrounding integers in numeric order.

- [x] **Phase 1: Foundation & API Validation** - Project scaffolding, config structure, and live verification that Fitbit Web API works
- [x] **Phase 2: Fitbit Integration** - Pull sleep stages, HRV, heart data, SpO2, breathing rate, skin temp, VO2 Max from Fitbit Web API
- [x] **Phase 3: Withings Integration** - Pull body composition data with OAuth token refresh
- [x] **Phase 4: Workout Data Integration** - Ingest workout history from Hevy API and Strong CSV fallback, store in SQLite
- [x] **Phase 5: Body Composition Analysis** - Compute rolling averages, weekly rate of change, and trend flags
- [x] **Phase 6: Readiness & Coaching Engine** - HRV-based readiness scoring, session rotation, progressive overload targets, rest day logic
- [x] **Phase 7: AI Brief Generation** - Build structured prompt from all data and get coaching response from Claude
- [x] **Phase 8: Email Delivery & Operations** - Gmail HTML email, scheduling, failure alerts, logging
- [x] **Phase 9: Graceful Degradation & End-to-End** - Missing data handling, dry-run mode, full pipeline integration test
- [x] **Phase 10: Runtime Security Hardening** - [GAP] CSV sanitization, API response validation, absolute paths, PII audit, global timeouts
- [ ] **Phase 11: Credential & Token Security** - [GAP] Keychain token storage, file permissions, pre-commit hooks, pinned dependencies
- [ ] **Phase 12: Operations Security & Documentation** - [GAP] Drive scope narrowing, credential rotation guide, log auto-deletion, account isolation docs
- [x] **Phase 13: Tech Debt Cleanup** - Wire orphaned coaching functions, fix E2E test architecture, Withings logging

## Phase Details

### Phase 1: Foundation & API Validation
**Goal**: Project structure exists with working config, credentials load from .env, and the Fitbit Web API is confirmed alive for Pixel Watch biometrics (or a fallback plan is locked in)
**Depends on**: Nothing (first phase)
**Requirements**: CFG-01, CFG-02, CFG-03
**Success Criteria** (what must be TRUE):
  1. Running `python main.py --dry-run` loads config from `.env` and `config.yaml` without errors
  2. `config.yaml` contains A/B/C session definitions with exercises, and changing it changes pipeline behavior
  3. A test script successfully authenticates with Fitbit Web API and retrieves any data point (or: a documented fallback is chosen and validated)
  4. All credentials are in `.env`, zero secrets in source code
**Plans**: 2 plans

Plans:
- [x] 01-01-PLAN.md — Project scaffolding, .env config, config.yaml validation, main.py --dry-run
- [x] 01-02-PLAN.md — Fitbit Web API validation spike and OAuth setup

### Phase 2: Fitbit Integration
**Goal**: Pipeline reliably fetches the full biometric suite from Fitbit Web API: sleep stages, HRV (daily + deep), resting HR, heart rate zones, SpO2, breathing rate, skin temperature, Active Zone Minutes, and VO2 Max
**Depends on**: Phase 1
**Requirements**: DATA-01, DATA-01a, DATA-01b, DATA-01c, DATA-01d, DATA-01e
**Success Criteria** (what must be TRUE):
  1. Running the data fetcher prints: sleep stages (light/deep/REM/wake minutes), sleep efficiency, wake count, breathing rate, SpO2 (avg/min/max), skin temp deviation
  2. Running the data fetcher prints: HRV dailyRmssd + deepRmssd, resting HR, heart rate zone minutes (Fat Burn/Cardio/Peak), Active Zone Minutes, VO2 Max range
  3. ECG data included when available; gracefully omitted when no readings exist
  4. When Fitbit has no data for a metric, the fetcher returns None for that field (not crash)
  5. OAuth token persists across runs without re-prompting for consent
**Plans**: 4 plans (2 original + 2 gap closure)

Plans:
- [x] 02-01-PLAN.md — BiometricData dataclass, fetch_all_biometrics(), enhanced sleep with stages, expires_at fix
- [x] 02-02-PLAN.md — Wire --fetch flag in main.py for CLI biometric output
- [x] 02-03-PLAN.md — [GAP] Extend BiometricData + extract deepRmssd/HR zones + add SpO2/BR/skin temp/AZM/VO2 Max/ECG fetchers
- [x] 02-04-PLAN.md — [GAP] Wire new fetchers into fetch_all_biometrics() + update --fetch output

### Phase 3: Withings Integration
**Goal**: Pipeline reliably fetches weight, body fat %, and muscle mass from Withings with automatic token refresh
**Depends on**: Phase 1
**Requirements**: DATA-02, OPS-03
**Success Criteria** (what must be TRUE):
  1. Running the Withings fetcher prints today's weight (kg and lb), body fat %, and muscle mass (kg)
  2. If no weigh-in today, fetcher returns the most recent available reading with a "stale data" flag
  3. After token expires, next run automatically refreshes the token and completes the fetch without manual intervention
  4. Token refresh uses atomic file writes (write temp, rename) so a crash mid-write never corrupts `token_store.json`
**Plans**: 2 plans

Plans:
- [x] 03-01-PLAN.md — Withings OAuth setup script and token management (load/save/refresh)
- [x] 03-02-PLAN.md — BodyComposition dataclass, fetcher with value decoding and stale-data fallback

### Phase 4: Workout Data Integration
**Goal**: Pipeline ingests workout history from Hevy API (or Strong CSV fallback) and stores it in SQLite for history queries
**Depends on**: Phase 1
**Requirements**: DATA-03, DATA-04, DATA-05
**Success Criteria** (what must be TRUE):
  1. Running the workout fetcher pulls the last 3 sessions from Hevy API with exercise names, sets, reps, and weights
  2. If Hevy is unavailable, fetcher falls back to parsing the latest Strong CSV from Google Drive and extracts the same data
  3. Fetched sessions are stored in SQLite and survive across pipeline runs
  4. Querying SQLite returns all-time per-exercise PRs (heaviest weight x reps)
**Plans**: 3 plans

Plans:
- [x] 04-01-PLAN.md — SQLite schema, WorkoutStore data access layer with ExerciseSet/WorkoutSession dataclasses
- [x] 04-02-PLAN.md — Hevy API client with pagination, incremental sync, and edit detection
- [x] 04-03-PLAN.md — Strong CSV parser (fallback) and unified sync_workouts() fallback chain

### Phase 5: Body Composition Analysis
**Goal**: Pipeline computes meaningful body composition trends from stored Withings data
**Depends on**: Phase 3
**Requirements**: BODY-01, BODY-02
**Success Criteria** (what must be TRUE):
  1. Pipeline outputs 7-day rolling averages for weight, body fat %, and muscle mass
  2. Pipeline outputs weekly rate of change for weight and flags when weight loss exceeds 1% body weight per week
  3. When fewer than 7 days of data exist, averages use available data with a "limited data" note
**Plans**: 1 plan

Plans:
- [x] 05-01-PLAN.md — Multi-day Withings fetch + analyze_body_composition() with rolling averages, rate of change, trend labels, and alert flags

### Phase 6: Readiness & Coaching Engine
**Goal**: Pipeline produces a readiness verdict with reasoning, knows which session is next, and calculates specific overload targets per exercise
**Depends on**: Phase 2, Phase 4
**Requirements**: COACH-01, COACH-02, COACH-03, COACH-04, COACH-05
**Success Criteria** (what must be TRUE):
  1. Given HRV data, engine outputs green/yellow/red readiness with a plain-English sentence explaining why (e.g., "HRV 62ms is 15% above your 14-day average of 54ms -- push hard today")
  2. During first 14 days (cold start), engine always returns yellow with a "building your baseline" message
  3. Engine correctly identifies whether today is a workout day (A, B, or C) or rest day based on workout history and rotation
  4. For workout days, engine outputs per-exercise targets: last performance + overload increment (compound +5lb, isolation +2.5lb or +1 rep)
  5. For rest days, engine outputs active recovery suggestion and tomorrow's session preview with targets
**Plans**: 3 plans

Plans:
- [x] 06-01-PLAN.md — HRV readiness scoring with 14-day baseline, sleep modifier, cold start, and ReadinessResult dataclass
- [x] 06-02-PLAN.md — WorkoutStore query extensions for exercise history and session info
- [x] 06-03-PLAN.md — Session rotation tracker, progressive overload calculator, and stall detection

### Phase 7: AI Brief Generation
**Goal**: All data flows into a structured Claude prompt that produces a 4-section morning brief grounded in the user's actual numbers
**Depends on**: Phase 5, Phase 6
**Requirements**: AI-01, AI-02, AI-03
**Success Criteria** (what must be TRUE):
  1. Prompt includes all biometric data, last 3 sessions, PRs, body comp trends, readiness verdict, and today's plan
  2. Claude response contains exactly 5 sections: Readiness, Today's Session, Daily Targets, Body Recomp Pulse, One Coaching Note
  3. Claude's exercise recommendations reference only exercises in the user's program (no invented exercises)
  4. Claude's weight/rep targets match the progressive overload numbers computed by the engine (not hallucinated)
**Plans**: 2 plans

Plans:
- [x] 07-01-PLAN.md — Config-driven Claude settings, prompt enhancements (freshness labels, section headers, engine target constraints)
- [x] 07-02-PLAN.md — Response validation (4-section check, hallucination detection, weight override), retry-then-fallback, main.py wiring

### Phase 8: Email Delivery & Operations
**Goal**: Morning brief arrives as a well-formatted HTML email at 8:30 AM CST, and pipeline failures produce alert emails
**Depends on**: Phase 7
**Requirements**: OPS-01, OPS-04, OPS-05, OPS-06
**Success Criteria** (what must be TRUE):
  1. Running the pipeline produces an HTML email in the user's Gmail inbox with readable formatting (headers, bold targets, structured sections)
  2. Running with `--dry-run` prints the full email to stdout and sends nothing
  3. If the pipeline crashes, an error notification email is sent with the traceback
  4. All pipeline operations (fetches, token refreshes, Claude calls, email sends, errors) are logged to a rotating log file
  5. Cron/launchd entry runs the pipeline at 8:30 AM CST (14:30 UTC) daily
**Plans**: 3 plans

Plans:
- [x] 08-01-PLAN.md — SMTP sender with Gmail App Password, config updates, error alert function
- [x] 08-02-PLAN.md — Structured logging, pipeline error handling, enhanced dry-run
- [x] 08-03-PLAN.md — launchd plist setup script for daily scheduling

### Phase 9: Graceful Degradation & End-to-End
**Goal**: Pipeline sends a useful brief even when data sources are partially unavailable, and the full pipeline works end-to-end
**Depends on**: Phase 8
**Requirements**: OPS-02
**Success Criteria** (what must be TRUE):
  1. With Fitbit down, pipeline sends a brief using Withings + workout data, with "HRV unavailable" flagged and readiness defaulting to yellow
  2. With Withings down, pipeline sends a brief using Fitbit + workout data, with "No weigh-in data" flagged and body comp section showing last known values
  3. With workout source down, pipeline sends a brief using biometric data only, with rest day recommendation
  4. Full pipeline runs end-to-end from data fetch to email delivery with real API calls and produces a correct morning brief
**Plans**: 2 plans

Plans:
- [x] 09-01-PLAN.md — FetchResult dataclass, retry with backoff, degradation-aware prompts and HTML notices, all-sources-failed email
- [x] 09-02-PLAN.md — E2E integration test with happy-path validation and per-source degradation scenarios

### Phase 10: Runtime Security Hardening
**Goal**: All external inputs are sanitized, API responses validated, and runtime safety enforced so the pipeline is resistant to injection, malformed data, and hung processes
**Depends on**: Phase 9
**Requirements**: SEC-04, SEC-05, SEC-07, SEC-08, SEC-13
**Gap Closure**: Closes 5 gaps from v1 audit
**Success Criteria** (what must be TRUE):
  1. Strong CSV content is sanitized/escaped before inclusion in Claude prompts (no prompt injection via workout notes)
  2. All API responses (Fitbit, Withings, Hevy) are validated for expected shape before use — malformed responses raise clear errors instead of KeyError crashes
  3. Config loader resolves all file paths to absolute paths so cron/launchd execution works regardless of working directory
  4. Claude API prompts contain no PII (name, email address) — verified by audit
  5. All external API calls have a 60-second timeout — no hung processes from unresponsive endpoints
**Plans**: 2 plans

Plans:
- [x] 10-01-PLAN.md — Prompt injection sanitization (sanitize_prompt_text) and PII audit of Claude prompts
- [x] 10-02-PLAN.md — API response shape validation, absolute path resolution, global pipeline timeout

### Phase 11: Credential & Token Security
**Goal**: OAuth tokens stored securely, sensitive files protected, dependencies locked, and secrets can't accidentally be committed
**Depends on**: Phase 9
**Requirements**: SEC-01, SEC-02, SEC-03, SEC-06
**Gap Closure**: Closes 4 gaps from v1 audit
**Success Criteria** (what must be TRUE):
  1. OAuth tokens stored in system keychain via `keyring` library; falls back to encrypted file if keychain unavailable
  2. `.env` and `token_store.json` created with chmod 600 (owner-only read/write) permissions
  3. Pre-commit hook rejects commits containing API key patterns (`sk-ant-`, OAuth tokens, client secrets)
  4. All Python dependencies in `requirements.txt` pinned to exact versions (no `>=` ranges)
**Plans**: 3 plans

Plans:
- [x] 11-01-PLAN.md — Keychain-backed token_manager.py with cryptfile fallback and JSON migration
- [x] 11-02-PLAN.md — Wire all 9 callsites across 5 files to use token_manager
- [x] 11-03-PLAN.md — Pre-commit secret detection, chmod 600 enforcement, exact-pinned dependencies

### Phase 12: Operations Security & Documentation
**Goal**: Deployment follows security best practices with narrowed OAuth scopes, credential rotation guidance, and automated log hygiene
**Depends on**: Phase 9
**Requirements**: SEC-09, SEC-10, SEC-11, SEC-12, SEC-14, SEC-15
**Gap Closure**: Closes 6 gaps from v1 audit
**Success Criteria** (what must be TRUE):
  1. Setup guide documents using a dedicated Google account (not personal) for OAuth
  2. Google Drive OAuth scope documented — `drive.readonly` kept on dedicated account (drive.file breaks CSV workflow; account isolation provides equivalent security)
  3. Setup guide documents Withings developer app registration under separate email
  4. Credential rotation guide exists with instructions for each service and quarterly rotation reminder
  5. Setup guide documents creating a dedicated OS user for cron/launchd execution
  6. Log files auto-deleted after 30 days via log rotation config or cleanup script
**Plans**: 1 plan

Plans:
- [x] 12-01-PLAN.md — Security guide covering account isolation, credential rotation, OS user, and log hygiene

### Phase 13: Tech Debt Cleanup
**Goal**: Wire orphaned coaching functions into the pipeline, fix E2E test architecture, and standardize logging
**Depends on**: Phase 10
**Requirements**: None (tech debt)
**Gap Closure**: Closes 6 tech debt items from v1 audit
**Success Criteria** (what must be TRUE):
  1. `determine_today_plan()` wired into main.py — pipeline proactively recommends rest days when rotation indicates rest
  2. `compute_overload_targets()` with stall detection and auto-deload wired into main.py — replaces simpler `_per_exercise_advice()`
  3. `test_e2e.py` tests main.py as a subprocess (black-box) instead of reimplementing pipeline logic with mock patches
  4. Withings error paths use `logging` module instead of `print()`
**Plans**: 2 plans

Plans:
- [x] 13-01-PLAN.md — Wire determine_today_plan + SessionPlan into pipeline, update format_session_plan, rest day behavior, logging fix
- [x] 13-02-PLAN.md — Rewrite test_e2e.py as subprocess-based black-box test

## Progress

**Execution Order:**
Phases execute in numeric order: 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8 -> 9 -> 10/11/12 (parallel) -> 13
Note: Phases 10, 11, and 12 can execute in parallel (all depend only on Phase 9). Phase 13 depends on Phase 10.

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Foundation & API Validation | 2/2 | Complete | 2026-03-04 |
| 2. Fitbit Integration | 4/4 | Complete | 2026-03-05 |
| 3. Withings Integration | 2/2 | Complete | 2026-03-04 |
| 4. Workout Data Integration | 3/3 | Complete | 2026-03-05 |
| 5. Body Composition Analysis | 1/1 | Complete | 2026-03-05 |
| 6. Readiness & Coaching Engine | 3/3 | Complete | 2026-03-05 |
| 7. AI Brief Generation | 2/2 | Complete | 2026-03-08 |
| 8. Email Delivery & Operations | 3/3 | Complete | 2026-03-09 |
| 9. Graceful Degradation & End-to-End | 2/2 | Complete | 2026-03-09 |
| 10. Runtime Security Hardening | 2/2 | Complete | 2026-03-09 |
| 11. Credential & Token Security | 3/3 | Complete | 2026-03-09 |
| 12. Operations Security & Docs | 1/1 | Complete | 2026-03-09 |
| 13. Tech Debt Cleanup | 2/2 | Complete | 2026-03-09 |
