# Architecture Patterns

**Domain:** Automated health data aggregation + AI recommendation + email delivery pipeline
**Researched:** 2026-03-04

---

## High-Level Pipeline Flow

```
[Cron 7AM CST]
      |
      v
  main.py (orchestrator)
      |
      +---> token_manager.py --- token_store.json
      |         |
      |         v
      +---> data_fetchers.py
      |       |-- fetch_google_fit()     --> {hrv, rhr, sleep_hours, sleep_score}
      |       |-- fetch_withings()       --> {weight_kg, fat_pct, muscle_kg}
      |       +-- fetch_workout_data()   --> {sessions, PRs, volume}
      |
      v
  engine.py
      |-- compute_readiness()       --> HRV status (green/yellow/red)
      |-- compute_rolling_averages() --> 7-day body comp trends
      |-- compute_overload_targets() --> per-exercise weight/rep targets
      +-- build_prompt()            --> structured Claude prompt string
      |
      v
  claude_client.py
      +-- call_claude()  --> recommendation text
      |
      v
  mailer.py
      +-- format_email() --> HTML email body
      +-- send_email()   --> Gmail API send
```

### Design Principle: Linear Pipeline, Not a DAG

This is a sequential pipeline. Do NOT over-engineer with task queues, DAGs, or workflow orchestrators. Simple `main.py` calling functions in order. Cron handles scheduling. That's the entire orchestration layer.

---

## Component Boundaries

| Component | Responsibility | External Dependencies |
|-----------|---------------|----------------------|
| `main.py` | Orchestration, error handling, logging setup | None |
| `config.py` | All configuration, credential paths, constants | `python-dotenv` |
| `token_manager.py` | OAuth token lifecycle for ALL providers | File system |
| `data_fetchers.py` | Raw data retrieval from 3 sources | Google APIs, Withings API |
| `engine.py` | Business logic: readiness, trends, overload, prompt | **None (pure logic)** |
| `claude_client.py` | Claude API interaction | Anthropic API |
| `mailer.py` | Email formatting and sending | Gmail API |

### Why Split `claude_client.py` from `engine.py`

`engine.py` should be **pure computation** with no network calls -- trivially testable. Claude API call is an I/O boundary.

### Why Add `token_manager.py`

OAuth token refresh is the single most failure-prone part. It deserves its own module with: read/write storage, refresh flow per provider, expiry checking before API calls, clear error messages.

---

## Data Flow Types

```python
@dataclass
class BiometricData:
    hrv_ms: float | None
    rhr_bpm: int | None
    sleep_hours: float | None
    sleep_score: int | None
    data_date: date
    is_fallback: bool = False

@dataclass
class BodyCompData:
    weight_kg: float | None
    fat_pct: float | None
    muscle_kg: float | None
    measurement_date: date
    is_fallback: bool = False

@dataclass
class WorkoutHistory:
    sessions: list[WorkoutSession]
    prs: dict[str, PR]
    weekly_volume: float
    last_session_type: str | None  # "A", "B", or "C"
```

---

## Error Handling Strategy: Degrade Gracefully, Never Silently Fail

```
Level 1: FATAL (no email sent)
  - Gmail API completely broken
  - Claude API key invalid
  - All three data sources fail simultaneously

Level 2: DEGRADED (email sent with warnings)
  - One or two data sources fail → use available data, note gaps
  - HRV missing → default to yellow readiness
  - Withings missing → use last known reading, flag as stale
  - Claude timeout → retry once, then send data-only email

Level 3: WARNING (email sent normally, logged)
  - Token refreshed successfully
  - Data older than expected but within tolerance
```

**Key pattern:** Each fetcher wrapped in try/except, returns `None` on failure instead of crashing. Pipeline sends degraded brief rather than no brief.

---

## Configuration Architecture

```
.env                  # Secrets (NEVER committed): API keys, client secrets
config.py             # Non-secret configuration: URLs, thresholds, model name
token_store.json      # Auto-managed OAuth tokens (NEVER committed)
program.json          # Training program definition (A/B/C sessions)
```

---

## Session Rotation Tracking

**Derive from workout history (recommended)** rather than storing state in a file:
- Parse last session from workout data
- Map exercise list to session type (A, B, or C)
- Next session = rotate forward

This avoids state synchronization bugs.

---

## Testability

- `engine.py` has **zero I/O imports** -- test with hardcoded inputs, no mocks needed
- `data_fetchers.py` -- mock external APIs with sample responses in `tests/fixtures/`
- `main.py --dry-run` -- fetches real data, prints email to stdout instead of sending

---

## Suggested Build Order

```
Phase 1: Foundation (no external APIs needed)
  config.py, engine.py, tests/

Phase 2: Data Layer (requires API credentials)
  token_manager.py, data_fetchers.py, tests/fixtures/

Phase 3: AI + Delivery
  claude_client.py, mailer.py, main.py

Phase 4: Hardening
  Error handling, logging, --dry-run mode, cron setup
```

---

## File Structure (Revised from CLAUDE.md)

```
fitness-brief/
├── .env                    # Secrets (not committed)
├── .gitignore
├── config.py               # Configuration dataclass
├── token_manager.py        # OAuth token lifecycle (NEW)
├── data_fetchers.py        # Google Fit, Withings, workout data
├── engine.py               # Pure logic: readiness, overload, prompt builder
├── claude_client.py        # Claude API calls (SPLIT from engine.py)
├── mailer.py               # Gmail API email formatting + sending
├── main.py                 # Orchestrator (cron entry point)
├── program.json            # Training program definition (NEW)
├── token_store.json        # Auto-generated (not committed)
├── requirements.txt
├── tests/
│   ├── test_engine.py
│   ├── test_fetchers.py
│   └── fixtures/
└── setup_guide.md
```

Changes from CLAUDE.md:
- **Added `token_manager.py`**: Token refresh is complex enough for its own module
- **Added `claude_client.py`**: Separates I/O from pure logic
- **Added `program.json`**: Externalizes training program from code
- **Added `tests/`**: Testability from day one
