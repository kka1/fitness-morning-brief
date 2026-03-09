# Phase 10: Runtime Security Hardening - Research

**Researched:** 2026-03-09
**Domain:** Input sanitization, API response validation, timeout enforcement, PII audit
**Confidence:** HIGH

## Summary

This phase addresses five specific security gaps (SEC-04, SEC-05, SEC-07, SEC-08, SEC-13) identified in the v1 milestone audit. The codebase currently has no input sanitization on CSV/Hevy data before it enters Claude prompts, no schema validation on API responses, inconsistent timeout usage, and no PII audit of prompts. All five requirements are straightforward defensive-coding tasks that use Python standard library -- no new dependencies needed.

The primary risk surface is prompt injection via Strong CSV "Notes" and "Workout Notes" columns (currently ignored by the parser but could be added later) and Hevy workout titles/exercise names that flow directly into prompt text. API response validation is needed for Withings (which returns non-standard status codes in JSON body) and Fitbit (which uses nested dict access without shape checks). The Anthropic SDK already has a 10-minute default timeout, but Withings and Fitbit API calls have no timeouts set.

**Primary recommendation:** Implement all five requirements as pure defensive additions -- no refactoring needed. Each maps cleanly to a specific file and function.

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python `re` | stdlib | Regex-based sanitization of CSV/API text fields | No dependencies needed for simple text cleaning |
| Python `signal` | stdlib | Global pipeline timeout via SIGALRM | Standard Unix approach for process-level timeout |
| `requests` | existing | Already used -- just add `timeout=` parameter | Already in codebase |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `dataclasses` | stdlib | Already used for typed contracts | Schema validation via constructor checks |
| `pathlib.Path` | stdlib | Already used in config.py | Absolute path resolution |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| `signal.alarm` for global timeout | `multiprocessing` with timeout | signal.alarm is simpler but Unix-only (fine for this macOS/Linux project) |
| Manual response validation | `pydantic` | Overkill for 3-4 response shapes; manual checks are clearer |
| Regex sanitization | `bleach` or `html` module | Not HTML content -- workout text needs custom rules |

## Architecture Patterns

### Where Each Requirement Lives

```
SEC-04 (CSV sanitization)     -> engine.py: new sanitize_prompt_text() + call in format_session_history/format_session_plan
SEC-05 (API response validation) -> data_fetchers.py: validate shapes before dict access
SEC-07 (Absolute paths)       -> config.py: resolve all Path objects to absolute
SEC-08 (PII audit)            -> engine.py: audit build_system_prompt + build_user_prompt
SEC-13 (Global timeout)       -> main.py: signal.alarm wrapper around pipeline
```

### Pattern 1: Input Sanitization for Prompt Injection
**What:** Strip/escape any user-controlled text before it enters a Claude prompt.
**When to use:** Any string from external sources (CSV fields, API response text fields) that gets interpolated into prompt text.

The attack surface in this codebase:
1. **Strong CSV**: `exercise_name` and `title` (Workout Name) are extracted and used in prompts. "Notes" and "Workout Notes" columns are NOT currently parsed -- but should be proactively blocked.
2. **Hevy API**: `workout.title` and `exercise.title` flow into `WorkoutSession.title` and `ExerciseSet.exercise_name`, which enter prompts via `format_session_history()`.
3. **Config YAML**: `user_profile` fields (age, gender, height_cm, training_experience) enter the system prompt. These are user-controlled but self-authored -- lower risk.

Sanitization strategy:
```python
import re

def sanitize_prompt_text(text: str, max_length: int = 200) -> str:
    """Sanitize user-controlled text before prompt inclusion.

    - Strips control characters
    - Removes prompt injection markers (system/assistant/user role tags)
    - Truncates to max_length
    - Strips leading/trailing whitespace
    """
    # Remove control characters except newline/tab
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
    # Remove common prompt injection patterns
    text = re.sub(
        r'(^|\n)\s*(system|assistant|user|human|<\|im_start\|>|<\|im_end\|>)\s*:',
        r'\1',
        text,
        flags=re.IGNORECASE,
    )
    # Remove XML-like tags that could interfere with Claude's parsing
    text = re.sub(r'<(/?)(?:system|assistant|user|instructions?|prompt)>', '', text, flags=re.IGNORECASE)
    # Truncate
    text = text[:max_length].strip()
    return text
```

**Where to apply:**
- `workout_fetchers.py`: sanitize `exercise_name` and `title` during CSV parsing and Hevy conversion
- `engine.py`: sanitize in `format_session_history()` before building prompt strings

### Pattern 2: API Response Shape Validation
**What:** Check that API responses have the expected structure before accessing nested keys.
**When to use:** After every external API call, before dict access.

