---
phase: 16-conversational-email-replies
plan: 02
subsystem: email
tags: [imap, gmail, intent-classification, reply-detection, smtp]

# Dependency graph
requires:
  - phase: 16-01
    provides: brief_messages/reply_log tables, send_brief_smtp Message-ID return, REPLY_CONFIG
provides:
  - reply_watcher.py with IMAP polling, intent classification, keyword override handlers
  - Standalone script callable by launchd for reply detection
affects: [16-03, 16-04]

# Tech tracking
tech-stack:
  added: [imaplib, fcntl]
  patterns: [IMAP HEADER search for In-Reply-To, flock-based process locking, 3-layer loop prevention]

key-files:
  created: [reply_watcher.py]
  modified: []

key-decisions:
  - "Intent classification uses exact keyword matching (not fuzzy) for reliability"
  - "Vacation detection uses regex patterns due to varied phrasing"
  - "Short replies (<3 words, no question mark) classified as ambiguous"
  - "Keyword overrides send standalone emails with simple HTML (not Material Design template)"
  - "One retry on IMAP connection failure before giving up"

patterns-established:
  - "Reply handler pattern: extract_reply_text -> classify_intent -> route to handler"
  - "Adjusted briefs stored with brief_type='adjusted' or 'clarification' for tracking"

# Metrics
duration: 2min
completed: 2026-03-17
---

# Phase 16 Plan 02: Reply Watcher Summary

**IMAP reply watcher with intent classification for resend, keyword overrides, and clarification -- 3-layer loop prevention**

## Performance

- **Duration:** 2 min
- **Started:** 2026-03-17T19:03:03Z
- **Completed:** 2026-03-17T19:05:17Z
- **Tasks:** 1
- **Files modified:** 1

## Accomplishments
- Complete reply_watcher.py (354 lines) with IMAP polling, intent classification, and 5 handler types
- 3-layer loop prevention: Message-ID check, In-Reply-To scoping, daily cap enforcement
- Intent classification covering 9 intents: resend, rest/deload/skip overrides, sick, vacation, back, adjustment, ambiguous
- Lock file (flock) prevents race conditions with morning pipeline
- Time window enforcement exits silently outside configured reply window

## Task Commits

Each task was committed atomically:

1. **Task 1: Create reply_watcher.py with IMAP polling, intent classification, and basic handlers** - `cd3367c` (feat)

## Files Created/Modified
- `reply_watcher.py` - Standalone reply watcher script with IMAP polling, intent classification, keyword override handlers, resend via subprocess, clarification emails, lock file management

## Decisions Made
- Intent classification uses exact keyword set matching for reliability; vacation uses regex for varied phrasing
- Short ambiguous replies (<3 words) get one clarification attempt, no follow-up
- Keyword override emails use simple HTML wrapper rather than full Material Design template
- Single IMAP retry on connection failure, then give up (launchd will retry in 10 min)

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

None.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness
- reply_watcher.py ready for Plan 03 (Claude-powered free-text adjustments)
- Sick/vacation/adjustment/mode_exit handlers stubbed and logged, ready for Plan 04
- All handler routing in main() is extensible via the intent routing block

---
*Phase: 16-conversational-email-replies*
*Completed: 2026-03-17*

## Self-Check: PASSED
