# Phase 16: Conversational Email Replies - Research

**Researched:** 2026-03-17
**Domain:** IMAP polling, email reply parsing, Claude-based intent classification, loop prevention
**Confidence:** HIGH

## Summary

Phase 16 adds a reply watcher that detects user replies to the morning brief email, classifies intent (resend, keyword shortcut, or free-text adjustment), and sends an adjusted brief. The entire feature uses Python standard library modules (`imaplib`, `email`) with zero new pip dependencies. The same Gmail App Password already configured for SMTP sending works for IMAP reading.

The critical engineering challenge is infinite loop prevention -- sender and recipient are the same Gmail address, so the system will see its own outgoing adjusted briefs as new messages. This must be solved with Message-ID tracking, sent-message filtering, and a hard daily cap before any other reply logic is built.

The implementation creates one new module (`reply_watcher.py`), one new SQLite table (`brief_messages`), and modifies `mailer.py` (add Message-ID header), `workout_store.py` (add table/methods), and `main.py` (store Message-ID after send). A second launchd plist runs the watcher every 10 minutes from 10 AM to 1 PM CST.

**Primary recommendation:** Build loop prevention and Message-ID tracking first, then IMAP polling, then intent classification, then Claude adjustment -- in that strict order. Never skip validation on adjusted briefs.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**Reply Interpretation:**
- All four adjustment types supported: time constraints, exercise swaps, intensity changes, and general coaching questions
- Quick keyword commands beyond "resend": add shortcuts like "rest day", "deload", "skip" for common overrides -- everything else goes through Claude interpretation
- Claude receives the original brief text as context when interpreting replies, so it understands references like "swap the first exercise" or "why that weight?"
- Sick/vacation modes supported: replies like "I'm sick" or "on vacation until Friday" trigger multi-day adjusted briefs
- Vacation mode: briefs still sent daily with bodyweight-only, sub-30-min workouts suitable for hotel rooms (no equipment needed)
- Sick mode: rest/recovery-focused briefs
- Multi-day modes persist until user replies "back" (early exit) or auto-expire after the stated end date
- If no end date given, Claude should ask when they'll be back (or default to a reasonable max)

**Adjusted Brief Delivery:**
- Adjusted briefs contain only the changed sections, not a full regenerated brief
- Distinct subject line with prefix (e.g., "Adjusted: Your Morning Training Brief")
- Include a brief note explaining what was changed and why
- "Resend" triggers a full fresh data pull (new API calls for biometrics, etc.) -- useful when user logs food after original brief
- Adjusted briefs sent as new standalone emails, not threaded replies

**Error & Edge Cases:**
- Nonsensical/ambiguous replies: send a short clarification email -- one attempt, then give up
- Multiple replies before processing: process all sequentially, each producing its own adjusted brief
- Daily cap: 1-2 adjusted briefs per day to control API costs
- Late replies (outside polling window): ignored -- next morning's regular brief handles everything fresh

**Polling & Timing:**
- 10-minute polling intervals
- Polling window: 10 AM - 1 PM CST (configurable via config.yaml: reply_window_start, reply_window_end)
- No acknowledgment email -- user waits for the adjusted brief directly
- Minimal logging: only log errors and processed replies, not every poll check
- Reply watcher runs as separate launchd job

### Claude's Discretion
- For general coaching questions: Claude decides whether to send a conversational answer, an answer + full brief, or just the relevant sections
- Reasonable default max duration for multi-day modes when no end date is given

### Deferred Ideas (OUT OF SCOPE)
None -- discussion stayed within phase scope
</user_constraints>

## Standard Stack

