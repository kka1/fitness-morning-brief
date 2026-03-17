"""Reply watcher for Fitness Morning Brief emails.

Polls Gmail IMAP for replies to sent morning briefs, classifies intent,
and routes to appropriate handler (resend, keyword override, free-text
adjustment via Claude, sick/vacation mode, clarification).

Run standalone: python reply_watcher.py
Designed to be called by launchd every 10 minutes during the reply window.

Loop prevention layers:
  1. Skip replies whose Message-ID matches a system-sent email
  2. Only search for In-Reply-To matching known system Message-IDs (not all INBOX)
  3. Daily cap on processed replies
"""

from __future__ import annotations

import calendar
import email
import email.utils
import fcntl
import imaplib
import logging
import re
import subprocess
import sys
from datetime import datetime, timedelta
from email.message import Message
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import make_msgid
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic

import config
from workout_store import WorkoutStore

logger = logging.getLogger("reply_watcher")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).parent.resolve()
LOCK_PATH = Path("/tmp/fitness_brief.lock")
IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
IMAP_TIMEOUT = 30

# Intent keyword sets
RESEND_KEYWORDS = {"resend", "re-send", "new brief", "refresh"}
REST_KEYWORDS = {"rest day", "rest", "take a rest"}
DELOAD_KEYWORDS = {"deload", "de-load", "light day", "easy day"}
SKIP_KEYWORDS = {"skip", "skip today", "no workout"}
SICK_KEYWORDS = {"sick", "i'm sick", "im sick", "not feeling well", "ill"}
VACATION_PATTERNS = [r"\bvacation\b", r"\bon vacation\b", r"\btraveling\b", r"\btravel\b"]
BACK_KEYWORDS = {"back", "i'm back", "im back", "back to normal"}

# Lock file descriptor (module-level so release_lock can access it)
_lock_fd = None


# ---------------------------------------------------------------------------
# IMAP connection
# ---------------------------------------------------------------------------

def connect_imap() -> imaplib.IMAP4_SSL:
    """Connect to Gmail IMAP with App Password and select INBOX.

    Returns an authenticated IMAP4_SSL connection with INBOX selected.
    Raises imaplib.IMAP4.error on auth/connection failure.
    """
    conn = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=IMAP_TIMEOUT)
    conn.login(config.SENDER_EMAIL, config.GMAIL_APP_PASSWORD)
    conn.select("INBOX")
    return conn


# ---------------------------------------------------------------------------
# Reply detection
# ---------------------------------------------------------------------------

def find_replies(imap_conn: imaplib.IMAP4_SSL, sent_message_ids: list[str]) -> list[Message]:
    """Find INBOX messages that are replies to any of the sent Message-IDs.

    Uses IMAP HEADER In-Reply-To search per RFC 3501. This is loop prevention
    layer 2: we only look for replies to known system emails, not all INBOX.

    Args:
        imap_conn: Authenticated IMAP connection with INBOX selected.
        sent_message_ids: List of Message-IDs from briefs sent today.

    Returns:
        List of email.message.Message objects that are replies.
    """
    replies = []
    for msg_id in sent_message_ids:
        # IMAP HEADER search for In-Reply-To matching this Message-ID
        search_criteria = f'(HEADER In-Reply-To "{msg_id}")'
        try:
            status, data = imap_conn.search(None, search_criteria)
            if status != "OK" or not data or not data[0]:
                continue

            msg_nums = data[0].split()
            for num in msg_nums:
                status, msg_data = imap_conn.fetch(num, "(RFC822)")
                if status != "OK" or not msg_data or not msg_data[0]:
                    continue
                raw_email = msg_data[0][1]
                msg = email.message_from_bytes(raw_email)
                replies.append(msg)
        except imaplib.IMAP4.error as e:
            logger.warning("IMAP search failed for Message-ID %s: %s", msg_id, e)
            continue

    return replies


# ---------------------------------------------------------------------------
# Text extraction
# ---------------------------------------------------------------------------

