# Phase 9: Graceful Degradation & End-to-End - Research

**Researched:** 2026-03-09
**Domain:** Pipeline resilience, retry logic, degraded data handling, E2E testing
**Confidence:** HIGH

## Summary

This phase hardens the existing pipeline so it always sends *something* useful -- even when one or more data sources fail. The codebase already has partial graceful degradation (Fitbit returns `BiometricData` with all-None fields on error, Withings returns empty `BodyComposition`, workout sync falls back to cached data). What's missing is: (1) retry-with-backoff before giving up on each source, (2) propagating failure context (error type, last-known values, staleness timestamps) through the pipeline so the email can show informative degradation notices, (3) an all-sources-failed error email, and (4) E2E tests covering both happy path and degradation scenarios.

The main architectural change is wrapping each data-fetch step in a retry helper and capturing per-source status metadata (success/failed/stale + error hint + timestamp) that flows into the prompt builder and HTML template. No new libraries are needed -- Python's `time.sleep` and existing `try/except` patterns suffice for retry logic. The existing `send_error_alert` and `save_brief_fallback` from Phase 8 handle the total-failure case.

**Primary recommendation:** Add a lightweight `FetchResult` dataclass that wraps each source's data + status metadata, then thread it through `build_user_prompt` and `format_brief_html` so degradation notices appear inline.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- Show last-known values with stale-data label and timestamp when a source is down (e.g., "HRV: 58ms -- last available 2 days ago")
- When biometrics unavailable, readiness defaults to yellow ("train as planned") with note explaining HRV data is missing
- When workout data unavailable, recommend rest day -- can't calculate progressive overload without history
- Always send partial data to Claude for AI brief generation -- Claude can acknowledge gaps and still give useful coaching
- Inline notes per affected section (e.g., under Readiness: "Note: HRV data unavailable, defaulting to yellow")
- Include brief technical hint when relevant (e.g., "Fitbit data unavailable (auth token expired)") so user knows if re-authorization is needed
- Subject line stays the same regardless -- content inside handles degradation messaging
- If ALL three data sources fail, send error-only email ("All data sources failed today, check logs") -- at least user knows the pipeline ran
- 3 retries with exponential backoff (2s, 5s, 10s) per source, then move on with available data
- Data sources fetched sequentially (simpler debugging, clearer logs)
- No overall pipeline timeout needed -- individual retries bound the total time
- Auth token refresh failure: log it, skip that source, note in email that re-authorization may be needed
- Real API calls for the happy-path E2E test -- actually hit Fitbit, Withings, workout sources, Claude, and send a real email
- E2E test supports both modes: --live sends real email, default is dry-run to file for inspection
- Test each degradation scenario (Fitbit down, Withings down, workout down) individually using simulated failures
- Verify each produces a correct degraded brief with appropriate notices
- All 4 sections present (Readiness, Today's Session, Body Recomp Pulse, One Coaching Note)
- No hallucinated exercises (exercises match config.yaml program)
- Weight targets match progressive overload engine output
- Degradation labels correct when a source is unavailable

### Claude's Discretion
- Exact retry delay values and backoff curve
- How to phrase stale-data labels and degradation notices
- Whether to add any visual styling to degradation notices in HTML email
- Template for the all-sources-failed error email

### Deferred Ideas (OUT OF SCOPE)
None
</user_constraints>

## Standard Stack

No new libraries needed. This phase uses only what's already in the project.

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python stdlib `time` | 3.x | `time.sleep()` for retry backoff | Built-in, no dependency |
| Python stdlib `logging` | 3.x | Structured log messages for retry attempts | Already used throughout |
| Python stdlib `traceback` | 3.x | Error context for degradation notices | Already used in mailer.py |
| `dataclasses` | 3.x | `FetchResult` status wrapper | Already used for BiometricData, ReadinessResult |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `unittest` / `pytest` | stdlib / existing | E2E and degradation tests | Test runner for validation |
| `unittest.mock` | stdlib | Simulate source failures in degradation tests | `patch` to force exceptions |

## Architecture Patterns

### Current Pipeline Flow (main.py lines 112-379)
```
1. sync workouts        -> WorkoutStore populated
2. fetch Fitbit         -> BiometricData
3. fetch Withings       -> BodyComposition + BodyCompAnalysis
4. compute readiness    -> ReadinessResult
5. determine session    -> next_session, last_weights
6. build prompts        -> system_prompt, user_prompt
7. generate brief       -> Claude API call
8. send email           -> SMTP or fallback
```

### Target Pipeline Flow (with degradation)
```
1. sync workouts (with retry)    -> FetchResult[WorkoutStore]
2. fetch Fitbit (with retry)     -> FetchResult[BiometricData]
3. fetch Withings (with retry)   -> FetchResult[BodyComposition]
4. CHECK: all three failed?      -> send error-only email, exit
5. compute readiness             -> ReadinessResult (yellow default if no bio)
6. determine session             -> rest day if no workouts
7. build prompts (degradation-aware) -> includes source status metadata
8. generate brief                -> Claude API call
9. send email (degradation notices in HTML)
```

### Pattern 1: FetchResult Wrapper
**What:** A dataclass that wraps any source's data with status metadata.
**When to use:** Every data source fetch step.
**Example:**
```python
from dataclasses import dataclass
from enum import Enum
from datetime import datetime

class SourceStatus(str, Enum):
    OK = "ok"
    STALE = "stale"       # using last-known data
    FAILED = "failed"     # no data at all

@dataclass(frozen=True)
class FetchResult:
    """Wraps a data source result with degradation metadata."""
    status: SourceStatus
    data: object           # BiometricData, BodyComposition, etc.
    error_hint: str = ""   # e.g., "auth token expired"
    last_available: datetime | None = None  # when data was last fresh
    retries_attempted: int = 0
```

### Pattern 2: Retry with Exponential Backoff
**What:** Generic retry wrapper with configurable delays.
**When to use:** Each data source fetch (Fitbit, Withings, workout sync).
**Example:**
```python
import time
import logging

logger = logging.getLogger("fitness_brief")

def retry_fetch(fn, source_name: str, delays=(2, 5, 10)):
    """Call fn() with retries. Returns (result, retries_used, last_error)."""
    last_error = None
    for attempt, delay in enumerate([0] + list(delays), 1):
        if delay > 0:
            logger.info("Retry %d/%d for %s in %ds...",
                        attempt - 1, len(delays), source_name, delay)
            time.sleep(delay)
        try:
            result = fn()
            return result, attempt - 1, None
        except Exception as e:
            last_error = e
            logger.warning("%s attempt %d failed: %s", source_name, attempt, e)
    return None, len(delays), last_error
```

### Pattern 3: Error Hint Extraction
**What:** Classify exceptions into user-friendly hints.
**When to use:** When building FetchResult after a failed retry chain.
**Example:**
```python
def _classify_error(error: Exception) -> str:
    """Turn an exception into a brief user-facing hint."""
    err_str = str(error).lower()
    if "401" in err_str or "unauthorized" in err_str or "token" in err_str:
        return "auth token expired -- re-authorize"
    if "timeout" in err_str or "timed out" in err_str:
        return "service timeout"
    if "connection" in err_str or "network" in err_str:
        return "network error"
    if "rate limit" in err_str or "429" in err_str:
        return "rate limited"
    return "service error"
```

### Pattern 4: Degradation-Aware Prompt Building
**What:** Include source status in the user prompt so Claude can acknowledge gaps.
**When to use:** In `build_user_prompt()` when sources have failed.
**Example addition to user prompt:**
```
DATA AVAILABILITY
- Fitbit: unavailable (auth token expired) -- readiness defaulting to yellow
- Withings: stale data from 2 days ago
- Workouts: ok (3 sessions loaded)

Note: Some data sources are unavailable today. Please acknowledge gaps
in your brief and adjust recommendations accordingly.
```

### Anti-Patterns to Avoid
- **Catching all exceptions silently:** Each retry must log the specific error. The current `except Exception as e: print(f"... error: {e}")` pattern in data_fetchers.py should be upgraded to `logger.warning()` with the error type.
- **Mixing retry logic into business logic:** Keep retry as a separate wrapper function, don't embed sleep/retry loops inside `fetch_hrv()`, `fetch_withings_body_composition()`, etc.
- **Retrying non-idempotent operations:** All three data fetches are read-only GETs/POSTs, so retrying is safe. Do NOT retry the Claude API call or email send in this retry wrapper (they have their own error handling).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Retry backoff | Custom while loop with counters | Simple `retry_fetch()` helper (see above) | 15 lines, no library needed for 3 retries |
| Error classification | Long if/elif chains per source | Single `_classify_error()` function | Common HTTP error patterns are shared across sources |
| Source status tracking | Ad-hoc boolean flags scattered through main.py | `FetchResult` dataclass | Clean, testable, flows through pipeline |
| All-sources-failed email | New email template from scratch | Extend existing `send_error_alert()` | Same SMTP infrastructure, just different content |

## Common Pitfalls

### Pitfall 1: Retry Delays Block the Pipeline Too Long
**What goes wrong:** 3 retries x 3 sources x (2+5+10)s = 51 seconds worst case. With sequential fetching, total could be ~1 minute of sleeping.
**Why it happens:** Exponential backoff on network errors that won't recover.
**How to avoid:** The user chose sequential fetching and no overall timeout, so this is acceptable. But log each retry clearly so the user can see what's happening in real-time. The total worst case is bounded: 3 sources x (0 + 2 + 5 + 10)s = 51s retry sleep + actual request time.
**Warning signs:** Pipeline log shows repeated "Retry N for Fitbit..." messages daily -- indicates persistent auth issue.

### Pitfall 2: Withings Token Rotation on Retry
**What goes wrong:** Withings rotates refresh tokens. If retry 1 refreshes the token and fails, retry 2 may try to refresh with the old (now-invalidated) refresh token.
**Why it happens:** `_refresh_withings_token()` saves the new token, but if the subsequent API call fails for a non-auth reason, the token is still valid. However, if the refresh itself partially fails (network error after server rotated but before client saved), the old refresh token is dead.
**How to avoid:** The retry wrapper should call the top-level `fetch_withings_body_composition()` which handles token refresh internally. Don't retry at the token-refresh level -- retry at the full-fetch level and let the existing refresh logic handle it.

### Pitfall 3: Stale Data Without Timestamp
**What goes wrong:** Email says "HRV: 58ms (stale)" but user can't tell if it's from yesterday or 2 weeks ago.
**Why it happens:** Not passing the last-known timestamp through the pipeline.
**How to avoid:** `FetchResult.last_available` must be populated. For Withings, `BodyComposition.date` already has this. For Fitbit, the `BiometricData.date` field serves this purpose. For workouts, `WorkoutStore.get_last_session_info()` returns the last session date.

### Pitfall 4: Claude Hallucinates When Given Incomplete Data
**What goes wrong:** Claude receives partial data and invents plausible values for missing fields.
**Why it happens:** The prompt doesn't explicitly tell Claude what's missing.
**How to avoid:** The user prompt must include a "DATA AVAILABILITY" section that explicitly lists which sources are unavailable and instructs Claude to acknowledge gaps rather than fill them.

### Pitfall 5: Degradation Notices Break HTML Layout
**What goes wrong:** Adding warning text to the email template causes layout issues in Gmail.
**Why it happens:** Gmail strips certain CSS (position, flexbox, etc.). Adding divs or styles inline can break the table-based layout.
**How to avoid:** Use the existing `_card()` helper or simple `<tr>` rows within existing table structures. Use inline styles only. A subtle background color (amber/yellow) for degradation notices is safe.

### Pitfall 6: main.py Try/Except Already Catches Everything
**What goes wrong:** The current `try/except Exception` in main.py (line 372) catches errors from ALL steps and sends an error alert. With degradation, individual step failures should NOT trigger this catch-all -- they should be handled gracefully.
**Why it happens:** The current architecture uses a single try/except for the entire pipeline.
**How to avoid:** Move each fetch step into its own try/except (or use the retry wrapper), and only let truly unexpected errors (prompt building crash, Claude API crash, email crash) bubble up to the outer catch-all.

## Code Examples

### Existing Graceful Degradation (Already in Codebase)

**Fitbit client error (data_fetchers.py line 770-772):**
```python
try:
    client = get_fitbit_client()
except Exception as e:
    print(f"Fitbit client error: {e}")
    return BiometricData(date=target)  # all-None fields
```

**Withings error (data_fetchers.py line 327-329):**
```python
except Exception as e:
    print(f"Withings fetch error: {e}")
    return BodyComposition(date=datetime.now())  # all-None fields
```

**Workout fallback chain (workout_fetchers.py line 386-449):**
```python
# Hevy API -> Drive CSV -> local CSV -> cached SQLite
# Already returns {"source": "cached", "count": 0, "cached_count": N}
```

**Readiness with no HRV (engine.py line 63-77):**
```python
if hrv_today is None:
    return ReadinessResult(
        status=ReadinessStatus.YELLOW,
        reasoning="No HRV data available -- defaulting to yellow (train as planned)",
        ...
    )
```

These existing patterns mean the pipeline won't crash on source failures. What's missing is: retries before giving up, and surfacing the failure reason in the email.

### Retry Wrapper (Recommended Implementation)
```python
def retry_fetch(fn, source_name, delays=(2, 5, 10)):
    """Retry fn() with exponential backoff. Returns (data, retries, error)."""
    last_error = None
    for attempt in range(1 + len(delays)):
        if attempt > 0:
            delay = delays[attempt - 1]
            logger.info("[RETRY] %s attempt %d/%d (waiting %ds)",
                        source_name, attempt, len(delays), delay)
            time.sleep(delay)
        try:
            return fn(), attempt, None
        except Exception as e:
            last_error = e
            logger.warning("[RETRY] %s attempt %d failed: %s: %s",
                           source_name, attempt + 1, type(e).__name__, e)
    return None, len(delays), last_error
```

### Degradation Notice HTML Styling (Recommended)
```python
def _degradation_notice(message: str) -> str:
    """Render an inline degradation notice for the HTML email."""
    return (
        f'<div style="background:#fff8e1;border-left:3px solid #ffc107;'
        f'padding:8px 12px;margin:8px 0;font-size:12px;'
        f'color:#795548;font-family:{FONT_STACK};">'
        f'{message}</div>'
    )
```

### All-Sources-Failed Email Template
```python
def send_all_failed_email(errors: dict, to: str) -> bool:
    """Send notification when all data sources failed."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    error_details = "\n".join(
        f"- {source}: {hint}" for source, hint in errors.items()
    )
    subject = "Pipeline Error - Fitness Morning Brief"
    html_body = f"""\
    <html><body style="font-family:sans-serif;padding:20px;">
    <h2 style="color:#ea4335;">All Data Sources Failed</h2>
    <p>Your morning brief pipeline ran at {timestamp} but couldn't
    retrieve data from any source.</p>
    <h3>Details</h3>
    <pre style="background:#f5f5f5;padding:12px;">{error_details}</pre>
    <p>Check your logs for full error details, or try re-authorizing
    your connected services.</p>
    </body></html>"""
    plain_text = f"All data sources failed at {timestamp}\n\n{error_details}"
    return send_brief_smtp(subject, html_body, plain_text, to)
```

### E2E Test Structure
```python
# test_e2e.py
import argparse
import sys
from pathlib import Path

def run_e2e(live=False):
    """Run end-to-end pipeline test.

    Args:
        live: If True, sends real email. If False, saves to dry_run/ dir.
    """
    # 1. Run full pipeline with --brief (and --email if live)
    # 2. Validate output has all 4 sections
    # 3. Check exercises against config.yaml
    # 4. Check weight targets against engine output

def run_degradation_test(source_to_fail: str):
    """Simulate a single source failure and validate degraded brief.

    Args:
        source_to_fail: "fitbit", "withings", or "workouts"
    """
    # 1. Patch the relevant fetch function to raise
    # 2. Run pipeline
    # 3. Verify degradation notices present
    # 4. Verify remaining data is correct
```

## State of the Art

| Old Approach (Current) | New Approach (Phase 9) | Impact |
|------------------------|------------------------|--------|
| Single try/except wrapping entire pipeline | Per-source try/except with retry | Pipeline continues on partial failure |
| Print statements for fetch errors | Logger.warning with error classification | Better diagnostics |
| BiometricData with all-None (silent degradation) | FetchResult with status + error_hint (explicit degradation) | User sees WHY data is missing |
| Pipeline crashes = error alert email | Pipeline degrades gracefully = partial brief; only total failure = error email | User almost always gets a useful brief |

## Open Questions

1. **Last-known Fitbit data retrieval**
   - What we know: `fetch_all_biometrics()` returns all-None on error. There's no mechanism to fetch "yesterday's data as fallback."
   - What's unclear: Should we store last-successful biometric data in SQLite (like we do with HRV history via `store_biometrics`)? Or is the current behavior (show "unavailable") sufficient?
   - Recommendation: For Phase 9, keep it simple. When Fitbit fails, show "unavailable" per the user's decision. The HRV history in SQLite already provides the last-known baseline for context. Adding a full biometrics cache is future scope.

2. **E2E test credential management**
   - What we know: E2E tests need real API credentials to hit live services.
   - What's unclear: How to handle test runs in CI or on machines without credentials.
   - Recommendation: E2E test should check for credentials at start and skip gracefully if missing, printing a clear message. This is a manual test, not CI.

## Sources

### Primary (HIGH confidence)
- Codebase analysis: `main.py`, `data_fetchers.py`, `engine.py`, `mailer.py`, `workout_fetchers.py`, `config.py`
- CONTEXT.md: User decisions from discussion phase

### Secondary (MEDIUM confidence)
- Python stdlib documentation for `time.sleep`, `logging`, `dataclasses`
- Existing Phase 8 patterns: `send_error_alert()`, `save_brief_fallback()`, `log_step()`

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - no new libraries, all Python stdlib
- Architecture: HIGH - patterns directly derived from existing codebase analysis
- Pitfalls: HIGH - identified from reading actual code paths and error handling
- E2E testing: MEDIUM - test structure is clear but credential handling for live tests needs validation at implementation time

**Research date:** 2026-03-09
**Valid until:** 2026-04-09 (stable domain, no fast-moving dependencies)