### Core (all stdlib -- zero new dependencies)

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `imaplib` | stdlib | Read Gmail inbox via IMAP | Zero deps, reuses existing App Password |
| `email` | stdlib | Parse MIME messages, extract headers | Standard library, handles multipart |
| `email.utils.make_msgid()` | stdlib | Generate RFC 2822 Message-IDs | Correct format, includes domain |
| `sqlite3` | stdlib | Store Message-IDs, brief text, mode state | Already used by workout_store.py |
| `subprocess` | stdlib | Run full pipeline for "resend" | Cleanest isolation for re-run |
| `plistlib` | stdlib | Generate launchd plist | Already used by setup_launchd.py |
| `anthropic` | existing | Claude API for intent interpretation | Already installed |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| `imaplib` (stdlib) | `imap_tools` (pip) | Nicer API but adds a dependency for 15 lines of code |
| Manual quote stripping | `email_reply_parser` (pip) | Library handles edge cases but adds dependency; regex is sufficient for single-user Gmail |
| Gmail REST API | `google-api-python-client` | Already have the lib, but requires OAuth scope expansion; IMAP + App Password is simpler |

**Installation:** No new packages needed. All stdlib.

## Architecture Patterns

### New Module: `reply_watcher.py`

```
reply_watcher.py
    |
    +-- main()                          # Entry point (called by launchd)
    |     +-- check time window         # Exit immediately if outside 10 AM - 1 PM
    |     +-- acquire lock file         # Prevent race with morning pipeline
    |
    +-- connect_imap()                  # imaplib.IMAP4_SSL("imap.gmail.com")
    +-- find_replies(message_ids)       # IMAP HEADER search for In-Reply-To
    +-- extract_reply_text(msg)         # Strip quoted text, signatures
    +-- classify_intent(text)           # Keyword match first, then Claude
    |     +-- "resend" -> handle_resend()
    |     +-- "rest day"/"deload"/"skip" -> handle_keyword_override()
    |     +-- "I'm sick"/"vacation" -> handle_mode_change()
    |     +-- "back"/"I'm back" -> handle_mode_exit()
    |     +-- free text -> handle_adjustment()
    |     +-- ambiguous -> handle_clarification()
    |
    +-- handle_resend()                 # subprocess: python main.py --brief --email
    +-- handle_adjustment(brief, text)  # Claude API -> adjusted brief -> send
    +-- handle_mode_change(text)        # Parse duration, store in SQLite, send confirmation
    +-- send_adjusted_brief()           # Format + send via mailer.py
```

### Modified Files

| File | Change | Type |
|------|--------|------|
| `mailer.py` | Add Message-ID header to outgoing emails; return Message-ID string | MODIFY |
| `workout_store.py` | Add `brief_messages` table + `user_modes` table; add store/query methods | MODIFY |
| `main.py` | After send_brief_smtp(), store Message-ID + brief text in SQLite | MODIFY |
| `config.py` | Add reply_window_start, reply_window_end from config.yaml | MODIFY |
| `config.example.yaml` | Add reply section with window config | MODIFY |
| `setup_launchd.py` | Add install/uninstall for reply watcher plist | MODIFY |
| `reply_watcher.py` | New module: entire reply detection + processing pipeline | NEW |

### New SQLite Tables

```sql
-- Track outgoing brief Message-IDs for reply threading
CREATE TABLE IF NOT EXISTS brief_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,               -- YYYY-MM-DD
    message_id TEXT NOT NULL UNIQUE,  -- RFC 2822 Message-ID
    sent_at TEXT NOT NULL,            -- ISO timestamp
    brief_text TEXT,                  -- Original brief plain text (for Claude context)
    brief_type TEXT DEFAULT 'morning' -- 'morning', 'adjusted', 'clarification'
);

-- Track multi-day modes (sick, vacation)
CREATE TABLE IF NOT EXISTS user_modes (
    id INTEGER PRIMARY KEY CHECK (id = 1),  -- Singleton row
    mode TEXT,                -- NULL, 'sick', 'vacation'
    started_at TEXT,          -- ISO date
    expires_at TEXT,          -- ISO date (auto-expire)
    updated_at TEXT NOT NULL
);

-- Track daily adjustment count (for cap enforcement)
CREATE TABLE IF NOT EXISTS reply_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,            -- YYYY-MM-DD
    reply_message_id TEXT,         -- Message-ID of the user's reply
    intent TEXT NOT NULL,          -- 'resend', 'adjustment', 'mode_change', 'clarification'
    processed_at TEXT NOT NULL     -- ISO timestamp
);
```