Current vulnerability points:
- Withings: `result.get("body", {}).get("measuregrps", [])` -- partial protection but `result["body"]` could be missing
- Fitbit: `resp.get("hrv", [])` then `hrv_data[0]["value"]` -- crashes if shape differs
- Hevy: Already validates `"workouts" in data` -- good pattern to replicate

```python
def _validate_fitbit_response(resp: dict, required_key: str, context: str) -> bool:
    """Validate Fitbit API response has expected top-level key.

    Returns True if valid, False if malformed.
    Logs a warning with context on failure.
    """
    if not isinstance(resp, dict):
        logger.warning("[VALIDATE] %s: response is not a dict (got %s)", context, type(resp).__name__)
        return False
    if required_key not in resp:
        logger.warning("[VALIDATE] %s: missing key '%s' in response keys: %s", context, required_key, list(resp.keys()))
        return False
    return True
```

### Pattern 3: Global Pipeline Timeout
**What:** Wrap the entire pipeline in a timeout so hung API calls cannot create zombie processes.
**When to use:** In `main.py` around the `--brief` execution path.

```python
import signal

class PipelineTimeout(Exception):
    """Raised when pipeline exceeds global timeout."""
    pass

def _timeout_handler(signum, frame):
    raise PipelineTimeout("Pipeline exceeded 60-second global timeout")

# In main():
signal.signal(signal.SIGALRM, _timeout_handler)
signal.alarm(60)  # 60 seconds
try:
    # ... pipeline logic ...
    pass
finally:
    signal.alarm(0)  # cancel alarm
```

**Note:** `signal.alarm` is Unix-only. For this macOS/Linux cron project, this is fine. If Windows support were needed, use `threading.Timer` instead.

### Pattern 4: Absolute Path Resolution
**What:** Resolve all file paths in config.py to absolute paths relative to the project root.
**When to use:** Any path loaded from config.yaml or derived from `__file__`.

Current gaps:
- `STRONG_CSV_PATH` is a relative string from config.yaml (e.g., `"strong_export.csv"`)
- `LOG_DIR` is a relative string (e.g., `"logs"`)
- When cron/launchd runs `main.py`, the working directory may not be the project root

Fix:
```python
# In config.py, after loading config.yaml:
_PROJECT_ROOT = Path(__file__).parent.resolve()

STRONG_CSV_PATH: str = str((_PROJECT_ROOT / _program.get("strong_csv_path", "strong_export.csv")).resolve())
LOG_DIR: str = str((_PROJECT_ROOT / _logging.get("log_dir", "logs")).resolve())
```

### Anti-Patterns to Avoid
- **Overly aggressive sanitization:** Don't strip legitimate exercise names like "Push-up (Assisted)" -- only strip control chars and injection markers
- **Silent validation failures:** Always log what was expected vs. what was received for API response validation
- **Per-call timeouts replacing global timeout:** Individual `requests` timeouts protect against single-call hangs; the global `signal.alarm` protects against cumulative slowness (10 API calls x 30s each = 5min total)

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| HTTP request timeouts | Custom socket-level timeout | `requests`' built-in `timeout=` param | Already handles connect + read timeouts correctly |
| Global process timeout | Threading-based watchdog | `signal.alarm()` | Simpler, Unix-standard, kills the process cleanly |
| Path resolution | Manual string concatenation | `pathlib.Path.resolve()` | Handles symlinks, `..`, relative paths correctly |
| JSON schema validation | Full pydantic models | Simple `isinstance` + key checks | Only 3-4 response shapes to validate |

## Common Pitfalls

### Pitfall 1: Sanitization Breaking Legitimate Exercise Names
**What goes wrong:** Aggressive regex strips parentheses, hyphens, or special characters from exercise names like "Dumbbell Curl (Incline)" or "Single-Leg RDL".
**Why it happens:** Treating all special characters as suspicious.
**How to avoid:** Only strip control characters and known prompt injection patterns. Keep alphanumeric, spaces, hyphens, parentheses, slashes, and periods.
**Warning signs:** Exercise names in prompts look garbled compared to config.yaml.

### Pitfall 2: signal.alarm Interfering with Retry Logic
**What goes wrong:** The 60-second global timeout fires during a legitimate retry sequence (e.g., 3 retries with 2/5/10 second delays = 17+ seconds per source).
**Why it happens:** Global timeout too aggressive for the total pipeline duration.
**How to avoid:** Set global timeout to 120 seconds (not 60) to accommodate retries across 3 data sources, OR set it to 60 but reduce individual retry delays. The requirement says 60 seconds for API calls -- interpret as per-call timeout, with a higher global timeout (e.g., 180s for the full pipeline).
**Warning signs:** Pipeline intermittently fails with PipelineTimeout on slow networks.