# Pattern to match "On <date> <person> wrote:" quote headers
_QUOTE_HEADER_RE = re.compile(
    r"^On\s+.+?\s+wrote:\s*$",
    re.MULTILINE | re.IGNORECASE,
)

# Signature delimiter per RFC 3676
_SIGNATURE_DELIM = "\n-- \n"


def extract_reply_text(msg: Message) -> str:
    """Extract the user's reply text, stripping quoted text and signatures.

    Processing:
      1. Get plain text body from MIME message
      2. Split on "On ... wrote:" pattern, keep text before it
      3. Remove lines starting with ">"
      4. Split on signature delimiter ("-- "), keep text before it
      5. Strip whitespace

    Args:
        msg: An email.message.Message object.

    Returns:
        Cleaned reply text string.
    """
    # Get plain text body
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            if content_type == "text/plain":
                charset = part.get_content_charset() or "utf-8"
                payload = part.get_payload(decode=True)
                if payload:
                    body = payload.decode(charset, errors="replace")
                break
    else:
        charset = msg.get_content_charset() or "utf-8"
        payload = msg.get_payload(decode=True)
        if payload:
            body = payload.decode(charset, errors="replace")
        else:
            # Fallback for non-encoded payloads (e.g., test messages)
            body = msg.get_payload() or ""

    # Strip quoted text: split on "On ... wrote:" and keep text before
    parts = _QUOTE_HEADER_RE.split(body, maxsplit=1)
    text = parts[0]

    # Remove individual quoted lines (starting with ">")
    lines = text.split("\n")
    lines = [line for line in lines if not line.startswith(">")]
    text = "\n".join(lines)

    # Strip signature
    if _SIGNATURE_DELIM in text:
        text = text.split(_SIGNATURE_DELIM, 1)[0]

    return text.strip()


# ---------------------------------------------------------------------------
# Intent classification
# ---------------------------------------------------------------------------

def classify_intent(text: str) -> str:
    """Classify the intent of a reply based on keyword matching.

    Order of checks (first match wins):
      1. resend
      2. rest_override
      3. deload_override
      4. skip_override
      5. mode_exit (back)
      6. sick_mode
      7. vacation_mode
      8. If short (<3 words, no "?") -> ambiguous
      9. Otherwise -> adjustment

    Args:
        text: Cleaned reply text (from extract_reply_text).

    Returns:
        Intent string: one of resend, rest_override, deload_override,
        skip_override, mode_exit, sick_mode, vacation_mode, adjustment, ambiguous.
    """
    normalized = text.lower().strip().rstrip("!.,;:")

    # Check keyword sets in priority order
    if normalized in RESEND_KEYWORDS:
        return "resend"

    if normalized in REST_KEYWORDS:
        return "rest_override"

    if normalized in DELOAD_KEYWORDS:
        return "deload_override"

    if normalized in SKIP_KEYWORDS:
        return "skip_override"

    if normalized in BACK_KEYWORDS:
        return "mode_exit"

    if normalized in SICK_KEYWORDS:
        return "sick_mode"

    # Vacation uses regex patterns (more varied phrasing)
    for pattern in VACATION_PATTERNS:
        if re.search(pattern, normalized):
            return "vacation_mode"

    # Short replies without question marks are ambiguous
    word_count = len(normalized.split())
    if word_count < 3 and "?" not in text:
        return "ambiguous"

    # Anything else is a free-text adjustment request
    return "adjustment"


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------