### IMAP Search Pattern

The correct IMAP search to find replies to a specific Message-ID:

```python
import imaplib
import email

def find_replies(imap_conn, sent_message_ids: list[str]) -> list[email.message.Message]:
    """Find replies to any of the given Message-IDs via In-Reply-To header."""
    replies = []
    for msg_id in sent_message_ids:
        # RFC 3501 Section 6.4.4: HEADER search
        # Searches for messages whose In-Reply-To header contains the Message-ID
        status, data = imap_conn.search(
            None,
            f'(HEADER In-Reply-To "{msg_id}")'
        )
        if status == "OK" and data[0]:
            for num in data[0].split():
                _, msg_data = imap_conn.fetch(num, "(RFC822)")
                msg = email.message_from_bytes(msg_data[0][1])
                replies.append(msg)
    return replies
```

**Important:** Gmail IMAP supports the HEADER search criterion per RFC 3501. This is the correct, standard way to find replies -- not subject line matching.

### Reply Text Extraction (No External Library)

```python
import re

def extract_reply_text(msg: email.message.Message) -> str:
    """Extract just the user's reply, stripping quoted text and signatures."""
    # Get plain text body
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                body = part.get_payload(decode=True).decode("utf-8", errors="replace")
                break
    else:
        body = msg.get_payload(decode=True).decode("utf-8", errors="replace")

    # Strip Gmail's quoted text marker: "On Mon, Mar 17, 2026 at 10:00 AM ... wrote:"
    # This appears before the quoted original message
    body = re.split(r'\nOn .+wrote:\s*\n', body)[0]

    # Strip lines starting with ">" (standard quote markers)
    lines = [l for l in body.split('\n') if not l.startswith('>')]

    # Strip common email signatures
    cleaned = '\n'.join(lines)
    cleaned = re.split(r'\n--\s*\n', cleaned)[0]  # "-- \n" signature delimiter

    return cleaned.strip()
```

### Intent Classification (Keyword-First, Claude-Second)

```python
RESEND_KEYWORDS = {"resend", "re-send", "new brief", "refresh"}
REST_KEYWORDS = {"rest day", "rest", "take a rest"}
DELOAD_KEYWORDS = {"deload", "de-load", "light day", "easy day"}
SKIP_KEYWORDS = {"skip", "skip today", "no workout"}
SICK_KEYWORDS = {"sick", "i'm sick", "im sick", "not feeling well", "ill"}
VACATION_PATTERNS = [r"vacation", r"on vacation", r"traveling", r"travel"]
BACK_KEYWORDS = {"back", "i'm back", "im back", "back to normal"}

def classify_intent(text: str) -> str:
    """Classify reply intent. Keyword match first, Claude second."""
    normalized = text.lower().strip()

    # Exact/near-exact keyword matches (fast, no API cost)
    if normalized in RESEND_KEYWORDS or normalized.rstrip("!. ") in RESEND_KEYWORDS:
        return "resend"
    if normalized in REST_KEYWORDS or normalized.rstrip("!. ") in REST_KEYWORDS:
        return "rest_override"
    if normalized in DELOAD_KEYWORDS or normalized.rstrip("!. ") in DELOAD_KEYWORDS:
        return "deload_override"
    if normalized in SKIP_KEYWORDS or normalized.rstrip("!. ") in SKIP_KEYWORDS:
        return "skip_override"
    if normalized in BACK_KEYWORDS or normalized.rstrip("!. ") in BACK_KEYWORDS:
        return "mode_exit"
    for kw in SICK_KEYWORDS:
        if kw in normalized:
            return "sick_mode"
    for pattern in VACATION_PATTERNS:
        if re.search(pattern, normalized):
            return "vacation_mode"

    # Short non-commands: likely not actionable
    if len(normalized.split()) < 3 and not any(c in normalized for c in "?"):
        return "ambiguous"

    # Everything else: free-text adjustment (requires Claude)
    return "adjustment"
```