### Pitfall 3: Fitbit python-fitbit Library Timeout
**What goes wrong:** The `python-fitbit` library's `make_request()` method doesn't use timeouts by default. All 10+ Fitbit API calls could hang indefinitely.
**Why it happens:** The `timeout` parameter must be passed to the `Fitbit()` constructor, not to individual `make_request()` calls.
**How to avoid:** Pass `timeout=30` to the `Fitbit()` constructor in `get_fitbit_client()`.
**Warning signs:** Pipeline hangs indefinitely when Fitbit API is slow.

### Pitfall 4: Withings requests.post Without Timeout
**What goes wrong:** All 4 `requests.post()` calls in `data_fetchers.py` for Withings API have no `timeout` parameter.
**Why it happens:** Oversight during initial implementation.
**How to avoid:** Add `timeout=30` to every `requests.post()` call in data_fetchers.py.

### Pitfall 5: PII Leaking via EMAIL_ADDRESS in Error Paths
**What goes wrong:** `config.EMAIL_ADDRESS` is used in main.py for sending emails but could accidentally be logged or included in error messages that feed into prompts.
**Why it happens:** Error alert paths reference the email address.
**How to avoid:** Audit all string interpolation in engine.py prompts -- confirm only `user_profile` fields (age, gender, height, experience) enter prompts, not email or API keys.

## Code Examples

### SEC-04: Sanitize CSV/Hevy Text Before Prompt Inclusion
```python
# In engine.py or a new sanitize.py module:
import re

_INJECTION_PATTERNS = re.compile(
    r'(^|\n)\s*(system|assistant|user|human)\s*:',
    re.IGNORECASE,
)
_XML_INJECTION = re.compile(
    r'<(/?)(?:system|assistant|user|instructions?|prompt)>',
    re.IGNORECASE,
)
_CONTROL_CHARS = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')

def sanitize_prompt_text(text: str, max_length: int = 200) -> str:
    """Strip injection patterns and control characters from external text."""
    text = _CONTROL_CHARS.sub('', text)
    text = _INJECTION_PATTERNS.sub(r'\1', text)
    text = _XML_INJECTION.sub('', text)
    return text[:max_length].strip()
```

Apply in `format_session_history()`:
```python
# Before: lines.append(f"  - {ex_name}: {len(sets)} sets, best {lbs}lb{reps_str}")
# After:
safe_name = sanitize_prompt_text(ex_name, max_length=100)
lines.append(f"  - {safe_name}: {len(sets)} sets, best {lbs}lb{reps_str}")
```

### SEC-05: Validate Fitbit Response Shape
```python
# In data_fetchers.py:
def fetch_hrv(client: fitbit.Fitbit, target_date: date | None = None) -> dict:
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    default = {"daily_rmssd": None, "deep_rmssd": None}
    try:
        url = f"https://api.fitbit.com/1/user/-/hrv/date/{date_str}.json"
        resp = client.make_request(url)
        if not isinstance(resp, dict):
            logger.warning("[VALIDATE] HRV: response is not a dict")
            return default
        hrv_data = resp.get("hrv", [])
        if not isinstance(hrv_data, list):
            logger.warning("[VALIDATE] HRV: 'hrv' key is not a list")
            return default
        if hrv_data and isinstance(hrv_data[0], dict) and "value" in hrv_data[0]:
            value = hrv_data[0]["value"]
            if isinstance(value, dict):
                return {
                    "daily_rmssd": value.get("dailyRmssd"),
                    "deep_rmssd": value.get("deepRmssd"),
                }
    except Exception as e:
        print(f"HRV fetch error: {e}")
    return default
```

### SEC-07: Absolute Path Resolution in config.py
```python
# In config.py, after _CONFIG_PATH and _program loading:
_PROJECT_ROOT = Path(__file__).parent.resolve()

# Resolve relative paths to absolute:
STRONG_CSV_PATH: str = str((_PROJECT_ROOT / _program.get("strong_csv_path", "strong_export.csv")).resolve())
LOG_DIR: str = str((_PROJECT_ROOT / _logging.get("log_dir", "logs")).resolve())
FITBIT_TOKEN_FILE: Path = (_PROJECT_ROOT / "token_store.json").resolve()
```

### SEC-08: PII Audit Checklist
Current PII analysis of `build_system_prompt()` and `build_user_prompt()`:

| Field | In Prompt? | PII? | Action |
|-------|-----------|------|--------|
| age | Yes (system+user) | LOW risk demographic | Keep -- needed for coaching |
| gender | Yes (system+user) | LOW risk demographic | Keep -- needed for coaching |
| height_cm | Yes (system+user) | LOW risk demographic | Keep -- needed for coaching |
| training_experience | Yes (system+user) | No | Keep |
| EMAIL_ADDRESS | NO | YES | Confirmed safe -- not in prompts |
| name | NO | YES | No name field exists in config |
| API keys | NO | YES | Confirmed safe -- not in prompts |

