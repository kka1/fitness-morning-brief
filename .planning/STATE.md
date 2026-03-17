# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-03-13)

**Core value:** Remove morning decision fatigue -- wake up, open email, know exactly what to do with enough reasoning to trust or override the recommendation.
**Current focus:** v2 Phase 16 COMPLETE -- Conversational email replies fully implemented and verified. v2 milestone ready for audit.

## Current Position

Phase: 16 of 16 (Conversational Email Replies)
Plan: 4 of 4 in current phase (all complete)
Status: COMPLETE — human-verified
Last activity: 2026-03-17 -- Completed 16-04-PLAN.md (Claude adjustment, mode handlers, launchd, E2E verification)

Progress: [██████████████████████████████] 100% (v1 complete, v2 complete)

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
- Adjustment prompt preserves cardio section unless user explicitly changes/removes it (quick-003)
- True stall requires 3 conditions: flat 3 sessions + failure detected + no top-of-range hit (quick-002)
- Failure = >= 2 rep drop from first to last working set in same session (quick-002)
- Stall with no failure = repeat recommendation, not deload (quick-002)
- Message-ID domain: fitness-brief.local for outgoing emails (16-01)
- Brief text stored with Message-ID for Claude context in reply handling (16-01)
- user_modes singleton pattern (id=1 CHECK) matching cardio_state convention (16-01)
- Intent classification uses exact keyword matching, vacation uses regex patterns (16-02)
- Keyword override emails use simple HTML, not Material Design template (16-02)
- Short ambiguous replies (<3 words) get one clarification attempt only (16-02)
- Mode text appended to system prompt (additive, not replacing) -- readiness context preserved (16-03)
- Auto-expiry via ISO date string comparison at pipeline start (16-03)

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
| 003 | Fix v2 audit gaps: cardio preservation in adjustment prompt, REQUIREMENTS.md accuracy | 2026-03-17 | ef0eeae | [003-fix-v2-audit-gaps-cardio-prompt-req-docs](./quick/003-fix-v2-audit-gaps-cardio-prompt-req-docs/) |

## Session Continuity

Last session: 2026-03-17
Stopped at: quick-003 complete. v2 audit gaps closed.
Resume file: None