### Loop Prevention Architecture (CRITICAL)

Three-layer defense:

1. **Message-ID tracking:** Every outgoing email gets a unique Message-ID stored in `brief_messages`. The watcher checks each incoming message's Message-ID against this table -- if it matches, it was sent by the system, skip it.

2. **Sent-message filtering:** When searching IMAP, only look for messages whose `In-Reply-To` matches a system-sent Message-ID. This inherently excludes system-sent messages (which have no `In-Reply-To` pointing to themselves).

3. **Daily cap:** Count entries in `reply_log` for today. If >= 2 (configurable), stop processing replies entirely.

```python
def is_system_sent(msg_id: str, store: WorkoutStore) -> bool:
    """Check if a message was sent by our system."""
    return store.is_system_message_id(msg_id)

def daily_cap_reached(store: WorkoutStore, date_str: str, cap: int = 2) -> bool:
    """Check if daily adjustment cap has been reached."""
    count = store.get_reply_count_for_date(date_str)
    return count >= cap
```

### Adjusted Brief Prompt Structure

For free-text adjustments, Claude receives the original brief as context:

```python
ADJUSTMENT_SYSTEM_PROMPT = """\
You are a personal strength coach assistant. The user received a morning training
brief and has replied with a modification request.

Your job:
1. Understand what the user wants changed
2. Generate ONLY the changed sections (not the full brief)
3. Include a one-line explanation of what you changed and why
4. Use the same formatting (## headers, markdown) as the original brief
5. ONLY reference exercises from the original brief or the user's config --
   do NOT suggest new exercises unless the user explicitly asks for a swap

If the user asks a general coaching question, answer it directly in 2-3 sentences.
Do NOT regenerate the entire brief for a question.
"""

ADJUSTMENT_USER_TEMPLATE = """\
Here is the morning brief sent earlier today:
---
{original_brief_text}
---

The user replied with:
---
{reply_text}
---

Generate the adjusted sections only.
"""
```

### Multi-Day Mode Persistence

Sick and vacation modes persist in SQLite and affect the morning pipeline:

```python
# In main.py, at pipeline start, check for active mode
def get_active_mode(store: WorkoutStore) -> dict | None:
    """Check if a multi-day mode (sick, vacation) is active."""
    mode = store.get_user_mode()
    if mode is None or mode["mode"] is None:
        return None
    # Check expiry
    if mode["expires_at"] and date.today().isoformat() > mode["expires_at"]:
        store.clear_user_mode()
        return None
    return mode
```

When sick or vacation mode is active, the morning pipeline modifies its system prompt:
- **Sick mode:** System prompt adds "The user is currently sick. Recommend rest, hydration, sleep, and gentle mobility only. No strength training."
- **Vacation mode:** System prompt adds "The user is traveling with no gym access. Recommend bodyweight-only workouts under 30 minutes, suitable for a hotel room."

### launchd Plist for Reply Watcher

```xml
<!-- com.fitness-brief.reply-watcher.plist -->
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.fitness-brief.reply-watcher</string>
    <key>ProgramArguments</key>
    <array>
        <string>/path/to/python3</string>
        <string>/path/to/reply_watcher.py</string>
    </array>
    <key>StartInterval</key>
    <integer>600</integer>
    <key>WorkingDirectory</key>
    <string>/path/to/project</string>
    <key>StandardOutPath</key>
    <string>/path/to/logs/reply-watcher-stdout.log</string>
    <key>StandardErrorPath</key>
    <string>/path/to/logs/reply-watcher-stderr.log</string>
    <key>RunAtLoad</key>
    <false/>
</dict>
</plist>
```

