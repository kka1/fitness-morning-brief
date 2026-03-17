# Roadmap: Fitness Morning Brief

## Milestones

- ✅ **v1 Core Pipeline** - Phases 1-13 (shipped 2026-03-09)
- 🚧 **v2 Conversational + Nutrition + Cardio** - Phases 14-16 (in progress)

## Phases

**Phase Numbering:**
- Integer phases (1, 2, 3): Planned milestone work
- Decimal phases (2.1, 2.2): Urgent insertions (marked with INSERTED)

Decimal phases appear between their surrounding integers in numeric order.

<details>
<summary>✅ v1 Core Pipeline (Phases 1-13) - SHIPPED 2026-03-09</summary>

- [x] **Phase 1: Foundation & API Validation** - Project scaffolding, config structure, and live verification that Fitbit Web API works
- [x] **Phase 2: Fitbit Integration** - Pull sleep stages, HRV, heart data, SpO2, breathing rate, skin temp, VO2 Max from Fitbit Web API
- [x] **Phase 3: Withings Integration** - Pull body composition data with OAuth token refresh
- [x] **Phase 4: Workout Data Integration** - Ingest workout history from Hevy API and Strong CSV fallback, store in SQLite
- [x] **Phase 5: Body Composition Analysis** - Compute rolling averages, weekly rate of change, and trend flags
- [x] **Phase 6: Readiness & Coaching Engine** - HRV-based readiness scoring, session rotation, progressive overload targets, rest day logic
- [x] **Phase 7: AI Brief Generation** - Build structured prompt from all data and get coaching response from Claude
- [x] **Phase 8: Email Delivery & Operations** - Gmail HTML email, scheduling, failure alerts, logging
- [x] **Phase 9: Graceful Degradation & End-to-End** - Missing data handling, dry-run mode, full pipeline integration test
- [x] **Phase 10: Runtime Security Hardening** - CSV sanitization, API response validation, absolute paths, PII audit, global timeouts
- [x] **Phase 11: Credential & Token Security** - Keychain token storage, file permissions, pre-commit hooks, pinned dependencies
- [x] **Phase 12: Operations Security & Documentation** - Drive scope narrowing, credential rotation guide, log auto-deletion, account isolation docs
- [x] **Phase 13: Tech Debt Cleanup** - Wire orphaned coaching functions, fix E2E test architecture, Withings logging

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
**Plans**: 4 plans

Plans:
- [x] 02-01-PLAN.md — BiometricData dataclass, fetch_all_biometrics(), enhanced sleep with stages, expires_at fix
- [x] 02-02-PLAN.md — Wire --fetch flag in main.py for CLI biometric output
- [x] 02-03-PLAN.md — [GAP] Extend BiometricData + extract deepRmssd/HR zones + add SpO2/BR/skin temp/AZM/VO2 Max/ECG fetchers
- [x] 02-04-PLAN.md — [GAP] Wire new fetchers into fetch_all_biometrics() + update --fetch output

### Phase 3: Withings Integration
**Goal**: Pipeline reliably fetches weight, body fat %, and muscle mass from Withings with automatic token refresh
**Depends on**: Phase 1
**Requirements**: DATA-02, OPS-03
**Plans**: 2 plans

Plans:
- [x] 03-01-PLAN.md — Withings OAuth setup script and token management (load/save/refresh)
- [x] 03-02-PLAN.md — BodyComposition dataclass, fetcher with value decoding and stale-data fallback

### Phase 4: Workout Data Integration
**Goal**: Pipeline ingests workout history from Hevy API (or Strong CSV fallback) and stores it in SQLite for history queries
**Depends on**: Phase 1
**Requirements**: DATA-03, DATA-04, DATA-05
**Plans**: 3 plans

Plans:
- [x] 04-01-PLAN.md — SQLite schema, WorkoutStore data access layer with ExerciseSet/WorkoutSession dataclasses
- [x] 04-02-PLAN.md — Hevy API client with pagination, incremental sync, and edit detection
- [x] 04-03-PLAN.md — Strong CSV parser (fallback) and unified sync_workouts() fallback chain

