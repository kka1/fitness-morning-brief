---
phase: 08-email-delivery-operations
plan: 01
subsystem: email
tags: [smtp, gmail, app-password, smtplib, ssl]

# Dependency graph
requires:
  - phase: 07-ai-brief-generation
    provides: format_brief_html and Claude brief pipeline
provides:
  - send_brief_smtp() SMTP sender with Gmail App Password
  - send_error_alert() crash notification with traceback
  - save_brief_fallback() local file save when SMTP fails
  - GMAIL_APP_PASSWORD, SEND_TIME, TIMEZONE, LOG_RETENTION_DAYS, LOG_DIR config values
affects: [08-02 (logging/dry-run), 08-03 (launchd scheduling), main.py pipeline]

# Tech tracking
tech-stack:
  added: []  # all stdlib: smtplib, ssl, logging, traceback
  patterns:
    - "SMTP_SSL context manager for Gmail sending"
    - "Separate auth error handling with user-friendly message"
    - "Fallback file save when email send fails"

key-files:
  created: []
  modified:
    - mailer.py
    - config.py
    - .env.example
    - config.example.yaml
    - main.py

key-decisions:
  - "SMTP_SSL port 465 (TLS from start) over STARTTLS port 587"
  - "GMAIL_APP_PASSWORD is optional in config.py (empty string default) so existing setups don't break on import"
  - "send_brief_smtp reads password from config module, not as parameter (simpler caller interface)"

patterns-established:
  - "SMTP sending pattern: ssl.create_default_context + SMTP_SSL context manager with 30s timeout"
  - "Error alert pattern: send_error_alert(error, step, to) for any pipeline crash"
  - "Fallback save pattern: save_brief_fallback(text, html) when SMTP fails"

# Metrics
duration: 2min
completed: 2026-03-08
---

# Phase 8 Plan 1: SMTP Email Sender Summary

**Gmail SMTP sender with App Password replacing OAuth-dependent Gmail API, plus error alerts and fallback file save**

## Performance

- **Duration:** ~2 min
- **Started:** 2026-03-09T00:09:53Z
- **Completed:** 2026-03-09T00:12:22Z
- **Tasks:** 2 (+ 1 deviation fix)
- **Files modified:** 5

## Accomplishments
- Replaced Gmail REST API sender with smtplib.SMTP_SSL (no OAuth token expiry)
- Added send_error_alert() for pipeline crash notifications with full traceback
- Added save_brief_fallback() to save briefs locally when SMTP fails
- Updated config.py with GMAIL_APP_PASSWORD, SEND_TIME, TIMEZONE, LOG_RETENTION_DAYS, LOG_DIR
- Updated .env.example and config.example.yaml with new fields

## Task Commits

Each task was committed atomically:

1. **Task 1: Update config.py, .env.example, and config.example.yaml** - `1dbaff7` (feat)
2. **Task 2: Replace Gmail API sender with SMTP + add error alert function** - `2e78735` (feat)
3. **Deviation fix: Update main.py caller** - `8410db2` (fix)

## Files Created/Modified
- `mailer.py` - Replaced send_brief() with send_brief_smtp(), added send_error_alert() and save_brief_fallback(), removed requests/Gmail API imports
- `config.py` - Added GMAIL_APP_PASSWORD, SEND_TIME, TIMEZONE, LOG_RETENTION_DAYS, LOG_DIR
- `.env.example` - Added GMAIL_APP_PASSWORD placeholder with setup instructions
- `config.example.yaml` - Added email and logging config sections
- `main.py` - Updated import and call from send_brief to send_brief_smtp

## Decisions Made
- SMTP_SSL on port 465 chosen over STARTTLS on port 587 (simpler, TLS from connection start)
- GMAIL_APP_PASSWORD kept optional (empty string default) so existing setups don't break on import
- send_brief_smtp reads password from config module rather than taking it as parameter
- Removed `import requests` and `from drive_fetcher import ...` from mailer.py entirely

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Updated main.py caller from send_brief to send_brief_smtp**
- **Found during:** Post-task verification
- **Issue:** main.py still imported and called the old send_brief() function which no longer exists
- **Fix:** Updated import to send_brief_smtp and updated the function call
- **Files modified:** main.py
- **Verification:** `python -c "import main"` succeeds
- **Committed in:** 8410db2

---

**Total deviations:** 1 auto-fixed (1 blocking)
**Impact on plan:** Essential fix -- main.py would have crashed without it. No scope creep.

## Issues Encountered
None

## User Setup Required

GMAIL_APP_PASSWORD must be configured before email sending works:
1. Enable 2-Step Verification on Google Account
2. Go to myaccount.google.com/apppasswords
3. Generate a 16-character App Password for "Mail"
4. Add to .env: `GMAIL_APP_PASSWORD=xxxxxxxxxxxx`

## Next Phase Readiness
- SMTP sending foundation complete, ready for Plan 02 (logging, dry-run, main.py wiring)
- All existing HTML formatting functions preserved unchanged
- No blockers

## Self-Check: PASSED

---
*Phase: 08-email-delivery-operations*
*Completed: 2026-03-08*