def handle_resend() -> None:
    """Re-run the full morning brief pipeline and send a fresh email.

    Invokes main.py --brief --email as a subprocess (REPLY-03).
    """
    logger.info("Resend requested -- running full pipeline")
    try:
        result = subprocess.run(
            [sys.executable, "main.py", "--brief", "--email"],
            cwd=str(PROJECT_ROOT),
            timeout=180,
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            logger.info("Resend pipeline completed successfully")
        else:
            logger.error(
                "Resend pipeline failed (exit %d): %s",
                result.returncode,
                result.stderr[:500] if result.stderr else "no stderr",
            )
    except subprocess.TimeoutExpired:
        logger.error("Resend pipeline timed out after 180s")
    except Exception as e:
        logger.error("Resend pipeline error: %s", e)


def handle_keyword_override(intent: str, store: WorkoutStore) -> None:
    """Send a short adjusted brief for keyword overrides (rest/deload/skip).

    Sends a standalone email (not threaded) with a simple HTML wrapper.
    Stores the sent Message-ID for loop prevention (REPLY-05).

    Args:
        intent: One of rest_override, deload_override, skip_override.
        store: WorkoutStore instance for storing the sent Message-ID.
    """
    tz = ZoneInfo(config.TIMEZONE)
    now = datetime.now(tz)
    today_label = now.strftime("%A, %B %d")
    today_str = now.strftime("%Y-%m-%d")

    # Content varies by intent
    content_map = {
        "rest_override": (
            "Rest Day Override",
            "Rest day override applied. Take today off. "
            "Focus on recovery, mobility, and hydration."
        ),
        "deload_override": (
            "Deload Override",
            "Deload override applied. If you train today, use 50-60% of your "
            "normal working weights for the same rep scheme."
        ),
        "skip_override": (
            "Workout Skipped",
            "Workout skipped for today. Enjoy your day off. "
            "Tomorrow's brief will pick up where you left off."
        ),
    }

    title, explanation = content_map.get(intent, ("Adjusted Brief", "Override applied."))

    html_body = (
        '<html><body style="font-family: \'Roboto\', Arial, sans-serif; padding: 20px;">'
        f"<h2>{title}</h2>"
        f"<p><em>{explanation}</em></p>"
        "<hr>"
        "<p style=\"color: #666; font-size: 12px;\">This is an adjusted brief in response to your reply.</p>"
        "</body></html>"
    )
    plain_text = f"{title}\n\n{explanation}"
    subject = f"Adjusted: Your Morning Training Brief -- {today_label}"

    from mailer import send_brief_smtp

    ok, msg_id = send_brief_smtp(
        subject=subject,
        html_body=html_body,
        plain_text=plain_text,
        to=config.EMAIL_ADDRESS,
    )

    if ok and msg_id:
        store.store_brief_message(today_str, msg_id, plain_text, brief_type="adjusted")
        logger.info("Keyword override (%s) sent -- Message-ID: %s", intent, msg_id)
    else:
        logger.error("Failed to send keyword override email for intent: %s", intent)


def handle_clarification(store: WorkoutStore) -> None:
    """Send a one-time clarification email when the reply is ambiguous.

    Only one clarification attempt per ambiguous reply -- no further follow-up.
    Sends as a standalone email (not threaded). Stores Message-ID for loop prevention.

    Args:
        store: WorkoutStore instance for storing the sent Message-ID.
    """
    tz = ZoneInfo(config.TIMEZONE)
    now = datetime.now(tz)
    today_label = now.strftime("%A, %B %d")
    today_str = now.strftime("%Y-%m-%d")

    explanation = (
        "I didn't understand your reply. You can try:\n\n"
        "- 'resend' for a fresh brief\n"
        "- 'rest day' / 'deload' / 'skip' for quick overrides\n"
        "- Describe what you'd like changed (e.g., 'only 30 min today')"
    )

    html_body = (
        '<html><body style="font-family: \'Roboto\', Arial, sans-serif; padding: 20px;">'
        "<h2>Clarification Needed</h2>"
        "<p><em>I didn't understand your reply. You can try:</em></p>"
        "<ul>"
        "<li><strong>resend</strong> -- for a fresh brief</li>"
        "<li><strong>rest day</strong> / <strong>deload</strong> / <strong>skip</strong> -- for quick overrides</li>"
        "<li>Describe what you'd like changed (e.g., 'only 30 min today')</li>"
        "</ul>"
        "<hr>"
        "<p style=\"color: #666; font-size: 12px;\">This is a one-time clarification. "
        "Reply again with a clearer request.</p>"
        "</body></html>"
    )
    plain_text = f"Clarification Needed\n\n{explanation}"
    subject = f"Adjusted: Your Morning Training Brief -- {today_label}"

    from mailer import send_brief_smtp

    ok, msg_id = send_brief_smtp(
        subject=subject,
        html_body=html_body,
        plain_text=plain_text,
        to=config.EMAIL_ADDRESS,
    )

    if ok and msg_id:
        store.store_brief_message(today_str, msg_id, plain_text, brief_type="clarification")
        logger.info("Clarification email sent -- Message-ID: %s", msg_id)
    else:
        logger.error("Failed to send clarification email")


# ---------------------------------------------------------------------------
# Claude adjustment prompts
# ---------------------------------------------------------------------------

ADJUSTMENT_SYSTEM_PROMPT = """\
You are a personal strength coach assistant. The user received a morning training
brief and has replied with a modification request.

Your job:
1. Understand what the user wants changed
2. Generate ONLY the changed sections (not the full brief)
3. Start with a one-line explanation of what you changed and why
4. Use the same formatting (## headers, markdown) as the original brief
5. ONLY reference exercises from the original brief -- do NOT invent new exercises
6. For time constraints, reduce volume (fewer sets or exercises) while keeping the most important compound movements
7. For exercise swaps, suggest alternatives from the user's training program
8. For intensity changes, adjust weights/reps accordingly
9. For general coaching questions, answer directly in 2-3 sentences without regenerating any brief sections
10. If the original brief includes a cardio recommendation (zone 2 session), preserve the cardio section in your response unless the user's request specifically changes or removes it

If you cannot understand the request, say so clearly in one sentence.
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

Generate the adjusted sections only (or answer the question directly).
"""


# ---------------------------------------------------------------------------
# Markdown-to-HTML helper (minimal, for adjusted brief emails)
# ---------------------------------------------------------------------------

def _simple_md_to_html(text: str) -> str:
    """Convert basic markdown (headers, bold, italic, lists) to HTML."""
    lines = text.split("\n")
    result = []
    in_list = False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            if in_list:
                result.append("</ul>")
                in_list = False
            result.append("<br>")
            continue

        # Headers
        header_match = re.match(r"^(#{2,3})\s+(.+)", stripped)
        if header_match:
            if in_list:
                result.append("</ul>")
                in_list = False
            level = len(header_match.group(1))
            htext = header_match.group(2)
            htext = re.sub(r"\*\*(.+?)\*\*", r"\1", htext)
            size = "15px" if level == 2 else "13px"
            result.append(
                f"<p style='margin:12px 0 4px 0;font-size:{size};font-weight:600;"
                f"color:#1f1f1f;'>{htext}</p>"
            )
            continue

        # Bold and italic
        stripped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", stripped)
        stripped = re.sub(r"\*(.+?)\*", r"<em>\1</em>", stripped)

        # List items
        if re.match(r"^[-•]\s", stripped):
            if not in_list:
                result.append("<ul style='margin:4px 0;padding-left:20px;'>")
                in_list = True
            item_text = re.sub(r"^[-•]\s+", "", stripped)
            result.append(f"<li style='margin:2px 0;'>{item_text}</li>")
            continue

        if in_list:
            result.append("</ul>")
            in_list = False

        result.append(f"<p style='margin:4px 0;'>{stripped}</p>")

    if in_list:
        result.append("</ul>")

    return "\n".join(result)


# ---------------------------------------------------------------------------
# Date parsing helper for mode expiry
# ---------------------------------------------------------------------------

_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
    "mon": 0, "tue": 1, "wed": 2, "thu": 3,
    "fri": 4, "sat": 5, "sun": 6,
}

