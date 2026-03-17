# Requirements: Fitness Morning Brief

**Defined:** 2026-03-04
**Core Value:** Remove morning decision fatigue -- wake up, open email, know exactly what to do with enough reasoning to trust or override the recommendation.

## v1 Requirements (Complete)

### Data Sources

- [x] **DATA-01**: Pipeline pulls health data from the Fitbit Web API (Pixel Watch → Fitbit cloud) — Phase 2
- [x] **DATA-01a**: Sleep: stages, wake count, time asleep vs time in bed, sleep efficiency — Phase 2
- [x] **DATA-01b**: Sleep biometrics: overnight breathing rate, SpO2, skin temperature deviation — Phase 2
- [x] **DATA-01c**: Heart: HRV (dailyRmssd + deepRmssd), resting heart rate, heart rate zones — Phase 2
- [x] **DATA-01d**: Fitness: Active Zone Minutes, VO2 Max estimate — Phase 2
- [x] **DATA-01e**: ECG rhythm classification when available; omit gracefully when absent — Phase 2
- [x] **DATA-02**: Pipeline pulls weight, body fat %, and muscle mass from Withings API — Phase 3
- [x] **DATA-03**: Pipeline ingests workout history from Hevy API (optional) — Phase 4
- [x] **DATA-04**: Pipeline ingests workout history from Strong CSV via Google Drive polling — Phase 4
- [x] **DATA-05**: Pipeline stores fetched data in local SQLite database — Phase 4

### Readiness & Coaching

- [x] **COACH-01**: Readiness score (green/yellow/red) using HRV, resting HR, sleep quality, SpO2, skin temp — Phase 6
- [x] **COACH-02**: Yellow readiness default during 14-day cold start — Phase 6
- [x] **COACH-03**: A/B/C session rotation tracking — Phase 6
- [x] **COACH-04**: Progressive overload targets per exercise with stall detection — Phase 6
- [x] **COACH-05**: Rest day brief with active recovery suggestion and tomorrow's preview — Phase 6

### Body Composition

- [x] **BODY-01**: 7-day rolling averages for weight, body fat %, muscle mass — Phase 5
- [x] **BODY-02**: Weekly rate of change with rapid loss/stall flags — Phase 5

### AI Brief

- [x] **AI-01**: Structured prompt with all data sent to Claude API — Phase 7
- [x] **AI-02**: 5-section brief: readiness, workout, daily targets, body recomp, coaching note — Phase 7
- [x] **AI-03**: Prompt pins Claude to specific numbers and constrains exercises — Phase 7
- [x] **AI-04**: Workout header with session duration and exercise count — Post-phase
- [x] **AI-05**: Human-readable fallback for insufficient trend data — Post-phase
- [x] **AI-06**: Positive MAINTENANCE session framing — Post-phase
- [x] **AI-07**: Data-specific coaching notes (never generic) — Post-phase
- [x] **AI-08**: 120-130g protein floor enforced in system prompt — Post-phase

### Delivery & Operations

- [x] **OPS-01**: HTML morning brief email via Gmail SMTP at 8:30 AM CST — Phase 8
- [x] **OPS-02**: Graceful degradation with partial briefs — Phase 9
- [x] **OPS-03**: OAuth token management with automatic refresh — Phase 3
- [x] **OPS-04**: Failure notification email with error details — Phase 8
- [x] **OPS-05**: Rotating log file for all operations — Phase 8
- [x] **OPS-06**: `--dry-run` flag support — Phase 8

### Configuration

- [x] **CFG-01**: Training program in `program.json` — Phase 1
- [x] **CFG-02**: Credentials in `.env` — Phase 1
- [x] **CFG-03**: Configurable thresholds in `config.py` — Phase 1

### Security

- [x] **SEC-01** through **SEC-15**: Complete — Phases 10-12

## v2 Requirements

### Nutrition Coaching

- [x] **NUTR-01**: Pipeline pulls yesterday's macros (carbs, fat, protein) from Fitbit food API — Phase 14 (disabled by user choice — quick-001)
- [x] **NUTR-02**: Fitbit OAuth re-authorized with `nutrition` scope — Phase 14 (disabled by user choice — quick-001)
- [x] **NUTR-03**: Brief displays yesterday's macro intake vs today's targets — Phase 14 (disabled by user choice — quick-001)
- [x] **NUTR-04**: Claude adjusts today's macro targets based on training vs rest day — Phase 14 (disabled by user choice — quick-001)
- [x] **NUTR-05**: Claude adjusts today's targets based on yesterday's intake (over/under coaching) — Phase 14 (disabled by user choice — quick-001)
- [x] **NUTR-06**: Pipeline computes weekly rolling average for each macro — Phase 14 (disabled by user choice — quick-001)
- [x] **NUTR-07**: System enforces 100-120g daily protein floor — Phase 14 (disabled by user choice — quick-001)

### Zone 2 Cardio

