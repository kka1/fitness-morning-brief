# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-03-13)

**Core value:** Remove morning decision fatigue -- wake up, open email, know exactly what to do with enough reasoning to trust or override the recommendation.
**Current focus:** v2 Phase 15 complete -- Zone 2 cardio & sauna fully integrated. Nutrition removed from pipeline (quick-001). Phase 16 (Conversational Replies) next.

## Current Position

Phase: 15 of 16 (Zone 2 Cardio & Sauna)
Plan: 3 of 3 in current phase
Status: Phase complete
Last activity: 2026-03-17 -- Completed quick-002 (smarter progressive overload logic with failure detection)

Progress: [██████████████████████████████] 98% (v1 complete, v2 phase 15 complete, phase 16 remaining)

## v1 Performance (archived)

- Total plans completed: 30
- Phases: 13
- Completed: 2026-03-09

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions table.
Key decisions relevant to v2:

- Fitbit food API confirmed working for Cronometer macro sync (user verified)
- IMAP polling with existing Gmail App Password for reply detection (no new OAuth)
- Zone 2 HR via Karvonen formula (age from config + RHR from Fitbit)
- Reply watcher as separate launchd job, not daemon
- Adjusted briefs sent as new emails, not thread replies
- max_tokens increased to 2000 for cardio prompt sections
- Nutrition/macro coaching removed from pipeline, prompts, and email (quick-001)
- Send time changed to 10 AM CST (was 7 AM) (quick-001)
- Yesterday's training status now uses actual day type from workout DB (not approximated)
- Compensation rate lowered from 0.5 to 0.3 for gentler macro adjustments
- Carbs floor raised to 50g to prevent dangerously low targets
- Nutrition card layout: today's targets first (prominent), yesterday's recap below (context)
- Case-insensitive substring matching for Fitbit cardio activity name detection (15-01)
- Singleton row pattern (id=1 CHECK) for cardio_state ramp tracking (15-01)
- Readiness distribution recomputed from stored HRV (no schema migration needed) (15-01)
- Yellow readiness: 30 min duration, no high-intensity modalities (15-02)
- Post-ramp cap: 3 if >=60% green days, else 2 (15-02)
- Resting HR falls back to 70 bpm when unavailable (15-02)
- Activity date extracted from Fitbit startTime ISO string, duration_ms -> minutes (15-03)
- Cardio pipeline is non-fatal: errors logged and skipped (15-03)
- True stall requires 3 conditions: flat 3 sessions + failure detected + no top-of-range hit (quick-002)
- Failure = >= 2 rep drop from first to last working set in same session (quick-002)
- Stall with no failure = repeat recommendation, not deload (quick-002)

### Pending Todos

- [v2]: Scope cloud deployment (cost/benefit) as alternative to local launchd

### Blockers/Concerns

- No fiber tracking needed per user decision (carbs, fat, protein only)
- Cronometer retroactive sync behavior unknown -- editing food entries in Cronometer may not update Fitbit retroactively

### Quick Tasks Completed

| # | Description | Date | Commit | Directory |
|---|-------------|------|--------|-----------|
| 001 | Remove nutrition from emails, send time to 10 AM, reply window 10-1 PM | 2026-03-17 | 576e9db | [001-remove-nutrition-from-emails-send-time-t](./quick/001-remove-nutrition-from-emails-send-time-t/) |
| 002 | Smarter progressive overload: failure detection, 3-condition stall, no-failure repeat path | 2026-03-17 | edfe442 | [002-smarter-progressive-overload-logic](./quick/002-smarter-progressive-overload-logic/) |

## Session Continuity

Last session: 2026-03-17
Stopped at: Completed quick-002 (smarter progressive overload logic)
Resume file: None