_MONTHS = {name.lower(): num for num, name in enumerate(calendar.month_name) if num}
_MONTHS.update({name.lower(): num for num, name in enumerate(calendar.month_abbr) if num})


def _parse_expiry_date(reply_text: str, default_days: int) -> str:
    """Parse an expiry date from reply text, returning ISO date string.

    Looks for patterns like:
      - "until Friday" -> next occurrence of Friday
      - "until March 25" or "until Mar 25" -> that date
      - "5 days" or "for 5 days" -> today + 5 days
      - Default: today + default_days
    """
    text = reply_text.lower()
    today = datetime.now(ZoneInfo(config.TIMEZONE)).date()

    # Pattern: "N days"
    days_match = re.search(r"(\d+)\s*days?", text)
    if days_match:
        n = int(days_match.group(1))
        return (today + timedelta(days=n)).isoformat()

    # Pattern: "until {weekday}"
    for word in text.split():
        cleaned = word.strip(".,!;:")
        if cleaned in _WEEKDAYS:
            target_wd = _WEEKDAYS[cleaned]
            days_ahead = (target_wd - today.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7  # next week if same day
            return (today + timedelta(days=days_ahead)).isoformat()

    # Pattern: "until {month} {day}" or "{month} {day}"
    month_day_match = re.search(
        r"(january|february|march|april|may|june|july|august|september|"
        r"october|november|december|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
        r"\s+(\d{1,2})",
        text,
    )
    if month_day_match:
        month_num = _MONTHS[month_day_match.group(1)]
        day_num = int(month_day_match.group(2))
        year = today.year
        try:
            target = today.replace(month=month_num, day=day_num)
            if target < today:
                target = target.replace(year=year + 1)
            return target.isoformat()
        except ValueError:
            pass  # invalid date, fall through to default

    # Default
    return (today + timedelta(days=default_days)).isoformat()


# ---------------------------------------------------------------------------
# Adjustment handler (Claude-powered free-text)
# ---------------------------------------------------------------------------

def handle_adjustment(reply_text: str, store: WorkoutStore, today_str: str) -> None:
    """Interpret a free-text reply via Claude and send an adjusted brief.

    Retrieves the original brief text for context, calls Claude to generate
    only the changed sections, and sends a new email with a distinct subject.

    Args:
        reply_text: The user's reply text (cleaned).
        store: WorkoutStore instance.
        today_str: Today's date as YYYY-MM-DD.
    """
    from mailer import send_brief_smtp

    tz = ZoneInfo(config.TIMEZONE)
    now = datetime.now(tz)
    today_label = now.strftime("%A, %B %d")

    # Retrieve original brief text
    original_brief_text = None
    msg_ids = store.get_today_message_ids(today_str)
    for msg_id in msg_ids:
        text = store.get_brief_text_for_message(msg_id)
        if text:
            original_brief_text = text
            break

    if not original_brief_text:
        logger.warning("No original brief text found for today -- sending clarification")
        _send_simple_email(
            store,
            today_str,
            today_label,
            "No Brief Found",
            "No morning brief found for today to adjust. Try 'resend' to get a fresh brief first.",
            brief_type="clarification",
        )
        return

    # Call Claude API for adjustment
    try:
        client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        response = client.messages.create(
            model=config.CLAUDE_MODEL,
            max_tokens=1000,
            system=ADJUSTMENT_SYSTEM_PROMPT,
            messages=[{
                "role": "user",
                "content": ADJUSTMENT_USER_TEMPLATE.format(
                    original_brief_text=original_brief_text,
                    reply_text=reply_text,
                ),
            }],
            timeout=60.0,
        )
        adjusted_text = response.content[0].text
    except Exception as e:
        logger.error("Claude API error during adjustment: %s", e)
        _send_simple_email(
            store,
            today_str,
            today_label,
            "Adjustment Failed",
            "Sorry, I couldn't process your adjustment request right now. "
            "Try 'resend' for a fresh brief, or reply again in a few minutes.",
            brief_type="clarification",
        )
        return

    # Build and send adjusted brief email
    first_line = adjusted_text.split("\n", 1)[0].strip()
    adjusted_html = _simple_md_to_html(adjusted_text)

    html_body = (
        '<html><body style="font-family: \'Roboto\', Arial, sans-serif; '
        'max-width: 600px; margin: 0 auto; padding: 20px;">'
        '<h2 style="color: #1a73e8;">Adjusted Brief</h2>'
        f'<p style="color: #666; font-style: italic;">Adjusted per your request: {first_line}</p>'
        '<hr style="border: 1px solid #e0e0e0;">'
        f'{adjusted_html}'
        '<hr style="border: 1px solid #e0e0e0;">'
        '<p style="color: #999; font-size: 12px;">Generated by Fitness Morning Brief</p>'
        '</body></html>'
    )
    plain_text = f"Adjusted Brief\n\n{adjusted_text}"
    subject = f"Adjusted: Your Morning Training Brief -- {today_label}"

    ok, msg_id = send_brief_smtp(
        subject=subject,
        html_body=html_body,
        plain_text=plain_text,
        to=config.EMAIL_ADDRESS,
    )

    if ok and msg_id:
        store.store_brief_message(today_str, msg_id, plain_text, brief_type="adjusted")
        logger.info("Adjusted brief sent -- Message-ID: %s", msg_id)
    else:
        logger.error("Failed to send adjusted brief email")


# ---------------------------------------------------------------------------
# Mode change handler (sick / vacation)
# ---------------------------------------------------------------------------

def handle_mode_change(intent: str, reply_text: str, store: WorkoutStore) -> None:
    """Activate sick or vacation mode with expiry date.

    Parses expiry from reply text (heuristic), stores mode in SQLite,
    and sends a confirmation email.

    Args:
        intent: "sick_mode" or "vacation_mode".
        reply_text: The user's reply text.
        store: WorkoutStore instance.
    """
    from mailer import send_brief_smtp

    tz = ZoneInfo(config.TIMEZONE)
    now = datetime.now(tz)
    today_str = now.strftime("%Y-%m-%d")
    today_label = now.strftime("%A, %B %d")

    mode = "sick" if intent == "sick_mode" else "vacation"
    default_days = (
        config.REPLY_CONFIG["sick_max_days"]
        if mode == "sick"
        else config.REPLY_CONFIG["vacation_max_days"]
    )

    expires_at = _parse_expiry_date(reply_text, default_days)

    try:
        store.set_user_mode(mode=mode, started_at=today_str, expires_at=expires_at)
    except Exception as e:
        logger.error("Failed to set user mode: %s", e)
        return

    # Build confirmation
    if mode == "sick":
        title = "Sick Mode Activated"
        explanation = (
            f"Sick mode activated. Your morning briefs will focus on rest and "
            f"recovery until {expires_at}. Reply BACK when you're feeling better."
        )
    else:
        title = "Vacation Mode Activated"
        explanation = (
            f"Vacation mode activated. Your morning briefs will include "
            f"bodyweight-only, no-equipment workouts until {expires_at}. "
            f"Reply BACK when you're home."
        )

    html_body = (
        '<html><body style="font-family: \'Roboto\', Arial, sans-serif; padding: 20px;">'
        f"<h2>{title}</h2>"
        f"<p><em>{explanation}</em></p>"
        "<hr>"
        '<p style="color: #666; font-size: 12px;">Reply BACK to exit this mode early.</p>'
        "</body></html>"
    )
    plain_text = f"{title}\n\n{explanation}"
    subject = f"Adjusted: Your Morning Training Brief -- {today_label}"

    ok, msg_id = send_brief_smtp(
        subject=subject,
        html_body=html_body,
        plain_text=plain_text,
        to=config.EMAIL_ADDRESS,
    )

    if ok and msg_id:
        store.store_brief_message(today_str, msg_id, plain_text, brief_type="adjusted")
        logger.info("%s mode activated until %s -- Message-ID: %s", mode, expires_at, msg_id)
    else:
        logger.error("Failed to send %s mode confirmation email", mode)


# ---------------------------------------------------------------------------
# Mode exit handler
# ---------------------------------------------------------------------------

def handle_mode_exit(store: WorkoutStore) -> None:
    """Clear the active user mode (sick/vacation) and send confirmation.

    Args:
        store: WorkoutStore instance.
    """
    from mailer import send_brief_smtp

    tz = ZoneInfo(config.TIMEZONE)
    now = datetime.now(tz)
    today_str = now.strftime("%Y-%m-%d")
    today_label = now.strftime("%A, %B %d")

    current_mode = store.get_user_mode()
    if not current_mode:
        _send_simple_email(
            store,
            today_str,
            today_label,
            "No Active Mode",
            "No active mode to exit. Your briefs are already in normal mode.",
            brief_type="clarification",
        )
        return

    try:
        store.clear_user_mode()
    except Exception as e:
        logger.error("Failed to clear user mode: %s", e)
        return

    title = "Welcome Back!"
    explanation = (
        "Welcome back! Your morning briefs are back to normal training mode. "
        "Tomorrow's brief will have your regular workout prescription."
    )

    html_body = (
        '<html><body style="font-family: \'Roboto\', Arial, sans-serif; padding: 20px;">'
        f"<h2>{title}</h2>"
        f"<p><em>{explanation}</em></p>"
        "<hr>"
        '<p style="color: #666; font-size: 12px;">Normal training briefs resume tomorrow.</p>'
        "</body></html>"
    )
    plain_text = f"{title}\n\n{explanation}"
    subject = f"Adjusted: Your Morning Training Brief -- {today_label}"

    ok, msg_id = send_brief_smtp(
        subject=subject,
        html_body=html_body,
        plain_text=plain_text,
        to=config.EMAIL_ADDRESS,
    )

    if ok and msg_id:
        store.store_brief_message(today_str, msg_id, plain_text, brief_type="adjusted")
        logger.info("Mode exited, back to normal -- Message-ID: %s", msg_id)
    else:
        logger.error("Failed to send mode exit confirmation email")


# ---------------------------------------------------------------------------
# Simple email helper (used by multiple handlers for error/info messages)
# ---------------------------------------------------------------------------

def _send_simple_email(
    store: WorkoutStore,
    today_str: str,
    today_label: str,
    title: str,
    explanation: str,
    brief_type: str = "adjusted",
) -> None:
    """Send a simple HTML email and store its Message-ID.

    Used internally by handlers for error messages, confirmations, etc.
    """
    from mailer import send_brief_smtp

    html_body = (
        '<html><body style="font-family: \'Roboto\', Arial, sans-serif; padding: 20px;">'
        f"<h2>{title}</h2>"
        f"<p><em>{explanation}</em></p>"
        "<hr>"
        '<p style="color: #666; font-size: 12px;">Generated by Fitness Morning Brief</p>'
        "</body></html>"
    )
    plain_text = f"{title}\n\n{explanation}"
    subject = f"Adjusted: Your Morning Training Brief -- {today_label}"

    ok, msg_id = send_brief_smtp(
        subject=subject,
        html_body=html_body,
        plain_text=plain_text,
        to=config.EMAIL_ADDRESS,
    )

    if ok and msg_id:
        store.store_brief_message(today_str, msg_id, plain_text, brief_type=brief_type)
        logger.info("Simple email (%s) sent -- Message-ID: %s", title, msg_id)
    else:
        logger.error("Failed to send simple email: %s", title)


# ---------------------------------------------------------------------------
# Lock file management
# ---------------------------------------------------------------------------

def acquire_lock() -> bool:
    """Acquire an exclusive lock using flock on the lock file.

    Returns True if lock acquired, False if another process holds it.
    The lock is held for the duration of execution (released via release_lock).
    """
    global _lock_fd
    try:
        _lock_fd = open(LOCK_PATH, "w")
        fcntl.flock(_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except (OSError, IOError):
        if _lock_fd:
            _lock_fd.close()
            _lock_fd = None
        return False


def release_lock() -> None:
    """Release the flock and close the lock file descriptor."""
    global _lock_fd
    if _lock_fd:
        try:
            fcntl.flock(_lock_fd, fcntl.LOCK_UN)
            _lock_fd.close()
        except (OSError, IOError):
            pass
        _lock_fd = None


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def main() -> None:
    """Poll Gmail IMAP for replies to today's morning briefs and process them.

    Called by launchd every 10 minutes. Exits silently outside the reply window.
    Uses lock file to prevent concurrent execution with the morning pipeline.
    """
    # Configure logging: only warnings by default, INFO for processed replies
    logging.basicConfig(
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        level=logging.WARNING,
    )
    logger.setLevel(logging.INFO)

    # Check time window
    tz = ZoneInfo(config.TIMEZONE)
    now = datetime.now(tz)

    window_start_str = config.REPLY_CONFIG["window_start"]
    window_end_str = config.REPLY_CONFIG["window_end"]

    start_hour, start_min = (int(x) for x in window_start_str.split(":"))
    end_hour, end_min = (int(x) for x in window_end_str.split(":"))

    window_start = now.replace(hour=start_hour, minute=start_min, second=0, microsecond=0)
    window_end = now.replace(hour=end_hour, minute=end_min, second=0, microsecond=0)

    if not (window_start <= now <= window_end):
        return  # Outside reply window -- exit silently

    # Acquire lock
    if not acquire_lock():
        logger.info("Lock held by another process -- skipping this poll")
        return

    imap_conn = None
    store = None
    try:
        # Open workout store
        store = WorkoutStore(str(PROJECT_ROOT / "workout_data.db"))
        today_str = now.strftime("%Y-%m-%d")

        # Check daily cap
        reply_count = store.get_reply_count_for_date(today_str)
        daily_cap = config.REPLY_CONFIG["daily_cap"]
        if reply_count >= daily_cap:
            logger.info("Daily reply cap reached (%d/%d) -- skipping", reply_count, daily_cap)
            return

        # Get today's sent Message-IDs
        sent_ids = store.get_today_message_ids(today_str)
        if not sent_ids:
            return  # No brief sent today -- nothing to check

        # Connect to IMAP with one retry on connection failure
        try:
            imap_conn = connect_imap()
        except (imaplib.IMAP4.error, OSError) as e:
            logger.warning("IMAP connection failed, retrying: %s", e)
            try:
                imap_conn = connect_imap()
            except (imaplib.IMAP4.error, OSError) as e2:
                logger.error("IMAP connection failed after retry: %s", e2)
                return

        # Find replies to today's briefs
        replies = find_replies(imap_conn, sent_ids)

        for reply_msg in replies:
            # Get reply Message-ID
            reply_msg_id = reply_msg.get("Message-ID", "")

            # LOOP PREVENTION LAYER 1: skip our own emails
            if store.is_system_message_id(reply_msg_id):
                continue

            # Dedup: skip already-processed replies
            if store.is_reply_processed(reply_msg_id):
                continue

            # LOOP PREVENTION LAYER 3: re-check daily cap before each processing
            current_count = store.get_reply_count_for_date(today_str)
            if current_count >= daily_cap:
                logger.info("Daily cap reached during processing -- stopping")
                break

            # Extract and classify
            text = extract_reply_text(reply_msg)
            intent = classify_intent(text)
            logger.info("Reply processed -- intent: %s, text: %r", intent, text[:100])

            # Route to handler
            if intent == "resend":
                handle_resend()
            elif intent in ("rest_override", "deload_override", "skip_override"):
                handle_keyword_override(intent, store)
            elif intent in ("sick_mode", "vacation_mode"):
                try:
                    handle_mode_change(intent, text, store)
                except Exception as e:
                    logger.error("Mode change handler error: %s", e)
            elif intent == "mode_exit":
                try:
                    handle_mode_exit(store)
                except Exception as e:
                    logger.error("Mode exit handler error: %s", e)
            elif intent == "adjustment":
                try:
                    handle_adjustment(text, store, today_str)
                except Exception as e:
                    logger.error("Adjustment handler error: %s", e)
            elif intent == "ambiguous":
                handle_clarification(store)

            # Log the processed reply
            store.log_reply(today_str, reply_msg_id, intent)

    except Exception as e:
        logger.error("Reply watcher error: %s", e)
    finally:
        if imap_conn:
            try:
                imap_conn.logout()
            except Exception:
                pass
        if store:
            store.close()
        release_lock()


if __name__ == "__main__":
    main()