The watcher itself enforces the time window -- launchd fires every 10 minutes but the script exits immediately if outside 10 AM - 1 PM CST. This is simpler and more reliable than trying to use launchd's `StartCalendarInterval` for a range.

### Anti-Patterns to Avoid

- **Bolting reply handling onto main.py:** Reply watcher MUST be a separate script with its own entry point. Do not add a `--watch` flag to main.py.
- **Long-running daemon:** Do not use a while loop with sleep. Use launchd polling -- each invocation checks, processes, exits.
- **Skipping validation on adjusted briefs:** Adjusted briefs from Claude MUST pass through exercise validation. Do not create a shortcut path.
- **Processing all INBOX messages:** Only search for replies to known system Message-IDs. Never scan the entire inbox.
- **Label-based filtering in IMAP:** Gmail IMAP labels require the X-GM-LABELS extension. Use `In-Reply-To` header search instead -- it is standard IMAP and more reliable.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Message-ID generation | Custom format string | `email.utils.make_msgid(domain="fitness-brief")` | RFC 2822 compliant format |
| MIME message parsing | Manual string splitting | `email.message_from_bytes()` + `.walk()` | Handles multipart, encodings, edge cases |
| Time window checking | Manual UTC offset math | `datetime.now(ZoneInfo("US/Central"))` | Handles DST transitions correctly |
| Launchd plist generation | XML string templates | `plistlib.dump()` (already used in setup_launchd.py) | Type-safe, handles escaping |
| Lock file | Manual open/write/delete | `fcntl.flock()` or simple file existence check | OS-level atomicity |

## Common Pitfalls

### Pitfall 1: Infinite Email Reply Loop (CRITICAL)
**What goes wrong:** System sends adjusted brief. Watcher sees it as a new message. System generates another brief. Loop.
**Why it happens:** Sender and recipient are the same Gmail address.
**How to avoid:** Three-layer defense: (1) Message-ID tracking in SQLite -- never process a message whose ID is in the sent table, (2) Only process messages with In-Reply-To matching a system Message-ID, (3) Hard daily cap of 2 adjustments.
**Warning signs:** Multiple briefs arriving within seconds; Claude API costs spiking.

### Pitfall 2: Race Condition with Morning Pipeline
**What goes wrong:** Reply watcher and morning pipeline run simultaneously, both hitting SQLite and Claude API.
**How to avoid:** Lock file at `/tmp/fitness_brief.lock`. Both processes check before starting. Reply watcher also skips processing during a blackout window around the morning brief time (9:55 AM - 10:15 AM CST).
**Warning signs:** SQLite "database is locked" errors; user receives two emails within minutes.

### Pitfall 3: Quoted Text Poisoning
**What goes wrong:** Gmail includes the entire original brief in the reply as quoted text. The watcher feeds all of it to Claude, which treats it as new instructions, causing hallucination or confusion.
**How to avoid:** Strip quoted text before processing. Remove everything after "On ... wrote:" pattern. Remove lines starting with ">". Only feed the user's actual new text to Claude.
**Warning signs:** Claude response references content from the original brief as if it were user instructions.

### Pitfall 4: Hallucinated Exercises in Adjusted Briefs
**What goes wrong:** User asks to "swap squats for something else." Claude suggests exercises not in the user's program.
**How to avoid:** Include the valid exercise list in the adjustment prompt. Route adjusted brief text through existing `validate_brief()` logic. Include swap candidates from config.yaml.
**Warning signs:** Exercises appear that aren't in any session in config.yaml.

### Pitfall 5: IMAP Connection Failures
**What goes wrong:** Gmail IMAP occasionally returns errors, timeouts, or connection resets, especially with App Password auth.
**How to avoid:** Wrap IMAP operations in try/except with single retry. Use connection timeout (30s). Always call `imap.logout()` in a finally block. Log errors but don't crash -- the next 10-minute poll will retry.
**Warning signs:** Persistent "connection reset" or "authentication failed" in logs.

