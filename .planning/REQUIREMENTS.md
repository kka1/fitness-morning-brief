# Requirements: Fitness Morning Brief

**Defined:** 2026-03-04
**Core Value:** Remove morning decision fatigue -- wake up, open email, know exactly what to do with enough reasoning to trust or override the recommendation.

## v1 Requirements

### Data Sources

- [ ] **DATA-01**: Pipeline pulls health data from the Fitbit Web API (Pixel Watch → Fitbit cloud), replacing the originally planned Google Health Connect approach (which has no REST API)
- [ ] **DATA-01a**: Sleep: stages (light/deep/REM/wake minutes + 30-day averages), wake count, time asleep vs time in bed, sleep efficiency
- [ ] **DATA-01b**: Sleep biometrics: overnight breathing rate (per sleep stage), SpO2 (avg/min/max), nightly skin temperature deviation from baseline
- [ ] **DATA-01c**: Heart: HRV with both `dailyRmssd` and `deepRmssd`, resting heart rate, heart rate zones (Fat Burn/Cardio/Peak with time-in-zone and calories)
- [ ] **DATA-01d**: Fitness: Active Zone Minutes (total + per-zone breakdown), VO2 Max estimate (cardio fitness score)
- [ ] **DATA-01e**: ECG rhythm classification (Normal/AFib/Inconclusive) when user-triggered readings are available; omit gracefully when absent
- [ ] **DATA-02**: Pipeline pulls weight, body fat %, and muscle mass from Withings API with unit conversion (`value * 10^unit`)
- [ ] **DATA-03**: Pipeline ingests workout history from Hevy API (primary) with session details, sets, reps, weight
- [ ] **DATA-04**: Pipeline ingests workout history from Strong CSV via Google Drive polling (fallback if Hevy unavailable)
- [ ] **DATA-05**: Pipeline stores fetched data in local SQLite database for history and rolling calculations

### Readiness & Coaching

- [x] **COACH-01**: Pipeline computes readiness score (green/yellow/red) using HRV (daily + deep sleep RMSSD), resting HR, sleep quality (efficiency, deep/REM minutes, wake count), SpO2, and skin temp deviation — compared against personal rolling baselines, with plain-English reasoning
- [x] **COACH-02**: Pipeline defaults to yellow readiness during 14-day cold start period with "building your baseline" note
- [x] **COACH-03**: Pipeline tracks A/B/C session rotation by deriving next session from workout history
- [x] **COACH-04**: Pipeline computes progressive overload targets per exercise (compound: +5lb, isolation: +2.5lb or +1 rep) based on last performance
- [x] **COACH-05**: On rest days, brief includes active recovery suggestion and tomorrow's session preview with targets

### Body Composition

- [ ] **BODY-01**: Pipeline computes 7-day rolling averages for weight, body fat %, and muscle mass
- [ ] **BODY-02**: Pipeline computes weekly rate of change and flags if weight dropping too fast (>1% body weight/week) or stalling

### AI Brief

- [x] **AI-01**: Pipeline builds structured prompt with all biometric, workout, and body comp data and sends to Claude API (claude-sonnet-4-20250514)
- [x] **AI-02**: Claude response includes 5 sections: Readiness verdict, Today's Session (or rest day rec), Daily Targets (training/rest-day macros, hydration, step goal), Body Recomp Pulse, One Coaching Note
- [x] **AI-03**: Prompt pins Claude to specific numbers from the data and constrains exercises to user's program
- [x] **AI-04**: Workout header includes session duration estimate and exercise count (e.g., "~45 min | 6 exercises | Full Body 1")
- [x] **AI-05**: Body Recomp Pulse shows human-readable fallback when trend data is insufficient (e.g., "Weight stable at 118lb. Expect meaningful trend data in 2-3 weeks.") instead of raw "None trend"
- [x] **AI-06**: MAINTENANCE sessions framed positively ("lock in form, hit top of rep ranges to unlock progression") instead of demotivating "no progression today"
- [x] **AI-07**: Coaching note must be unique and specific to today's data (form cue for heaviest lift, sleep-based recovery insight, etc.) — never generic
- [x] **AI-08**: System prompt enforces 120-130g daily protein minimum for body recomp clients

### Delivery & Operations

- [x] **OPS-01**: Pipeline sends HTML morning brief email via Gmail at 8:30 AM CST daily
- [x] **OPS-02**: Pipeline handles missing data gracefully -- sends degraded brief with available data and flags gaps
- [ ] **OPS-03**: Pipeline manages OAuth tokens for Google and Withings with automatic refresh and atomic file persistence
- [x] **OPS-04**: Pipeline sends failure notification email if it crashes, with error details
- [x] **OPS-05**: Pipeline logs all operations to rotating log file (fetch results, token refreshes, errors)
- [x] **OPS-06**: Pipeline supports `--dry-run` flag to print email to stdout instead of sending

### Configuration

- [ ] **CFG-01**: Training program (A/B/C sessions with exercises) defined in `program.json`, editable without code changes
- [ ] **CFG-02**: Credentials stored in `.env` file, never in source code
- [ ] **CFG-03**: Readiness thresholds, overload increments, and other constants configurable in `config.py`

### Security

