# Technology Stack

**Project:** Fitness Morning Brief
**Researched:** 2026-03-13
**Scope:** v2 features -- conversational email replies, Fitbit nutrition data, zone 2 cardio

---

## Existing Stack (validated, DO NOT change)

| Technology | Version | Purpose |
|------------|---------|---------|
| Python | 3.11+ | Core language |
| `fitbit` (python-fitbit) | 0.3.1 | Fitbit Web API client |
| `anthropic` | 0.84.0 | Claude API |
| `requests` | 2.32.5 | Withings API |
| `google-api-python-client` | 2.192.0 | Google Drive (workout CSV download) |
| `google-auth-oauthlib` | 1.3.0 | Google OAuth |
| `keyring` | 25.7.0 | Secure token storage (macOS Keychain) |
| SQLite | stdlib | Workout + biometric history |
| SMTP (smtplib) | stdlib | Email sending via Gmail App Password |
| launchd | macOS | Daily scheduling |

---

## Feature 1: Email Reply Detection

### Decision: IMAP with Gmail App Password (stdlib `imaplib`)

**Confidence: HIGH**

**Recommendation: Use Python's built-in `imaplib` to read replies. No new dependencies needed.**

#### Why IMAP, not Gmail REST API

The project already sends email via SMTP with a Gmail App Password. The same App Password works for IMAP reading. This avoids:
- Adding Gmail REST API OAuth (sensitive scope, requires Google verification for `gmail.readonly`)
- Introducing a second auth mechanism alongside the existing SMTP path
- Adding dependency complexity for a simple polling operation

Gmail App Passwords work with IMAP as of 2025 (IMAP is enabled by default on all Google accounts since January 2025). The project already has `GMAIL_APP_PASSWORD` in `.env` and `config.py`.

#### Implementation approach

```python
import imaplib
import email

def check_for_replies(since_date: str) -> list[dict]:
    """Poll Gmail IMAP for replies to the morning brief."""
    mail = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    mail.login(config.EMAIL_ADDRESS, config.GMAIL_APP_PASSWORD)
    mail.select("INBOX")

    # Search for replies to morning brief emails by subject
    status, data = mail.search(None,
        f'(SUBJECT "Re: Morning Training Brief" SINCE {since_date})')

    # Parse reply body text
    replies = []
    for msg_id in data[0].split():
        _, msg_data = mail.fetch(msg_id, "(RFC822)")
        msg = email.message_from_bytes(msg_data[0][1])
        body = _extract_text_body(msg)
        replies.append({"subject": msg["Subject"], "body": body, "date": msg["Date"]})

    mail.logout()
    return replies
```

#### Stack additions

| Technology | Version | Purpose | Why |
|------------|---------|---------|-----|
| `imaplib` | stdlib | Read Gmail inbox | Zero dependencies, reuses existing App Password |
| `email` | stdlib | Parse MIME messages | Standard library, handles multipart emails |

**No new pip packages needed.** Both `imaplib` and `email` are Python standard library.

#### Polling strategy

- Run reply check at pipeline start (before brief generation)
- Search for replies received since last pipeline run (24h window)
- Search by subject line pattern: `SUBJECT "Re: Morning Training Brief"` or `SUBJECT "Re: Recovery Day Brief"`
- Extract plain-text body, strip quoted original message
- Feed reply text into Claude prompt as conversation context

#### Scope addition needed

None. Gmail App Passwords grant IMAP access without additional scopes. The existing `GMAIL_APP_PASSWORD` in `.env` is sufficient.

#### Alternative considered and rejected

| Option | Why Rejected |
|--------|-------------|
| Gmail REST API (`users.messages.list`) | Requires `gmail.readonly` OAuth scope (sensitive, needs Google verification for production). Adds auth complexity for a simple read operation. |
| Gmail REST API with `gmail.metadata` scope | Only returns headers, not message body. Insufficient for reading reply content. |
| Dedicated library (`simplegmail`, etc.) | Unnecessary abstraction over what `imaplib` does in 15 lines. Adds dependency for no benefit. |

---

## Feature 2: Fitbit Nutrition Data (Cronometer Integration)

### Decision: Use existing `python-fitbit` library's `foods_log()` method

**Confidence: HIGH**

**Recommendation: The existing `fitbit` 0.3.1 library already supports nutrition endpoints. No new dependencies needed.**

#### Critical finding: Cronometer -> Fitbit sync direction is correct

Cronometer syncs nutrition data TO Fitbit (not from). When a user logs food in Cronometer, the data appears in Fitbit's food log. The Fitbit Web API then exposes this data via the Get Food Log endpoint.