### Phase 5: Body Composition Analysis
**Goal**: Pipeline computes meaningful body composition trends from stored Withings data
**Depends on**: Phase 3
**Requirements**: BODY-01, BODY-02
**Plans**: 1 plan

Plans:
- [x] 05-01-PLAN.md — Multi-day Withings fetch + analyze_body_composition() with rolling averages, rate of change, trend labels, and alert flags

### Phase 6: Readiness & Coaching Engine
**Goal**: Pipeline produces a readiness verdict with reasoning, knows which session is next, and calculates specific overload targets per exercise
**Depends on**: Phase 2, Phase 4
**Requirements**: COACH-01, COACH-02, COACH-03, COACH-04, COACH-05
**Plans**: 3 plans

Plans:
- [x] 06-01-PLAN.md — HRV readiness scoring with 14-day baseline, sleep modifier, cold start, and ReadinessResult dataclass
- [x] 06-02-PLAN.md — WorkoutStore query extensions for exercise history and session info
- [x] 06-03-PLAN.md — Session rotation tracker, progressive overload calculator, and stall detection

### Phase 7: AI Brief Generation
**Goal**: All data flows into a structured Claude prompt that produces a 4-section morning brief grounded in the user's actual numbers
**Depends on**: Phase 5, Phase 6
**Requirements**: AI-01, AI-02, AI-03
**Plans**: 2 plans

Plans:
- [x] 07-01-PLAN.md — Config-driven Claude settings, prompt enhancements (freshness labels, section headers, engine target constraints)
- [x] 07-02-PLAN.md — Response validation (4-section check, hallucination detection, weight override), retry-then-fallback, main.py wiring

### Phase 8: Email Delivery & Operations
**Goal**: Morning brief arrives as a well-formatted HTML email at 8:30 AM CST, and pipeline failures produce alert emails
**Depends on**: Phase 7
**Requirements**: OPS-01, OPS-04, OPS-05, OPS-06
**Plans**: 3 plans

Plans:
- [x] 08-01-PLAN.md — SMTP sender with Gmail App Password, config updates, error alert function
- [x] 08-02-PLAN.md — Structured logging, pipeline error handling, enhanced dry-run
- [x] 08-03-PLAN.md — launchd plist setup script for daily scheduling

### Phase 9: Graceful Degradation & End-to-End
**Goal**: Pipeline sends a useful brief even when data sources are partially unavailable, and the full pipeline works end-to-end
**Depends on**: Phase 8
**Requirements**: OPS-02
**Plans**: 2 plans

Plans:
- [x] 09-01-PLAN.md — FetchResult dataclass, retry with backoff, degradation-aware prompts and HTML notices, all-sources-failed email
- [x] 09-02-PLAN.md — E2E integration test with happy-path validation and per-source degradation scenarios

### Phase 10: Runtime Security Hardening
**Goal**: All external inputs are sanitized, API responses validated, and runtime safety enforced so the pipeline is resistant to injection, malformed data, and hung processes
**Depends on**: Phase 9
**Requirements**: SEC-04, SEC-05, SEC-07, SEC-08, SEC-13
**Plans**: 2 plans

Plans:
- [x] 10-01-PLAN.md — Prompt injection sanitization (sanitize_prompt_text) and PII audit of Claude prompts
- [x] 10-02-PLAN.md — API response shape validation, absolute path resolution, global pipeline timeout

### Phase 11: Credential & Token Security
**Goal**: OAuth tokens stored securely, sensitive files protected, dependencies locked, and secrets can't accidentally be committed
**Depends on**: Phase 9
**Requirements**: SEC-01, SEC-02, SEC-03, SEC-06
**Plans**: 3 plans

Plans:
- [x] 11-01-PLAN.md — Keychain-backed token_manager.py with cryptfile fallback and JSON migration
- [x] 11-02-PLAN.md — Wire all 9 callsites across 5 files to use token_manager
- [x] 11-03-PLAN.md — Pre-commit secret detection, chmod 600 enforcement, exact-pinned dependencies