**Finding:** No PII (name, email) currently enters Claude prompts. Age/gender/height are demographic data needed for coaching accuracy and are not personally identifiable on their own. The system is currently clean. Add a guard function that raises if `EMAIL_ADDRESS` or API keys are detected in prompt text.

```python
def assert_no_pii(prompt: str) -> None:
    """Raise ValueError if prompt contains known PII patterns."""
    import config
    if config.EMAIL_ADDRESS and config.EMAIL_ADDRESS in prompt:
        raise ValueError("PII detected: EMAIL_ADDRESS found in prompt")
    for key_name in ("ANTHROPIC_API_KEY", "WITHINGS_CLIENT_SECRET", "FITBIT_CLIENT_SECRET"):
        val = getattr(config, key_name, "")
        if val and val in prompt:
            raise ValueError(f"Credential detected: {key_name} found in prompt")
```

### SEC-13: Global Timeout + Per-Call Timeouts
```python
# In main.py:
import signal

PIPELINE_TIMEOUT_SECONDS = 180  # 3 minutes for full pipeline (allows retries)
API_CALL_TIMEOUT = 60  # per-call timeout for requests

class PipelineTimeout(Exception):
    pass

def _timeout_handler(signum, frame):
    raise PipelineTimeout(f"Pipeline exceeded {PIPELINE_TIMEOUT_SECONDS}s global timeout")

# Wrap pipeline execution:
signal.signal(signal.SIGALRM, _timeout_handler)
signal.alarm(PIPELINE_TIMEOUT_SECONDS)
try:
    # ... run pipeline ...
    pass
finally:
    signal.alarm(0)
```

```python
# In data_fetchers.py -- add timeout to all Withings requests:
resp = requests.post(
    WITHINGS_MEASURE_URL,
    headers={"Authorization": f"Bearer {access_token}"},
    data={...},
    timeout=60,  # SEC-13: 60-second per-call timeout
)

# In data_fetchers.py -- add timeout to Fitbit client:
def get_fitbit_client() -> fitbit.Fitbit:
    tokens = _load_tokens()
    if tokens is None:
        raise RuntimeError("No Fitbit tokens. Run: python fitbit_setup.py")
    return fitbit.Fitbit(
        client_id=config.FITBIT_CLIENT_ID,
        client_secret=config.FITBIT_CLIENT_SECRET,
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        expires_at=tokens.get("expires_at"),
        refresh_cb=_save_tokens,
        timeout=60,  # SEC-13: 60-second per-call timeout
    )
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| No prompt sanitization | Defense-in-depth sanitization | Ongoing best practice | Prevents prompt injection via user-controlled text |
| Trust API responses | Validate-then-use pattern | Standard practice | Prevents KeyError crashes on malformed responses |
| No timeouts on HTTP | Always set `timeout=` | `requests` library best practice | Prevents hung processes |

## Open Questions

1. **Global timeout value: 60s vs 180s?**
   - What we know: SEC-13 says "60-second timeout" for API calls. The retry logic adds 2+5+10=17s delays per source, with 3 sources = potentially 51s of just waiting.
   - What's unclear: Whether 60s means per-call or total pipeline.
   - Recommendation: Use 60s per individual API call (`timeout=60` on requests), and 180s as the global pipeline timeout via `signal.alarm`. This satisfies the requirement (60s per call) while allowing the full pipeline to complete.

2. **Should workout notes ever enter prompts?**
   - What we know: Strong CSV has "Notes" and "Workout Notes" columns. The parser currently ignores them. Hevy API responses may include `description` fields.
   - What's unclear: Whether future phases might want to include notes for context.
   - Recommendation: Proactively block notes fields from entering prompts. If ever added, they must pass through `sanitize_prompt_text()`.

## Sources

### Primary (HIGH confidence)
- Codebase analysis: `config.py`, `data_fetchers.py`, `engine.py`, `main.py`, `workout_fetchers.py` -- direct code review
- [python-fitbit API source](https://github.com/orcasgit/python-fitbit/blob/master/fitbit/api.py) -- timeout parameter confirmed via constructor
- [Anthropic SDK Python](https://github.com/anthropics/anthropic-sdk-python) -- default 10-minute timeout, auto-retry

### Secondary (MEDIUM confidence)
- v1-MILESTONE-AUDIT.md -- gap definitions SEC-04 through SEC-13

### Tertiary (LOW confidence)
- None -- all findings verified via direct code inspection

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- all stdlib, no new dependencies
- Architecture: HIGH -- direct code review of all affected files
- Pitfalls: HIGH -- identified from actual code patterns
- PII audit: HIGH -- reviewed both prompt-building functions line by line

**Research date:** 2026-03-09
**Valid until:** 2026-04-09 (stable -- security patterns don't change fast)