**Data flow:** Cronometer app -> Fitbit cloud -> Fitbit Web API -> our pipeline

#### Fitbit Nutrition API details

**Endpoint:** `GET https://api.fitbit.com/1/user/-/foods/log/date/{date}.json`

**Required OAuth scope:** `nutrition`

**Response includes:**
- Per-food entries: name, brand, calories, carbs, fat, protein, fiber, sodium, water
- Daily summary totals: calories, carbs, fat, protein, fiber, sodium, water
- Calorie goal (if set in Fitbit)

#### python-fitbit library support

The `fitbit` library (0.3.1) already has `foods_log()` method:

```python
client = get_fitbit_client()  # existing function in data_fetchers.py
food_data = client.foods_log(date=target_date)

# food_data["summary"] contains:
# {
#   "calories": 2100,
#   "carbs": 230.5,
#   "fat": 72.3,
#   "protein": 128.0,
#   "fiber": 28.0,
#   "sodium": 2100.0,
#   "water": 2500.0
# }
```

#### OAuth scope change required

The existing Fitbit OAuth token must include the `nutrition` scope. This means:

1. Add `nutrition` to the Fitbit OAuth scope list in `fitbit_setup.py`
2. User must re-authorize the Fitbit app to grant the new scope
3. Store new tokens via existing keychain mechanism

**This is a one-time setup step, not a code dependency.**

#### Stack additions

| Technology | Version | Purpose | Why |
|------------|---------|---------|-----|
| (none) | -- | -- | `fitbit` 0.3.1 already supports `foods_log()` |

**No new pip packages needed.**

#### Known issue (August 2025)

Fitbit changed the JSON response key from `loggedFood` to `logged_food` in user data responses. The `python-fitbit` library (0.3.1) may not handle this change. Verify response parsing works correctly and add defensive handling:

```python
# Handle both old and new key names
foods = food_data.get("foods", [])
for food in foods:
    entry = food.get("loggedFood") or food.get("logged_food", {})
```

**Confidence: MEDIUM** -- the key name change needs verification against live API response.

---

## Feature 3: Zone 2 Cardio Recommendations

### Decision: Pure logic, no new dependencies

**Confidence: HIGH**

**Recommendation: Implement heart rate zone calculation using the Karvonen (Heart Rate Reserve) method. No libraries needed.**

#### Why Karvonen over MAF or %MaxHR

| Method | Formula | Pros | Cons |
|--------|---------|------|------|
| **Karvonen (HRR)** | `RHR + (MaxHR - RHR) * 60-70%` | Accounts for fitness level via RHR; recommended by ACSM; correlates with VO2max percentages | Needs resting HR (we have it from Fitbit) |
| MAF 180 | `180 - age` | Simple, one number | Ignores fitness level; no range, just ceiling |
| %MaxHR | `MaxHR * 60-70%` | Simple | Doesn't account for resting HR; less accurate |

**Karvonen is the best fit because we already have resting HR from Fitbit data.** It produces personalized zones that reflect the user's actual fitness level. A fit user with low RHR gets appropriately different zones than a beginner.

#### Implementation

```python
def compute_zone2_hr_range(age: int, resting_hr: int) -> tuple[int, int]:
    """Compute Zone 2 HR range using Karvonen method.

    Zone 2 = 60-70% of Heart Rate Reserve (HRR).
    HRR = Max HR - Resting HR
    Target = Resting HR + (HRR * intensity)
    """
    max_hr = 220 - age  # Tanaka formula alternative: 208 - 0.7 * age
    hrr = max_hr - resting_hr
    zone2_low = round(resting_hr + hrr * 0.60)
    zone2_high = round(resting_hr + hrr * 0.70)
    return (zone2_low, zone2_high)
```

Data already available:
- `age` -- from `config.yaml` user profile
- `resting_hr` -- from Fitbit biometrics (fetched daily)

#### Stack additions

| Technology | Version | Purpose | Why |
|------------|---------|---------|-----|
| (none) | -- | -- | Pure arithmetic, no library needed |

**No new pip packages needed.**

---

## Summary: Total New Dependencies

**Zero new pip packages required for all three v2 features.**

| Feature | Approach | New Dependencies |
|---------|----------|-----------------|
| Email reply detection | `imaplib` + `email` (stdlib) | None |
| Fitbit nutrition data | `fitbit` library `foods_log()` (already installed) | None |
| Zone 2 cardio | Pure Python arithmetic | None |

The existing `requirements.txt` stays unchanged:

