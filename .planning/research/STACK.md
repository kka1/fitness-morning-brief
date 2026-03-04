# Technology Stack

**Project:** Fitness Morning Brief
**Researched:** 2026-03-04

---

## CRITICAL FINDING: Google Health Connect Has No REST API

**Confidence: HIGH**

The CLAUDE.md references a "Google Health Connect REST API" -- this does not exist. Health Connect is an **on-device Android API only**. There is no cloud REST endpoint callable from a Python server script.

**What Health Connect actually is:**
- An Android Jetpack library for on-device health data storage
- Apps read/write data locally on the Android device
- There is no `googleapis.com/health` REST API for Health Connect data

**Recommended approach:**
1. **Use Google Fit REST API** (`fitness.googleapis.com`) -- Pixel Watch syncs data to Google Fit cloud, which has a proper REST API
2. Verify Google Fit REST API still works in March 2026 (deprecation timeline has shifted multiple times)
3. **Fallback:** On-device bridge via Tasker/Android app that reads Health Connect and pushes to Google Sheets/Firebase

**This is the single biggest technical risk in the project.**

---

## Recommended Stack

### Runtime & Language

| Technology | Version | Purpose | Why | Confidence |
|------------|---------|---------|-----|------------|
| Python | 3.11+ | Core language | Best library support for all target APIs, strong CSV/data handling | HIGH |
| venv | (stdlib) | Virtual environment | No need for poetry/conda for a single-user pipeline | HIGH |

### Claude API

| Technology | Version | Purpose | Why | Confidence |
|------------|---------|---------|-----|------------|
| `anthropic` | >=0.39.0 | Claude API client | Official SDK, typed, handles retries and rate limiting | MEDIUM (version may be higher now) |

Model: `claude-sonnet-4-20250514` as specified. Sonnet is the right cost/quality tradeoff for a 1000-token daily brief.

### Health/Biometric Data APIs

| Technology | Version | Purpose | Why | Confidence |
|------------|---------|---------|-----|------------|
| `google-api-python-client` | >=2.100.0 | Google Fit REST API (HRV, sleep, HR) | Only way to get Pixel Watch biometrics from a server-side script | MEDIUM |
| `google-auth-oauthlib` | >=1.2.0 | Google OAuth 2.0 flow | Handles consent, token refresh for Google APIs | MEDIUM |
| `google-auth` | >=2.23.0 | Google credential management | Token persistence, refresh logic | MEDIUM |
| `requests` | >=2.31.0 | Withings API calls | Simple REST -- no need for a Withings-specific library | HIGH |

**Google Fit API scopes** (different from CLAUDE.md):
- `fitness.heart_rate.read`
- `fitness.sleep.read`
- `fitness.body.read`

**Withings API:** CLAUDE.md details are correct (measure types 1, 6, 76, 88). Use raw `requests` -- community libraries add dependency for 2 REST calls.

### Workout Data

| Technology | Version | Purpose | Why | Confidence |
|------------|---------|---------|-----|------------|
| `pandas` | >=2.1.0 | CSV parsing and workout data analysis | Rolling averages, groupby for sessions, PR calculations | HIGH |

### Email Delivery

| Technology | Version | Purpose | Why | Confidence |
|------------|---------|---------|-----|------------|
| `google-api-python-client` | (same) | Gmail API | Already using for Google Fit; reuse for email | HIGH |

**Why NOT SMTP:** Gmail's SMTP requires app passwords, which Google has been restricting. Gmail API with OAuth is the supported path.

**Note on Gmail OAuth:** Apps in "testing" mode have 7-day token expiry for sensitive scopes like `gmail.send`. Consider SMTP with App Password as alternative if verification is too burdensome.

### Data Persistence

| Technology | Version | Purpose | Why | Confidence |
|------------|---------|---------|-----|------------|
| SQLite | (stdlib) | Workout history, biometric history, rolling averages | Zero-config, handles relational queries (last 3 sessions, PRs, weekly volume) | HIGH |
| JSON files | (stdlib) | Token storage (OAuth tokens) | Simple, matches CLAUDE.md spec | HIGH |

### Scheduling

| Technology | Purpose | Why | Confidence |
|------------|---------|-----|------------|
| cron / systemd timer | Daily 7 AM CST trigger | Single daily job, zero framework needed | HIGH |

**DST warning:** `0 13 * * *` (UTC) = 7 AM CST but 8 AM CDT during summer. Use systemd timer with `America/Chicago` timezone or `launchd` on macOS.

### Configuration & Secrets

| Technology | Version | Purpose | Why | Confidence |
|------------|---------|---------|-----|------------|
| `python-dotenv` | >=1.0.0 | Environment variable loading | Keep credentials out of code, gitignored | HIGH |
| `logging` | (stdlib) | Structured logging | Pipeline runs unattended; must know why failures happen | HIGH |

**Do NOT put credentials in `config.py`** as CLAUDE.md suggests. Use `.env` + `python-dotenv`.

---

## Workout Tracker Alternatives to Strong

### Option 1: Hevy (RECOMMENDED)

**Confidence: MEDIUM** (verify API availability)

| Attribute | Details |
|-----------|---------|
| API | Hevy launched a public API (v1) -- REST-based |
| Auth | API key (simpler than OAuth) |
| Data | Exercises, sets, reps, weight, workout history |
| Export | Also supports CSV export as fallback |
| App quality | Popular Strong alternative, similar UX |

**Risk:** API terms could change. Build with abstraction layer so you can swap back to CSV.

### Option 2: Stick with Strong + CSV Automation (FALLBACK)

**Confidence: HIGH** (definitely works)

- Strong CSV → Google Drive folder → Python polls via Drive API
- Semi-automate with Tasker on Android
- Drawback: Manual step, data freshness depends on user action

### Recommendation

**Try Hevy first.** Build the data layer as an abstraction:

```python
class WorkoutSource(ABC):
    def get_recent_sessions(self, n: int) -> list[Session]: ...
    def get_exercise_prs(self) -> dict[str, PR]: ...

class HevySource(WorkoutSource): ...      # API-based
class StrongCSVSource(WorkoutSource): ...  # CSV fallback
```

---

## Alternatives Considered

| Category | Recommended | Alternative | Why Not |
|----------|-------------|-------------|---------|
| Language | Python 3.11+ | Node.js | Python has better library support for all target APIs |
| Claude SDK | `anthropic` official | Raw `requests` | SDK handles retries, rate limits, typed responses |
| Biometrics | Google Fit REST API | Health Connect on-device | HC has no REST API |
| Withings | Raw `requests` | `withings-api` PyPI | Community lib overkill for 2 REST calls |
| Storage | SQLite | PostgreSQL / flat files | Postgres overkill; flat files insufficient |
| Email | Gmail API | SMTP / SendGrid | Gmail API already in OAuth; SMTP restricted |
| Scheduler | cron / systemd | APScheduler / Celery | Massive overkill for 1 daily job |

---

## Installation

```bash
python3 -m venv venv && source venv/bin/activate
pip install anthropic google-api-python-client google-auth-oauthlib google-auth-httplib2 python-dotenv pandas
pip install ruff pytest  # dev tools
```

---

## Gaps Requiring Live Verification

1. **Google Fit REST API deprecation status** as of March 2026
2. **Hevy API** availability, pricing, endpoints
3. **Whether Google shipped a Health Connect cloud API** since May 2025
4. **Current PyPI versions** of all packages
