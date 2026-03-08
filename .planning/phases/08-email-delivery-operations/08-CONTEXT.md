# Phase 8: Email Delivery & Operations - Context

**Gathered:** 2026-03-08
**Status:** Ready for planning

<domain>
## Phase Boundary

Morning brief arrives as a well-formatted HTML email at a configurable time (default 8:30 AM CST), with dry-run support, failure alerts, structured logging, and scheduled execution via launchd. Pipeline failures produce error notification emails.

</domain>

<decisions>
## Implementation Decisions

### Email formatting
- Rich HTML cards — each section (Readiness, Session, Body Recomp, Coaching Note) in its own styled card with borders, colors
- Color-coded header banner at top of email showing readiness (green/yellow/red) at a glance
- Exercise targets displayed in table format (Exercise | Sets x Reps | Target Weight)
- Mobile-first single-column layout — most reading happens on phone

### Sending method
- SMTP with Gmail App Password as primary (no OAuth needed, no token expiry)
- No Gmail API dependency for sending — simpler and more reliable
- Error alert emails go to the same address as the morning brief

### Failure & alerting
- Pipeline crash sends error email with full traceback, which step failed, and timestamp
- If SMTP send itself fails, log the full brief to a local file so it's not lost
- Alert emails use the same SMTP connection as the morning brief

### Dry-run output
- `--dry-run` prints a plain text summary to terminal
- `--dry-run` saves full HTML to a file for browser preview
- No email sent during dry-run

### Logging
- Structured step-by-step logging: each pipeline step logged with timestamp, duration, and status
- Log files in project `logs/` directory with rotating daily files
- 30-day retention before old logs are deleted
- Log entries cover: data fetches, Claude API calls, email sends, errors

### Scheduling
- launchd plist (macOS-native), not cron
- Send time configurable in config.yaml (default 8:30 AM CST)
- Setup script auto-generates plist, copies to ~/Library/LaunchAgents/, and loads it
- Catch up on missed runs — if Mac was asleep at scheduled time, run immediately on wake

### Claude's Discretion
- HTML card styling details (shadows, borders, padding, fonts)
- Email subject line emoji and format
- Log message format and severity levels
- Exact launchd plist configuration keys
- Error email HTML template

</decisions>

<specifics>
## Specific Ideas

- Readiness banner should be immediately visible — open email, see green/yellow/red without scrolling
- SMTP with App Password avoids the Gmail OAuth testing-mode 7-day token expiry concern noted in STATE.md
- Exercise table should be scannable — glance at phone before heading to gym

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 08-email-delivery-operations*
*Context gathered: 2026-03-08*