### Phase 12: Operations Security & Documentation
**Goal**: Deployment follows security best practices with narrowed OAuth scopes, credential rotation guidance, and automated log hygiene
**Depends on**: Phase 9
**Requirements**: SEC-09, SEC-10, SEC-11, SEC-12, SEC-14, SEC-15
**Plans**: 1 plan

Plans:
- [x] 12-01-PLAN.md — Security guide covering account isolation, credential rotation, OS user, and log hygiene

### Phase 13: Tech Debt Cleanup
**Goal**: Wire orphaned coaching functions into the pipeline, fix E2E test architecture, and standardize logging
**Depends on**: Phase 10
**Requirements**: None (tech debt)
**Plans**: 2 plans

Plans:
- [x] 13-01-PLAN.md — Wire determine_today_plan + SessionPlan into pipeline, update format_session_plan, rest day behavior, logging fix
- [x] 13-02-PLAN.md — Rewrite test_e2e.py as subprocess-based black-box test

</details>

### v2 Conversational + Nutrition + Cardio (In Progress)

**Milestone Goal:** Make the brief interactive (reply-to-adjust), nutrition-aware (daily macro coaching from Cronometer data via Fitbit), and cardio-smart (recovery-based zone 2 recommendations to improve HRV/RHR).

- [x] **Phase 14: Nutrition Coaching** - Pull macros from Fitbit food API, display intake vs targets, Claude-driven daily macro adjustment
- [x] **Phase 15: Zone 2 Cardio & Sauna** - Recovery-gated cardio recommendations with HR targets, modality options, weekly tracking, and sauna
- [ ] **Phase 16: Conversational Email Replies** - IMAP reply detection, resend and free-text adjustment, loop prevention, launchd scheduling

## Phase Details