### Pitfall 6: Multi-Day Mode Not Clearing
**What goes wrong:** User enters vacation mode, comes back, but forgets to say "back." Briefs keep being vacation-mode forever.
**How to avoid:** Enforce expiry dates. If no end date given, default to 7 days max. Include "Reply BACK when you're back" in every mode-affected brief. Log mode status in each morning brief.
**Warning signs:** User receives bodyweight-only briefs weeks after vacation.

## Code Examples

### Adding Message-ID to Outgoing Emails (mailer.py modification)

```python
from email.utils import make_msgid

def send_brief_smtp(subject, html_body, plain_text, to, dry_run=False) -> tuple[bool, str]:
    """Send email and return (success, message_id)."""
    msg = MIMEMultipart("alternative")
    message_id = make_msgid(domain="fitness-brief.local")
    msg["Message-ID"] = message_id
    msg["To"] = to
    msg["From"] = config.SENDER_EMAIL
    msg["Subject"] = subject
    msg.attach(MIMEText(plain_text, "plain"))
    msg.attach(MIMEText(html_body, "html"))
    # ... existing SMTP send logic ...
    return True, message_id  # Return the Message-ID for storage
```

**Note:** The return signature changes from `bool` to `tuple[bool, str]`. All callers must be updated.

### Storing Message-ID After Send (main.py modification)

```python
# After successful send in main.py
ok, message_id = send_brief_smtp(
    subject=subject, html_body=html, plain_text=brief, to=config.EMAIL_ADDRESS
)
if ok and message_id:
    store = WorkoutStore()
    store.store_brief_message(
        date_str=str(today),
        message_id=message_id,
        brief_text=brief,
        brief_type="morning",
    )
    store.close()
```

### Reply Watcher Main Loop