- [x] **SEC-01**: OAuth tokens stored using system keychain (`keyring` library) instead of plaintext JSON; fall back to encrypted file if keychain unavailable
- [x] **SEC-02**: `.env` and `token_store.json` files created with `chmod 600` (owner-only read/write) permissions
- [x] **SEC-03**: Pre-commit hook rejects commits containing API key patterns (e.g., `sk-ant-`, OAuth tokens, client secrets)
- [x] **SEC-04**: Strong CSV input sanitized before prompt inclusion — strip/escape content that could act as prompt injection
- [x] **SEC-05**: All external API responses validated for expected shape before use (Withings, Google Fit, Hevy)
- [x] **SEC-06**: Python dependencies pinned to exact versions in `requirements.txt` (no `>=` ranges)
- [x] **SEC-07**: Config loader uses absolute paths so cron execution doesn't break file resolution
- [x] **SEC-08**: No personally identifiable information (name, email) included in Claude API prompts
- [x] **SEC-09**: Google OAuth scoped to a dedicated Google account (not personal), isolating Drive/Gmail access from primary account
- [x] **SEC-10**: Google Drive scope documented — `drive.readonly` kept on dedicated account (`drive.file` breaks CSV workflow; account isolation provides equivalent security)
- [x] **SEC-11**: Withings developer app registered under a separate email, not the primary Withings account
- [x] **SEC-12**: Setup guide documents how to rotate each credential (Anthropic key, Google OAuth, Withings OAuth) with quarterly rotation reminder
- [x] **SEC-13**: Pipeline enforces a global timeout (60 seconds) so hung API calls don't leave zombie processes
- [x] **SEC-14**: Cron job runs as a dedicated OS user with minimal permissions, not the user's main login
- [x] **SEC-15**: Log files auto-deleted after 30 days to avoid accumulating personal health data on disk

## v2 Requirements

### Conversational

- **CONV-01**: User can reply to morning brief email with context ("bad night", "only 30 min") and receive updated recommendation within minutes
- **CONV-02**: Pipeline monitors Gmail inbox for replies to brief emails

### Smart Coaching

- **SMART-01**: Pipeline detects lift stalls (same weight/reps for 3+ sessions) and suggests deload or rep scheme change
- **SMART-02**: Pipeline tracks weekly volume per muscle group and flags if too low (<10 sets) or too high (>20 sets)
- **SMART-03**: Pipeline detects body recomp phase (cut/bulk/maintenance) from trends and adjusts coaching tone

### Nutrition Integration

- **NUTR-01**: Pipeline syncs with Chronometer app to pull calorie and macro data
- **NUTR-02**: Brief includes nutrition insight alongside body comp trends

## Out of Scope

| Feature | Reason |
|---------|--------|
| Calorie/macro *tracking* (food logging) in v1 | Chronometer handles this; integrate in v2. Note: Daily Targets card now provides macro *recommendations* (AI-02) but doesn't track intake |
| Social/community features | Single-user personal tool |
| Workout video/animation library | Strong/Hevy handle in-gym UX |
| Real-time workout tracking | Strong/Hevy handle this; we consume their data |
| ~~Detailed sleep stage analysis~~ | ~~Total hours + score sufficient for readiness~~ — **NOW IN SCOPE (DATA-01a/b)** |
| Cardio programming | User's goal is 3x/week strength, not endurance |
| Custom program builder | A/B/C templates in config file is sufficient |
| Gamification | Counterproductive for recovery-aware programming |
| Mobile app | Email delivery is sufficient for v1 |
| Multi-user support | Single user, personal pipeline |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| DATA-01 | Phase 2 | Complete |
| DATA-01a | Phase 2 | Complete |
| DATA-01b | Phase 2 | Complete |
| DATA-01c | Phase 2 | Complete |
| DATA-01d | Phase 2 | Complete |
| DATA-01e | Phase 2 | Complete |
| DATA-02 | Phase 3 | Complete |
| DATA-03 | Phase 4 | Complete |
| DATA-04 | Phase 4 | Complete |
| DATA-05 | Phase 4 | Complete |
| COACH-01 | Phase 6 | Complete |
| COACH-02 | Phase 6 | Complete |
| COACH-03 | Phase 6 | Complete |
| COACH-04 | Phase 6 | Complete |
| COACH-05 | Phase 6 | Complete |
| BODY-01 | Phase 5 | Complete |
| BODY-02 | Phase 5 | Complete |
| AI-01 | Phase 7 | Complete |
| AI-02 | Phase 7 | Complete |
| AI-03 | Phase 7 | Complete |
| AI-04 | Post-phase | Complete |
| AI-05 | Post-phase | Complete |
| AI-06 | Post-phase | Complete |
| AI-07 | Post-phase | Complete |
| AI-08 | Post-phase | Complete |
| OPS-01 | Phase 8 | Complete |
| OPS-02 | Phase 9 | Complete |
| OPS-03 | Phase 3 | Complete |
| OPS-04 | Phase 8 | Complete |
| OPS-05 | Phase 8 | Complete |
| OPS-06 | Phase 8 | Complete |
| CFG-01 | Phase 1 | Complete |
| CFG-02 | Phase 1 | Complete |
| CFG-03 | Phase 1 | Complete |
| SEC-01 | Phase 11 | Complete |
| SEC-02 | Phase 11 | Complete |
| SEC-03 | Phase 11 | Complete |
| SEC-04 | Phase 10 | Complete |
| SEC-05 | Phase 10 | Complete |
| SEC-06 | Phase 11 | Complete |
| SEC-07 | Phase 10 | Complete |
| SEC-08 | Phase 10 | Complete |
| SEC-09 | Phase 12 | Complete |
| SEC-10 | Phase 12 | Complete |
| SEC-11 | Phase 12 | Complete |
| SEC-12 | Phase 12 | Complete |
| SEC-13 | Phase 10 | Complete |
| SEC-14 | Phase 12 | Complete |
| SEC-15 | Phase 12 | Complete |

**Coverage:**
- v1 requirements: 49 total
- Mapped to phases: 49
- Unmapped: 0

---
*Requirements defined: 2026-03-04*
*Last updated: 2026-03-09 — added AI-04 through AI-08 (email prompt refinements from coaching critique: daily targets, session duration, trend fallbacks, positive framing, data-specific coaching, protein enforcement)*
