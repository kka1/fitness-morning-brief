# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-03-13)

**Core value:** Remove morning decision fatigue -- wake up, open email, know exactly what to do with enough reasoning to trust or override the recommendation.
**Current focus:** v2 Phase 14 -- Nutrition Coaching (pull macros from Fitbit, daily macro targets, protein floor enforcement)

## Current Position

Phase: 14 of 16 (Nutrition Coaching)
Plan: 2 of 3 in current phase
Status: In progress
Last activity: 2026-03-13 -- Completed 14-02-PLAN.md (macro targets engine)

Progress: [███████████████████████████░░░] 89% (v1 complete, v2 phase 14: 2/3 plans)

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
- max_tokens increase to 2000 needed before adding nutrition/cardio prompt sections
- Yesterday's training status approximated using today's is_training_day for compensation calc
- Carbs floor at 0g prevents negative values after heavy compensation

### Pending Todos

- [v2]: Scope cloud deployment (cost/benefit) as alternative to local launchd

### Blockers/Concerns

- No fiber tracking needed per user decision (carbs, fat, protein only)
- Cronometer retroactive sync behavior unknown -- editing food entries in Cronometer may not update Fitbit retroactively

## Session Continuity

Last session: 2026-03-13
Stopped at: Completed 14-02-PLAN.md (macro targets engine)
Resume file: None