```
python-dotenv==1.1.0
pyyaml==6.0.3
requests==2.32.5
requests-oauthlib==2.0.0
fitbit==0.3.1
anthropic==0.84.0
google-api-python-client==2.192.0
google-auth-oauthlib==1.3.0
keyring==25.7.0
keyrings.cryptfile==1.3.9
pre-commit==4.5.1
```

---

## Configuration Changes Required

### .env additions

```bash
# No new keys needed -- GMAIL_APP_PASSWORD already exists for SMTP
# IMAP reuses the same credential
```

### config.yaml additions

```yaml
# Zone 2 cardio settings
zone2:
  enabled: true
  max_sessions_per_week: 2          # cap zone 2 recommendations
  duration_minutes: 30              # default session length
  hr_method: "karvonen"             # karvonen | maf | max_hr_pct
  intensity_low: 0.60               # lower bound of zone 2
  intensity_high: 0.70              # upper bound of zone 2

# Conversational reply settings
conversation:
  enabled: true
  check_window_hours: 24            # how far back to look for replies
  max_context_replies: 3            # max replies to include in prompt
```

### Fitbit OAuth scope addition

Add `nutrition` to the scope list in `fitbit_setup.py`. User must re-authorize once.

---

## What NOT to Add

| Temptation | Why Avoid |
|------------|-----------|
| `google-api-python-client` for Gmail read | Overkill; requires sensitive OAuth scope; IMAP with App Password is simpler and already authenticated |
| `beautifulsoup4` for email parsing | `email` stdlib handles MIME parsing; no HTML scraping needed for plain-text replies |
| `schedule` or `APScheduler` for reply polling | Reply check runs once per pipeline invocation (daily); no continuous polling needed |
| Heart rate zone calculation library | 5 lines of arithmetic; no library needed |
| Cronometer API direct integration | No public API; Fitbit is the data bridge and already synced |
| `pandas` for nutrition aggregation | Daily totals come pre-aggregated from Fitbit API summary |

---

## Integration Points with Existing Code

### Email replies -> `main.py` pipeline

Insert reply check between step 1 (Fitbit biometrics) and step 6 (build prompts). Feed reply text into `build_user_prompt()` as new parameter.

### Nutrition data -> `data_fetchers.py`

Add `fetch_nutrition()` function alongside existing `fetch_hrv()`, `fetch_sleep()`, etc. Called in `fetch_all_biometrics()` or as a separate step in `main.py`.

### Zone 2 logic -> `engine.py`

Add `compute_zone2_hr_range()` and zone 2 recommendation logic to `determine_today_plan()`. On rest days or non-lifting days, check if zone 2 session should be recommended based on weekly count and readiness.

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| Fitbit `loggedFood` vs `logged_food` key change breaks parsing | MEDIUM | LOW | Defensive parsing with both key names |
| Cronometer doesn't sync to Fitbit reliably | LOW | MEDIUM | Verify sync works; add "no nutrition data" fallback in prompt |
| Gmail App Password IMAP deprecated | LOW | LOW | Google supports App Passwords for IMAP as of 2025; would migrate to Gmail REST API only if forced |
| User re-authorization required for nutrition scope | CERTAIN | LOW | One-time setup; document clearly in setup guide |

---

## Sources

- [Gmail API Scopes](https://developers.google.com/workspace/gmail/api/auth/scopes) -- scope requirements for gmail.readonly vs gmail.modify
- [Gmail API users.messages.list](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list) -- REST alternative reference
- [Fitbit Get Food Log](https://dev.fitbit.com/build/reference/web-api/nutrition/get-food-log/) -- nutrition endpoint, scope, response format
- [python-fitbit API docs](https://python-fitbit.readthedocs.io/en/latest/) -- `foods_log()` method
- [python-fitbit source](https://github.com/orcasgit/python-fitbit/blob/master/fitbit/api.py) -- implementation reference
- [Cronometer Fitbit integration](https://support.cronometer.com/hc/en-us/articles/16959494055700-Fitbit) -- sync direction confirmation
- [Cronometer forums: food sync](https://forums.cronometer.com/discussion/1836/fitbit-integration-for-food-and-drink) -- confirms Cronometer exports food data to Fitbit
- [Zone 2 HR Calculator](https://www.heromovement.net/blog/zone2-calculator/) -- MAF, Karvonen, %MaxHR comparison
- [Zone 2 Training Guide 2026](https://runbikecalc.com/blog/zone-2-heart-rate-by-age-training-guide) -- zone 2 HR by age reference
- [Python imaplib docs](https://docs.python.org/3/library/imaplib.html) -- stdlib IMAP client
- [Google App Passwords + IMAP status](https://support.google.com/a/answer/14114704) -- confirms App Passwords work for IMAP in 2025