- [x] **CARDIO-01**: Pipeline recommends up to 3 zone 2 cardio sessions per week on non-lifting days, gated by recovery — Phase 15
- [x] **CARDIO-02**: Cardio recommendations gated on readiness (green or strong yellow only) — Phase 15
- [x] **CARDIO-03**: Session duration scaled by readiness, capped at 45 minutes — Phase 15
- [x] **CARDIO-04**: Each recommendation includes 2-3 modality options (from: treadmill, walking pad + weighted vest, outdoor run, elliptical, stairmaster) — Phase 15
- [x] **CARDIO-05**: Personalized zone 2 HR range calculated via Karvonen formula (age + resting HR) — Phase 15
- [x] **CARDIO-06**: Sauna recommended as optional recovery on appropriate days — Phase 15
- [x] **CARDIO-07**: Pipeline tracks completed cardio sessions to enforce weekly cap of 3 — Phase 15
- [x] **CARDIO-08**: 4-week ramp-up period (1 session/week for first 2 weeks, then 2/week for 2 weeks, then up to 3) — Phase 15

### Conversational Replies

- [x] **REPLY-01**: IMAP poller detects replies to the morning brief email — Phase 16
- [x] **REPLY-02**: Poller runs via launchd every 10 minutes, 10 AM - 1 PM daily — Phase 16
- [x] **REPLY-03**: "Resend" keyword triggers full pipeline re-run with fresh data — Phase 16
- [x] **REPLY-04**: Free-text reply interpreted by Claude and generates adjusted brief — Phase 16
- [x] **REPLY-05**: Adjusted brief sent as a new email (not thread reply) — Phase 16
- [x] **REPLY-06**: Loop prevention: system never replies to its own emails — Phase 16
- [x] **REPLY-07**: Claude sees the original brief context when interpreting adjustments — Phase 16
- [x] **REPLY-08**: Time constraint handling (e.g., "only 30 min today" adjusts workout) — Phase 16

## Future Requirements (v3+)

### Smart Coaching

- **SMART-01**: Pipeline detects lift stalls (same weight/reps for 3+ sessions) and suggests deload or rep scheme change
- **SMART-02**: Pipeline tracks weekly volume per muscle group and flags if too low (<10 sets) or too high (>20 sets)
- **SMART-03**: Pipeline detects body recomp phase (cut/bulk/maintenance) from trends and adjusts coaching tone

## Out of Scope

| Feature | Reason |
|---------|--------|
| Calorie counting in brief | Focus on macro targets, not total calories |
| Specific food logging | Cronometer handles this; we consume macro totals via Fitbit sync |
| Biking/rowing as cardio | User preference — uncomfortable/disliked |
| Social/community features | Single-user personal tool |
| Workout video/animation library | Strong/Hevy handle in-gym UX |
| Real-time workout tracking | Strong/Hevy handle this; we consume their data |
| Custom program builder | A/B/C templates in config file is sufficient |
| Gamification | Counterproductive for recovery-aware programming |
| Mobile app | Email delivery is sufficient |
| Multi-user support | Single user, personal pipeline |
| Fiber tracking | User decided not needed |

## Traceability

### v1 (Complete)

| Requirement | Phase | Status |
|-------------|-------|--------|
| DATA-01 through DATA-05 | Phases 2-4 | Complete |
| COACH-01 through COACH-05 | Phase 6 | Complete |
| BODY-01, BODY-02 | Phase 5 | Complete |
| AI-01 through AI-08 | Phase 7 + Post-phase | Complete |
| OPS-01 through OPS-06 | Phases 3, 8, 9 | Complete |
| CFG-01 through CFG-03 | Phase 1 | Complete |
| SEC-01 through SEC-15 | Phases 10-12 | Complete |

### v2

| Requirement | Phase | Status |
|-------------|-------|--------|
| NUTR-01 | Phase 14 | Complete (disabled) |
| NUTR-02 | Phase 14 | Complete (disabled) |
| NUTR-03 | Phase 14 | Complete (disabled) |
| NUTR-04 | Phase 14 | Complete (disabled) |
| NUTR-05 | Phase 14 | Complete (disabled) |
| NUTR-06 | Phase 14 | Complete (disabled) |
| NUTR-07 | Phase 14 | Complete (disabled) |
| CARDIO-01 | Phase 15 | Complete |
| CARDIO-02 | Phase 15 | Complete |
| CARDIO-03 | Phase 15 | Complete |
| CARDIO-04 | Phase 15 | Complete |
| CARDIO-05 | Phase 15 | Complete |
| CARDIO-06 | Phase 15 | Complete |
| CARDIO-07 | Phase 15 | Complete |
| CARDIO-08 | Phase 15 | Complete |
| REPLY-01 | Phase 16 | Complete |
| REPLY-02 | Phase 16 | Complete |
| REPLY-03 | Phase 16 | Complete |
| REPLY-04 | Phase 16 | Complete |
| REPLY-05 | Phase 16 | Complete |
| REPLY-06 | Phase 16 | Complete |
| REPLY-07 | Phase 16 | Complete |
| REPLY-08 | Phase 16 | Complete |

**Coverage:**
- v1 requirements: 49 total (all complete)
- v2 requirements: 23 total
- Mapped to phases: 23/23
- Unmapped: 0

---
*Requirements defined: 2026-03-04*
*Last updated: 2026-03-17 -- v2 audit gap fixes (REPLY marked complete, NUTR marked disabled, REPLY-02 spec updated)*
