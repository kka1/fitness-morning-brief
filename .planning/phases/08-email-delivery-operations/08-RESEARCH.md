# Phase 8: Email Delivery & Operations - Research

**Researched:** 2026-03-08
**Domain:** SMTP email sending, Python logging, macOS launchd scheduling
**Confidence:** HIGH

## Summary

Phase 8 converts the existing Gmail API email sender (`mailer.py`) to use SMTP with Gmail App Passwords, adds structured logging with rotating files, implements dry-run and error alerting, and sets up launchd scheduling. The existing `mailer.py` already has a mature HTML template system with Material Design cards, zone gauges, and section parsing -- it just needs the sending method replaced (Gmail API to SMTP) and operational infrastructure added.

The codebase currently sends via the Gmail REST API using OAuth tokens from `drive_fetcher.py`. The user's locked decision is to replace this with SMTP + App Password, which eliminates token expiry concerns entirely. Python's standard library (`smtplib`, `logging`, `logging.handlers`) provides everything needed -- no new dependencies required.

**Primary recommendation:** Replace the Gmail API `send_brief()` function with `smtplib.SMTP_SSL` on port 465, add `TimedRotatingFileHandler` logging, wrap `main.py` in a try/except that sends error emails on crash, and generate a launchd plist via a setup script.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- **Email formatting**: Rich HTML cards per section (Readiness, Session, Body Recomp, Coaching Note) with color-coded readiness banner. Exercise targets in table format. Mobile-first single-column layout.
- **Sending method**: SMTP with Gmail App Password (no OAuth, no token expiry). No Gmail API dependency for sending. Error alerts go to same address.
- **Failure & alerting**: Pipeline crash sends error email with full traceback, step name, timestamp. If SMTP fails, log full brief to local file. Alert emails use same SMTP connection.
- **Dry-run output**: `--dry-run` prints plain text summary to terminal AND saves full HTML to file for browser preview. No email sent.
- **Logging**: Structured step-by-step logging with timestamp, duration, status per step. Daily rotating log files in `logs/` directory. 30-day retention. Covers: data fetches, Claude API calls, email sends, errors.
- **Scheduling**: launchd plist (macOS-native). Send time configurable in config.yaml (default 8:30 AM CST). Setup script auto-generates plist, copies to ~/Library/LaunchAgents/, loads it. Catch up on missed runs (wake behavior).

### Claude's Discretion
- HTML card styling details (shadows, borders, padding, fonts)
- Email subject line emoji and format
- Log message format and severity levels
- Exact launchd plist configuration keys
- Error email HTML template

### Deferred Ideas (OUT OF SCOPE)
None -- discussion stayed within phase scope
</user_constraints>

## Standard Stack

### Core (Python standard library -- no new dependencies)
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `smtplib` | stdlib | SMTP email sending | Built-in, no dependencies, works with Gmail App Passwords |
| `email.mime` | stdlib | MIME message construction | Already used in current `mailer.py` |
| `logging` | stdlib | Structured logging | Built-in, configurable, industry standard |
| `logging.handlers.TimedRotatingFileHandler` | stdlib | Daily log rotation | Built-in, supports midnight rotation with backupCount |
| `ssl` | stdlib | TLS for SMTP connection | Built-in, used with `smtplib.SMTP_SSL` |
| `plistlib` | stdlib | Generate launchd plist XML | Built-in, proper plist serialization |
| `subprocess` | stdlib | Load/unload launchd jobs | Built-in, for `launchctl` commands |

### Already in Project
| Library | Purpose | Still Needed? |
|---------|---------|---------------|
| `requests` | Gmail API HTTP calls in `send_brief()` | NO -- replaced by smtplib |
| `drive_fetcher._load_google_tokens` | OAuth token loading for Gmail API | NO -- not needed for SMTP |

### No New Dependencies
Everything is in Python's standard library. `requirements.txt` needs no changes for this phase.

## Architecture Patterns

### Current State (what exists)
```
mailer.py
├── format_brief_html()    # KEEP -- mature HTML template, Material Design cards
├── _parse_brief_sections() # KEEP -- parses Claude output into sections
├── _card(), _zone_gauge()  # KEEP -- HTML helper functions
├── send_brief()            # REPLACE -- currently uses Gmail REST API + OAuth
└── _md_to_html()           # KEEP -- markdown to email-safe HTML
```