### Phase 14: Nutrition Coaching
**Goal**: User receives daily macro coaching in their morning brief -- yesterday's intake compared to today's dynamically adjusted targets, with protein floor enforcement and graceful handling of missing nutrition data
**Depends on**: Phase 13 (v1 complete)
**Requirements**: NUTR-01, NUTR-02, NUTR-03, NUTR-04, NUTR-05, NUTR-06, NUTR-07
**Success Criteria** (what must be TRUE):
  1. Morning brief displays yesterday's protein, carbs, and fat intake in grams, pulled from Fitbit food API (Cronometer sync)
  2. Claude's Daily Targets section shows different macro targets for training days vs rest days (higher carbs on training days)
  3. When yesterday's intake was significantly over or under targets, Claude's coaching acknowledges it and adjusts today's recommendation accordingly
  4. Protein target never drops below 100g regardless of training day or Claude's recommendation
  5. When no nutrition data is available (user didn't log in Cronometer), brief still sends with a "no nutrition data" note instead of crashing
**Plans**: 3 plans

Plans:
- [x] 14-01-PLAN.md — Fitbit nutrition scope, NutritionData dataclass, fetch_nutrition(), config, SQLite storage
- [x] 14-02-PLAN.md — MacroTargets engine: carb cycling, compensation, protein/fat floors, weekly averages
- [x] 14-03-PLAN.md — Prompt integration, email nutrition card with progress bars, pipeline wiring

### Phase 15: Zone 2 Cardio & Sauna
**Goal**: User receives recovery-gated zone 2 cardio recommendations on non-lifting days with a concrete heart rate target, duration scaled to readiness, multiple modality options, and optional sauna suggestion
**Depends on**: Phase 14
**Requirements**: CARDIO-01, CARDIO-02, CARDIO-03, CARDIO-04, CARDIO-05, CARDIO-06, CARDIO-07, CARDIO-08
**Success Criteria** (what must be TRUE):
  1. On rest days with green or strong yellow readiness, brief recommends a zone 2 cardio session with a specific heart rate range in bpm (calculated from user's age and resting HR via Karvonen formula)
  2. Cardio session duration scales with readiness (up to 45 min on green, shorter on yellow) and never exceeds 45 minutes
  3. Each cardio recommendation includes 2-3 modality options from the configured list (treadmill, walking pad + weighted vest, outdoor run, elliptical, stairmaster)
  4. Pipeline tracks completed cardio sessions and stops recommending after 3 sessions in a given week (ramp-up: 1/week for 2 weeks, 2/week for 2 weeks, then up to 3)
  5. On appropriate rest days, brief includes an optional sauna recommendation as a recovery tool
**Plans**: 3 plans

Plans:
- [x] 15-01-PLAN.md — Cardio config, Fitbit activity log fetcher, SQLite cardio tracking tables
- [x] 15-02-PLAN.md — CardioRecommendation dataclass, Karvonen zone 2 HR, compute_cardio_plan() engine
- [x] 15-03-PLAN.md — Prompt integration, pipeline wiring, ramp-up advancement

### Phase 16: Conversational Email Replies
**Goal**: User can reply to their morning brief email to get an adjusted brief -- "resend" triggers a fresh data pull, free-text replies are interpreted by Claude, and the system never enters an infinite email loop
**Depends on**: Phase 15
**Requirements**: REPLY-01, REPLY-02, REPLY-03, REPLY-04, REPLY-05, REPLY-06, REPLY-07, REPLY-08
**Success Criteria** (what must be TRUE):
  1. Replying "resend" to the morning brief triggers a full pipeline re-run and delivers a new brief with fresh data within 5 minutes
  2. Replying with free text (e.g., "only 30 min today" or "swap squats for lunges") produces a Claude-adjusted brief that respects the constraint while keeping all other sections intact
  3. Adjusted briefs arrive as new standalone emails (not threaded replies) with all v2 sections (nutrition, cardio) included
  4. The system never replies to its own emails -- loop prevention is enforced via Message-ID tracking and rate limiting
  5. Reply detection runs via launchd every 10 minutes between 10 AM and 1 PM CST daily, and does not run outside that window
**Plans**: 4 plans

Plans:
- [ ] 16-01-PLAN.md — Message-ID tracking infrastructure, reply SQLite tables, config section
- [ ] 16-02-PLAN.md — reply_watcher.py core: IMAP polling, intent classification, resend/keyword handlers
- [ ] 16-03-PLAN.md — Mode-aware morning pipeline: sick/vacation system prompts, auto-expiry
- [ ] 16-04-PLAN.md — Claude adjustment handler, mode handlers, launchd plist, end-to-end verification

## Progress

**Execution Order:**
- v1: 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8 -> 9 -> 10/11/12 (parallel) -> 13
- v2: 14 -> 15 -> 16

| Phase | Milestone | Plans Complete | Status | Completed |
|-------|-----------|----------------|--------|-----------|
| 1. Foundation & API Validation | v1 | 2/2 | Complete | 2026-03-04 |
| 2. Fitbit Integration | v1 | 4/4 | Complete | 2026-03-05 |
| 3. Withings Integration | v1 | 2/2 | Complete | 2026-03-04 |
| 4. Workout Data Integration | v1 | 3/3 | Complete | 2026-03-05 |
| 5. Body Composition Analysis | v1 | 1/1 | Complete | 2026-03-05 |
| 6. Readiness & Coaching Engine | v1 | 3/3 | Complete | 2026-03-05 |
| 7. AI Brief Generation | v1 | 2/2 | Complete | 2026-03-08 |
| 8. Email Delivery & Operations | v1 | 3/3 | Complete | 2026-03-09 |
| 9. Graceful Degradation & End-to-End | v1 | 2/2 | Complete | 2026-03-09 |
| 10. Runtime Security Hardening | v1 | 2/2 | Complete | 2026-03-09 |
| 11. Credential & Token Security | v1 | 3/3 | Complete | 2026-03-09 |
| 12. Operations Security & Docs | v1 | 1/1 | Complete | 2026-03-09 |
| 13. Tech Debt Cleanup | v1 | 2/2 | Complete | 2026-03-09 |
| 14. Nutrition Coaching | v2 | 3/3 | Complete | 2026-03-13 |
| 15. Zone 2 Cardio & Sauna | v2 | 3/3 | Complete | 2026-03-13 |
| 16. Conversational Email Replies | v2 | 0/4 | Not started | - |
