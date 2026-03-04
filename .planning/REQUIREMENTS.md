# Requirements: Fitness Morning Brief

**Defined:** 2026-03-04
**Core Value:** Remove morning decision fatigue -- wake up, open email, know exactly what to do with enough reasoning to trust or override the recommendation.

## v1 Requirements

### Data Sources

- [ ] **DATA-01**: Pipeline pulls HRV, resting heart rate, sleep hours, and sleep score from Google Fit REST API (Pixel Watch data)
- [ ] **DATA-02**: Pipeline pulls weight, body fat %, and muscle mass from Withings API with unit conversion (`value * 10^unit`)
- [ ] **DATA-03**: Pipeline ingests workout history from Hevy API (primary) with session details, sets, reps, weight
- [ ] **DATA-04**: Pipeline ingests workout history from Strong CSV via Google Drive polling (fallback if Hevy unavailable)
- [ ] **DATA-05**: Pipeline stores fetched data in local SQLite database for history and rolling calculations

### Readiness & Coaching

- [ ] **COACH-01**: Pipeline computes readiness score (green/yellow/red) by comparing today's HRV to 14-day rolling average, with plain-English reasoning
- [ ] **COACH-02**: Pipeline defaults to yellow readiness during 14-day cold start period with "baseline building" note
- [ ] **COACH-03**: Pipeline tracks A/B/C session rotation by deriving next session from workout history
- [ ] **COACH-04**: Pipeline computes progressive overload targets per exercise (compound: +5lb, isolation: +2.5lb or +1 rep) based on last performance
- [ ] **COACH-05**: On rest days, brief includes active recovery suggestion and tomorrow's session preview with targets

### Body Composition

- [ ] **BODY-01**: Pipeline computes 7-day rolling averages for weight, body fat %, and muscle mass
- [ ] **BODY-02**: Pipeline computes weekly rate of change and flags if weight dropping too fast (>1% body weight/week) or stalling

### AI Brief

- [ ] **AI-01**: Pipeline builds structured prompt with all biometric, workout, and body comp data and sends to Claude API (claude-sonnet-4-20250514)
- [ ] **AI-02**: Claude response includes 4 sections: Readiness verdict, Today's Session (or rest day rec), Body Recomp Pulse, One Coaching Note
- [ ] **AI-03**: Prompt pins Claude to specific numbers from the data and constrains exercises to user's program

### Delivery & Operations

- [ ] **OPS-01**: Pipeline sends HTML morning brief email via Gmail at 8:30 AM CST daily
- [ ] **OPS-02**: Pipeline handles missing data gracefully -- sends degraded brief with available data and flags gaps
- [ ] **OPS-03**: Pipeline manages OAuth tokens for Google and Withings with automatic refresh and atomic file persistence
- [ ] **OPS-04**: Pipeline sends failure notification email if it crashes, with error details
- [ ] **OPS-05**: Pipeline logs all operations to rotating log file (fetch results, token refreshes, errors)
- [ ] **OPS-06**: Pipeline supports `--dry-run` flag to print email to stdout instead of sending

### Configuration

- [ ] **CFG-01**: Training program (A/B/C sessions with exercises) defined in `program.json`, editable without code changes
- [ ] **CFG-02**: Credentials stored in `.env` file, never in source code
- [ ] **CFG-03**: Readiness thresholds, overload increments, and other constants configurable in `config.py`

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
| Calorie/macro tracking in v1 | Chronometer handles this; integrate in v2 |
| Social/community features | Single-user personal tool |
| Workout video/animation library | Strong/Hevy handle in-gym UX |
| Real-time workout tracking | Strong/Hevy handle this; we consume their data |
| Detailed sleep stage analysis | Total hours + score sufficient for readiness |
| Cardio programming | User's goal is 3x/week strength, not endurance |
| Custom program builder | A/B/C templates in config file is sufficient |
| Gamification | Counterproductive for recovery-aware programming |
| Mobile app | Email delivery is sufficient for v1 |
| Multi-user support | Single user, personal pipeline |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| DATA-01 | Phase 2 | Pending |
| DATA-02 | Phase 3 | Pending |
| DATA-03 | Phase 4 | Pending |
| DATA-04 | Phase 4 | Pending |
| DATA-05 | Phase 4 | Pending |
| COACH-01 | Phase 6 | Pending |
| COACH-02 | Phase 6 | Pending |
| COACH-03 | Phase 6 | Pending |
| COACH-04 | Phase 6 | Pending |
| COACH-05 | Phase 6 | Pending |
| BODY-01 | Phase 5 | Pending |
| BODY-02 | Phase 5 | Pending |
| AI-01 | Phase 7 | Pending |
| AI-02 | Phase 7 | Pending |
| AI-03 | Phase 7 | Pending |
| OPS-01 | Phase 8 | Pending |
| OPS-02 | Phase 9 | Pending |
| OPS-03 | Phase 3 | Pending |
| OPS-04 | Phase 8 | Pending |
| OPS-05 | Phase 8 | Pending |
| OPS-06 | Phase 8 | Pending |
| CFG-01 | Phase 1 | Pending |
| CFG-02 | Phase 1 | Pending |
| CFG-03 | Phase 1 | Pending |

**Coverage:**
- v1 requirements: 24 total
- Mapped to phases: 24
- Unmapped: 0

---
*Requirements defined: 2026-03-04*
*Last updated: 2026-03-04 after roadmap creation*