### Target State (what to build)
```
mailer.py
├── format_brief_html()     # UNCHANGED
├── send_brief_smtp()       # NEW -- SMTP with App Password
├── send_error_alert()      # NEW -- error notification email
├── _get_smtp_connection()  # NEW -- reusable SMTP connection helper
└── [all existing helpers]  # UNCHANGED

main.py
├── setup_logging()         # NEW -- configure rotating file + console handlers
├── main()                  # MODIFIED -- wrap in try/except, enhanced --dry-run
└── _run_pipeline()         # NEW -- extracted pipeline logic with step logging

setup_launchd.py            # NEW -- generates and installs launchd plist

config.py
├── SMTP_PORT               # NEW -- 465 (default)
├── GMAIL_APP_PASSWORD      # NEW -- from .env
├── SEND_TIME               # NEW -- from config.yaml (default "08:30")
└── LOG_RETENTION_DAYS      # NEW -- from config.yaml (default 30)
```

### Pattern 1: SMTP with Gmail App Password
**What:** Use `smtplib.SMTP_SSL` on port 465 with a Gmail App Password (16-character code generated from Google Account security settings).
**When to use:** All email sending (briefs and error alerts).
**Confidence:** HIGH (verified via Google's official SMTP documentation and multiple sources)

```python
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

def send_email_smtp(subject: str, html_body: str, plain_text: str, to: str) -> bool:
    """Send email via Gmail SMTP with App Password."""
    msg = MIMEMultipart("alternative")
    msg["To"] = to
    msg["From"] = to  # sending to self
    msg["Subject"] = subject
    msg.attach(MIMEText(plain_text, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    context = ssl.create_default_context()
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context) as server:
            server.login(to, app_password)
            server.sendmail(to, to, msg.as_string())
        return True
    except smtplib.SMTPException as e:
        logging.error(f"SMTP send failed: {e}")
        return False
```

**Why port 465 over 587:** Port 465 (SMTP_SSL) establishes TLS from the start. Port 587 requires a STARTTLS upgrade step. Both work with Gmail, but 465 is simpler (one fewer step, no timing window before encryption).

### Pattern 2: Structured Pipeline Logging
**What:** Python `logging` module with `TimedRotatingFileHandler` rotating at midnight, keeping 30 backups.
**When to use:** All pipeline operations.

```python
import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

def setup_logging(log_dir: str = "logs") -> logging.Logger:
    """Configure rotating daily log files with console output."""
    log_path = Path(log_dir)
    log_path.mkdir(exist_ok=True)

    logger = logging.getLogger("fitness_brief")
    logger.setLevel(logging.DEBUG)

    # Daily rotating file handler -- keeps 30 days
    file_handler = TimedRotatingFileHandler(
        filename=log_path / "pipeline.log",
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))

    # Console handler -- INFO and above
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%H:%M:%S",
    ))

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger
```

**Rotation naming:** `TimedRotatingFileHandler` creates files like `pipeline.log.2026-03-07`, `pipeline.log.2026-03-06`, etc. The current file is always `pipeline.log`. After 30 days, oldest files are auto-deleted.

### Pattern 3: Pipeline Step Timing
**What:** Context manager or decorator that logs step name, duration, and success/failure.
**When to use:** Each pipeline step (fetch biometrics, fetch Withings, sync workouts, call Claude, send email).

```python
import time
from contextlib import contextmanager

@contextmanager
def log_step(logger: logging.Logger, step_name: str):
    """Log a pipeline step with timing."""
    logger.info(f"[START] {step_name}")
    start = time.monotonic()
    try:
        yield
        elapsed = time.monotonic() - start
        logger.info(f"[  OK ] {step_name} ({elapsed:.1f}s)")
    except Exception as e:
        elapsed = time.monotonic() - start
        logger.error(f"[FAIL ] {step_name} ({elapsed:.1f}s): {e}")
        raise
```

### Pattern 4: Error Alert Email
**What:** Lightweight error email with traceback sent via the same SMTP connection.
**When to use:** When any pipeline step throws an unhandled exception.

```python
import traceback

def send_error_alert(error: Exception, step: str, to: str) -> bool:
    """Send pipeline crash notification email."""
    tb = traceback.format_exception(type(error), error, error.__traceback__)
    tb_text = "".join(tb)

    subject = "Pipeline Error - Fitness Morning Brief"
    html = f"""<html><body style="font-family:monospace;padding:20px;">
    <h2 style="color:#ea4335;">Pipeline Failed</h2>
    <p><strong>Step:</strong> {step}</p>
    <p><strong>Error:</strong> {type(error).__name__}: {error}</p>
    <p><strong>Time:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
    <h3>Traceback</h3>
    <pre style="background:#f5f5f5;padding:16px;overflow-x:auto;">{tb_text}</pre>
    </body></html>"""

    return send_email_smtp(subject, html, tb_text, to)
```

### Pattern 5: launchd Plist Generation
**What:** Python script that generates a `.plist` file, copies to `~/Library/LaunchAgents/`, and loads it with `launchctl`.
**Confidence:** HIGH (verified with official Apple launchd.plist(5) man page)

Key launchd behaviors:
- **StartCalendarInterval** with Hour/Minute fires daily at that time
- **If Mac is asleep** during scheduled time, job runs on wake (coalesced -- only runs once even if multiple intervals were missed)
- **RunAtLoad** -- should be `false` to avoid running on every login
- **WorkingDirectory** -- set to project directory so relative paths work
- **StandardOutPath / StandardErrorPath** -- capture output for debugging

```python
import plistlib
from pathlib import Path

def generate_plist(python_path: str, script_path: str, hour: int, minute: int) -> dict:
    """Generate launchd plist configuration."""
    return {
        "Label": "com.fitness-brief.pipeline",
        "ProgramArguments": [python_path, script_path, "--brief", "--email"],
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "WorkingDirectory": str(Path(script_path).parent),
        "StandardOutPath": str(Path(script_path).parent / "logs" / "launchd-stdout.log"),
        "StandardErrorPath": str(Path(script_path).parent / "logs" / "launchd-stderr.log"),
        "EnvironmentVariables": {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
        },
        "RunAtLoad": False,
    }
```

### Anti-Patterns to Avoid
- **Using Gmail API for sending:** Adds OAuth token management complexity. SMTP + App Password is simpler and never expires (locked decision).
- **Using `RotatingFileHandler` (size-based):** For a once-daily pipeline, time-based rotation (`TimedRotatingFileHandler`) makes more sense. Each day gets its own file.
- **Using cron on macOS:** launchd is macOS-native and handles sleep/wake correctly. Cron does not run missed jobs on wake (locked decision).
- **Sending error alerts with a different method than briefs:** Same SMTP connection for both keeps the system simple (locked decision).
- **`RunAtLoad: true` in launchd:** Causes the job to fire every time the plist is loaded (e.g., login, `launchctl load`), which is surprising behavior.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Log rotation | Custom file rotation logic | `TimedRotatingFileHandler(backupCount=30)` | Handles naming, deletion, thread safety |
| Plist XML generation | String concatenation of XML | `plistlib.dump()` | Proper escaping, type handling |
| SMTP TLS | Manual socket + TLS setup | `smtplib.SMTP_SSL` context manager | Handles connection lifecycle |
| Email MIME encoding | Raw string email construction | `email.mime.multipart` / `email.mime.text` | Already used in current code |

## Common Pitfalls

### Pitfall 1: Gmail App Password vs Regular Password
**What goes wrong:** Using your Gmail account password instead of a generated App Password.
**Why it happens:** Google disabled "less secure apps" access. Regular passwords are rejected.
**How to avoid:** User must enable 2FA on their Google account, then generate an App Password at myaccount.google.com/apppasswords. The App Password is a 16-character code (no spaces needed in code).
**Warning signs:** `smtplib.SMTPAuthenticationError` with message about "less secure apps."

### Pitfall 2: Gmail Clipping HTML Emails
**What goes wrong:** Gmail clips emails over ~102KB of raw HTML, showing "Message clipped" link.
**Why it happens:** The existing `mailer.py` template with zone gauges, sparklines, and multiple cards could approach this limit if Claude's response is verbose.
**How to avoid:** Keep HTML under 80KB. The current template is well under this (typically 15-25KB). Monitor in logs.
**Warning signs:** Email shows "[Message clipped]" at bottom.

### Pitfall 3: TimedRotatingFileHandler and Log Directory
**What goes wrong:** Handler fails silently if `logs/` directory doesn't exist.
**Why it happens:** `TimedRotatingFileHandler` doesn't auto-create parent directories.
**How to avoid:** Call `Path("logs").mkdir(exist_ok=True)` before configuring the handler.

### Pitfall 4: launchd PATH Environment
**What goes wrong:** Python script fails when run via launchd because PATH doesn't include the Python virtual environment or pip packages.
**Why it happens:** launchd jobs run with a minimal environment, not the user's shell profile.
**How to avoid:** Use the absolute path to the Python interpreter in `ProgramArguments`. The setup script should auto-detect the correct Python path (e.g., from `sys.executable`).
**Warning signs:** `ModuleNotFoundError` in launchd stderr log.

### Pitfall 5: SMTP Connection Timeout
**What goes wrong:** Pipeline hangs on SMTP connection if network is down.
**Why it happens:** Default `smtplib` timeout is None (wait forever).
**How to avoid:** Pass `timeout=30` to `SMTP_SSL()`. If timeout occurs, fall back to saving brief to file.

### Pitfall 6: Dry-Run Still Importing Config and Requiring Credentials
**What goes wrong:** `--dry-run` fails because it tries to load `.env` credentials that don't exist.
**Why it happens:** Current `main.py` imports config at the top of `main()`.
**How to avoid:** The current `--dry-run` already works with config loaded. The enhanced dry-run should work the same way -- it just skips the email send step and writes HTML to a file instead.

### Pitfall 7: launchd Plist Already Loaded
**What goes wrong:** Running setup script twice causes "service already loaded" error.
**Why it happens:** `launchctl load` fails if the service is already loaded.
**How to avoid:** Setup script should `launchctl unload` first (ignoring errors), then `launchctl load`. Or use `launchctl bootout`/`bootstrap` (newer API).

## Code Examples

### Complete SMTP Send Function (replacing current Gmail API approach)
```python
# Source: Python docs (smtplib), Gmail SMTP settings
import smtplib
import ssl
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

logger = logging.getLogger("fitness_brief")

def send_brief_smtp(
    subject: str,
    html_body: str,
    plain_text: str,
    to: str,
    app_password: str,
    dry_run: bool = False,
) -> bool:
    """Send email via Gmail SMTP with App Password.

    Returns True on success, False on failure.
    """
    msg = MIMEMultipart("alternative")
    msg["To"] = to
    msg["From"] = to
    msg["Subject"] = subject
    msg.attach(MIMEText(plain_text, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    if dry_run:
        logger.info(f"[DRY RUN] Would send to {to}: {subject}")
        return True

    context = ssl.create_default_context()
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context, timeout=30) as server:
            server.login(to, app_password)
            server.sendmail(to, to, msg.as_string())
        logger.info(f"Email sent to {to}")
        return True
    except smtplib.SMTPAuthenticationError:
        logger.error("SMTP auth failed -- check Gmail App Password in .env")
        return False
    except smtplib.SMTPException as e:
        logger.error(f"SMTP error: {e}")
        return False
    except OSError as e:
        logger.error(f"Network error sending email: {e}")
        return False
```

### Dry-Run with HTML File Save
```python
from pathlib import Path
from datetime import datetime

def handle_dry_run(html_body: str, plain_text: str, subject: str) -> None:
    """Print plain text summary and save HTML for browser preview."""
    print(f"\n{'='*60}")
    print(f"SUBJECT: {subject}")
    print(f"{'='*60}")
    print(plain_text)
    print(f"{'='*60}\n")

    # Save HTML for browser preview
    filename = f"dry_run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
    output_path = Path(filename)
    output_path.write_text(html_body, encoding="utf-8")
    print(f"HTML preview saved to: {output_path.absolute()}")
    print(f"Open in browser: file://{output_path.absolute()}")
```

### Fallback: Save Brief to File When SMTP Fails
```python
def save_brief_fallback(brief_text: str, html_body: str) -> str:
    """Save brief to local file when email send fails. Returns file path."""
    fallback_dir = Path("logs") / "unsent_briefs"
    fallback_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    txt_path = fallback_dir / f"brief_{timestamp}.txt"
    html_path = fallback_dir / f"brief_{timestamp}.html"

    txt_path.write_text(brief_text, encoding="utf-8")
    html_path.write_text(html_body, encoding="utf-8")

    logger.warning(f"Brief saved to fallback: {txt_path}")
    return str(txt_path)
```

### launchd Setup Script
```python
#!/usr/bin/env python3
"""Generate and install launchd plist for daily pipeline execution."""
import plistlib
import subprocess
import sys
from pathlib import Path

PLIST_LABEL = "com.fitness-brief.pipeline"

def setup_launchd(hour: int = 14, minute: int = 30):
    """Generate plist and install to ~/Library/LaunchAgents/.

    Default time: 14:30 UTC = 8:30 AM CST.
    """
    project_dir = Path(__file__).parent.resolve()
    python_path = sys.executable
    main_script = str(project_dir / "main.py")
    logs_dir = project_dir / "logs"
    logs_dir.mkdir(exist_ok=True)

    plist = {
        "Label": PLIST_LABEL,
        "ProgramArguments": [python_path, main_script, "--brief", "--email"],
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "WorkingDirectory": str(project_dir),
        "StandardOutPath": str(logs_dir / "launchd-stdout.log"),
        "StandardErrorPath": str(logs_dir / "launchd-stderr.log"),
        "RunAtLoad": False,
    }

    plist_path = Path.home() / "Library" / "LaunchAgents" / f"{PLIST_LABEL}.plist"

    # Unload existing (ignore errors if not loaded)
    subprocess.run(
        ["launchctl", "unload", str(plist_path)],
        capture_output=True,
    )

    # Write plist
    with open(plist_path, "wb") as f:
        plistlib.dump(plist, f)

    # Load
    result = subprocess.run(
        ["launchctl", "load", str(plist_path)],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        print(f"Installed and loaded: {plist_path}")
    else:
        print(f"Failed to load: {result.stderr}")

    # Verify
    result = subprocess.run(
        ["launchctl", "list", PLIST_LABEL],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        print(f"Service active: {PLIST_LABEL}")
```

## State of the Art

| Old Approach (current code) | New Approach (this phase) | Impact |
|---------------------------|--------------------------|--------|
| Gmail REST API + OAuth tokens | SMTP + Gmail App Password | No token expiry, no `requests` dependency for sending |
| `print()` statements | `logging` with `TimedRotatingFileHandler` | Persistent logs, daily rotation, 30-day retention |
| `--dry-run` prints config only | `--dry-run` prints brief + saves HTML file | Full preview before going live |
| No error handling for pipeline crashes | try/except with error alert email | Never silently fail |
| No scheduling | launchd plist with setup script | Automated daily execution, wake-on-miss |

## Config Changes Needed

### .env additions
```
# Gmail SMTP (App Password -- generate at myaccount.google.com/apppasswords)
GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
```

### config.yaml additions
```yaml
# Email delivery
email:
  send_time: "08:30"      # Local time (CST) -- converted to UTC for launchd
  timezone: "US/Central"   # For UTC conversion in setup script

# Logging
logging:
  retention_days: 30
  log_dir: "logs"
```

## Open Questions

1. **App Password in .env:** The current `.env.example` has `EMAIL_ADDRESS` but no `GMAIL_APP_PASSWORD`. Need to add it. Should be documented in setup guide.
   - Recommendation: Add `GMAIL_APP_PASSWORD=` to `.env.example` with comment explaining how to generate it.

2. **Remove Gmail API send code?** Current `send_brief()` uses Gmail REST API. Should it be removed entirely or kept as fallback?
   - Recommendation: Replace entirely. Having two send methods creates confusion. The SMTP method is the locked decision.

3. **Remove `requests` dependency from mailer.py?** Currently imported for Gmail API calls.
   - Recommendation: Yes, remove from `mailer.py`. It's still used by other modules (`data_fetchers.py`).

## Sources

### Primary (HIGH confidence)
- Python stdlib docs: `smtplib`, `logging.handlers`, `plistlib` -- standard library, well-documented
- [Google SMTP Settings](https://developers.google.com/workspace/gmail/imap/imap-smtp) -- official SMTP host/port
- [Apple launchd.plist(5) man page](https://keith.github.io/xcode-man-pages/launchd.plist.5.html) -- official plist key documentation
- [Gmail CSS Support](https://developers.google.com/workspace/gmail/design/css) -- official CSS rendering rules

### Secondary (MEDIUM confidence)
- [Real Python: Sending Emails](https://realpython.com/python-send-email/) -- verified SMTP patterns
- [Mailtrap: Python Gmail Tutorial](https://mailtrap.io/blog/python-send-email-gmail/) -- App Password flow
- [launchd.info Tutorial](https://www.launchd.info/) -- community launchd reference
- [Gmail HTML Email Limitations](https://www.emailonacid.com/blog/article/email-development/12-things-you-must-know-when-developing-for-gmail-and-gmail-mobile-apps-2/) -- 102KB clipping limit

### Tertiary (LOW confidence)
- None -- all findings verified with primary or secondary sources

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- all Python stdlib, well-documented, widely used
- Architecture: HIGH -- straightforward replacement of Gmail API with SMTP, existing HTML template unchanged
- Pitfalls: HIGH -- common issues well-documented across multiple sources
- launchd config: HIGH -- verified with official Apple man page

**Research date:** 2026-03-08
**Valid until:** 2026-04-08 (stable domain, unlikely to change)