```python
def main():
    """Reply watcher entry point -- called by launchd every 10 minutes."""
    # 1. Check time window
    now = datetime.now(ZoneInfo(config.TIMEZONE))
    window_start = int(config.REPLY_WINDOW_START.split(":")[0])
    window_end = int(config.REPLY_WINDOW_END.split(":")[0])
    if not (window_start <= now.hour < window_end):
        return  # Outside polling window, exit silently

    # 2. Acquire lock
    lock_path = Path("/tmp/fitness_brief.lock")
    if lock_path.exists():
        logger.info("Lock file exists -- morning pipeline may be running, skipping")
        return

    # 3. Check daily cap
    store = WorkoutStore()
    today_str = now.strftime("%Y-%m-%d")
    if daily_cap_reached(store, today_str, cap=2):
        logger.info("Daily cap reached, skipping")
        store.close()
        return

    # 4. Get today's sent Message-IDs
    sent_ids = store.get_today_message_ids(today_str)
    if not sent_ids:
        store.close()
        return  # No brief sent today, nothing to watch for

    # 5. Connect IMAP and search for replies
    try:
        imap = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=30)
        imap.login(config.EMAIL_ADDRESS, config.GMAIL_APP_PASSWORD)
        imap.select("INBOX")

        replies = find_replies(imap, sent_ids)

        for reply_msg in replies:
            reply_msg_id = reply_msg.get("Message-ID", "")
            # Skip if already processed or system-sent
            if store.is_system_message_id(reply_msg_id):
                continue
            if store.is_reply_processed(reply_msg_id):
                continue

            # Extract and classify
            text = extract_reply_text(reply_msg)
            intent = classify_intent(text)

            # Process based on intent
            process_reply(intent, text, store, today_str)

            # Log the processed reply
            store.log_reply(today_str, reply_msg_id, intent)

    except Exception as e:
        logger.error("Reply watcher error: %s", e)
    finally:
        try:
            imap.logout()
        except Exception:
            pass
        store.close()
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Gmail API + OAuth for reading | IMAP + App Password | Still works 2026 | Avoids OAuth scope expansion |
| Long-running daemon | launchd polling | Project convention | Survives sleep/wake, simpler |
| Subject line matching for replies | In-Reply-To header search | RFC standard | Reliable even when users edit subjects |
| Full brief regeneration for adjustments | Partial section updates | User decision | Faster, cheaper, less noise |

## Open Questions

1. **Adjusted brief HTML formatting**
   - What we know: Adjusted briefs contain only changed sections, not the full brief
   - What's unclear: Should they reuse the full Material Design template (readiness card, etc.) or use a simpler format since only 1-2 sections are included?
   - Recommendation: Use a simplified template -- just the header, changed sections in cards, and a note explaining the change. Do not include the full readiness/biometric gauges.

2. **Vacation mode workout content**
   - What we know: Bodyweight-only, under 30 min, hotel-room friendly
   - What's unclear: Should there be a predefined set of vacation workouts in config.yaml, or should Claude generate them fresh each day?
   - Recommendation: Let Claude generate them with constraints in the system prompt. No config needed -- the prompt specifies "bodyweight only, no equipment, under 30 minutes."

3. **IMAP search efficiency with multiple Message-IDs**
   - What we know: Need to search for replies to today's brief Message-ID(s)
   - What's unclear: If there are multiple adjusted briefs, we have multiple Message-IDs. Searching for each sequentially could be slow.
   - Recommendation: In practice, there will be at most 3 Message-IDs per day (1 morning + 2 adjustments). Sequential search is fine. Optimize only if measured latency is >5 seconds.

4. **Config.yaml reply section defaults**
   - Recommendation: Add to config.yaml:
   ```yaml
   reply:
     window_start: "10:00"    # CST
     window_end: "13:00"      # CST
     poll_interval_min: 10
     daily_cap: 2
     vacation_max_days: 7
     sick_max_days: 14
   ```

## Sources

### Primary (HIGH confidence)
- Codebase inspection: `mailer.py`, `main.py`, `config.py`, `engine.py`, `workout_store.py`, `setup_launchd.py`
- `.planning/research/ARCHITECTURE.md` -- v2 architecture decisions (Message-ID threading, IMAP approach)
- `.planning/research/STACK.md` -- technology stack validation (imaplib, no new deps)
- `.planning/research/v2-PITFALLS.md` -- pitfall analysis (loop prevention, race conditions, quote stripping)
- [RFC 3501 Section 6.4.4](https://www.rfc-editor.org/rfc/rfc3501) -- IMAP SEARCH HEADER criterion
- [Python imaplib docs](https://docs.python.org/3/library/imaplib.html) -- stdlib IMAP client
- [IMAP Search Criteria Gist](https://gist.github.com/martinrusev/6121028) -- confirms `HEADER In-Reply-To` syntax

### Secondary (MEDIUM confidence)
- `.planning/quick/001-*/001-SUMMARY.md` -- reply window updated to 10 AM - 1 PM (quick-001)
- [email_reply_parser](https://github.com/zapier/email-reply-parser) -- reference for quote-stripping patterns (not used as dependency)

### Tertiary (LOW confidence)
- Gmail IMAP App Password continued support in 2026 -- based on v2 research claim, not independently reverified

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- all stdlib, validated against existing codebase
- Architecture: HIGH -- follows established patterns (launchd, SQLite, existing modules)
- IMAP search: HIGH -- RFC 3501 standard, confirmed with multiple sources
- Loop prevention: HIGH -- well-documented failure mode, three-layer defense
- Intent classification: MEDIUM -- keyword matching is straightforward, but edge cases in user replies are unknowable in advance
- Multi-day modes: MEDIUM -- persistence pattern is clear, but UX around expiry needs iteration

**Research date:** 2026-03-17
**Valid until:** 2026-04-17 (stable domain, no fast-moving dependencies)
