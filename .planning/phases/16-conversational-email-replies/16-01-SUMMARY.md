---
phase: 16-conversational-email-replies
plan: 01
subsystem: email, database
tags: [smtp, message-id, sqlite, imap, reply-tracking]

# Dependency graph
requires:
  - phase: 15-zone2-cardio-sauna
    provides: "cardio_state singleton pattern, WorkoutStore schema conventions"
provides:
  - "brief_messages table for Message-ID tracking"
  - "user_modes table for sick/vacation mode"
  - "reply_log table for dedup and daily cap"
  - "send_brief_smtp returns (bool, str) with Message-ID"
  - "REPLY_CONFIG in config.py with window/cap settings"
affects: [16-02, 16-03, reply-watcher, loop-prevention]

# Tech tracking
tech-stack:
  added: [email.utils.make_msgid]
  patterns: ["Message-ID on all outgoing emails", "reply tracking via SQLite"]

key-files:
  created: []
  modified:
    - "workout_store.py"
    - "mailer.py"
    - "main.py"
    - "config.py"
    - "config.example.yaml"

key-decisions:
  - "Message-ID domain: fitness-brief.local (RFC 2822 compliant, identifiable)"
  - "Brief text stored alongside Message-ID for Claude context in reply handling"
  - "user_modes uses singleton row pattern (id=1 CHECK) matching cardio_state"

patterns-established:
  - "Message-ID tracking: every outgoing email gets a unique ID stored in SQLite"
  - "Reply infrastructure: brief_messages + reply_log + user_modes as Phase 16 foundation"

# Metrics
duration: 8min
completed: 2026-03-17
---

# Phase 16 Plan 01: Message-ID Tracking and Reply Config Summary

**Message-ID headers on all outgoing briefs with SQLite storage, reply log/dedup tables, and REPLY_CONFIG from config.yaml**

## Performance

- **Duration:** 8 min
- **Started:** 2026-03-17T18:57:31Z
- **Completed:** 2026-03-17T19:05:31Z
- **Tasks:** 2
- **Files modified:** 5

## Accomplishments
- Every outgoing morning brief now has a unique RFC 2822 Message-ID header
- Message-ID + brief plain text stored in SQLite after each successful send
- Three new tables (brief_messages, user_modes, reply_log) with 10 query/store methods
- REPLY_CONFIG loaded from config.yaml with window_start, window_end, daily_cap, vacation/sick max days
- All existing callers of send_brief_smtp updated for new (bool, str) return type

## Task Commits

Each task was committed atomically:

1. **Task 1: Add reply SQLite tables and store methods** - `bfaa9be` (feat)
2. **Task 2: Add Message-ID to outgoing emails and store after send** - `47e27a2` (feat)

## Files Created/Modified
- `workout_store.py` - Three new tables (brief_messages, user_modes, reply_log) + 10 methods
- `mailer.py` - Message-ID generation via make_msgid, return type changed to tuple[bool, str]
- `main.py` - Store Message-ID + brief text after successful email send
- `config.py` - REPLY_CONFIG dict with 6 settings loaded from config.yaml
- `config.example.yaml` - Documented reply section with defaults

## Decisions Made
- Message-ID domain set to `fitness-brief.local` -- RFC 2822 compliant and identifiable for loop prevention
- Brief plain text stored alongside Message-ID so reply handler can give Claude the original brief as context
- user_modes table uses singleton row pattern (id=1 CHECK) consistent with cardio_state convention

## Deviations from Plan

None -- plan executed exactly as written.

## Issues Encountered
None

## User Setup Required
None -- no external service configuration required. Reply section in config.yaml uses sensible defaults.

## Next Phase Readiness
- Message-ID tracking foundation complete for reply detection (16-02) and loop prevention (REPLY-06)
- REPLY_CONFIG available for reply watcher polling window and daily cap enforcement
- user_modes table ready for sick/vacation mode handling

---
*Phase: 16-conversational-email-replies*
*Completed: 2026-03-17*

## Self-Check: PASSED
