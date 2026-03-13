# Architecture Patterns -- v2 Integration

**Domain:** Conversational email replies, nutrition coaching, zone 2 cardio for existing fitness pipeline
**Researched:** 2026-03-13
**Focus:** How new v2 features integrate with the existing one-shot pipeline architecture

---

## Current Architecture (Baseline)

```
[launchd 8:30 AM CST] --> main.py --brief --email
                              |
    +-----------+-------------+-------------+-----------+
    |           |             |             |           |
    v           v             v             v           v
 config.py  data_fetchers  drive_fetcher  workout_    token_
            (Fitbit bio,   (Drive->CSV)   fetchers   manager
             Withings)                    (Strong/    (keychain)
                                          Hevy)
    |           |             |             |
    +-----+-----+-------------+-------------+
          |
          v
      engine.py
        compute_readiness() --> ReadinessResult
        determine_today_plan() --> SessionPlan
        build_system_prompt() --> str
        build_user_prompt() --> str
        generate_brief() --> BriefResult (Claude + validation + fallback)
          |
          v
      mailer.py
        format_brief_html() --> HTML
        send_brief_smtp() --> Gmail SMTP
```

**Key observation:** The pipeline is stateless and one-shot. It runs, fetches, computes, sends, exits. There is no daemon, no inbox watcher, no persistent process. The WorkoutStore (SQLite) is the only state that persists across runs.

---

## v2 Feature Integration Map

### Feature 1: Reply Detection and Conversational Replies

**The hardest integration problem.** The current pipeline is fire-and-forget. Reply detection requires either:

#### Option A: Scheduled IMAP Polling (RECOMMENDED)

A second launchd job that runs every 5 minutes, checks Gmail inbox via IMAP for replies to the morning brief, and triggers a re-run of the pipeline.

```
[launchd every 5 min] --> reply_watcher.py
                              |
                              v
                         IMAP connect (Gmail)
                         Search for replies to today's brief
                              |
                      +-------+-------+
                      |               |
                   no reply       reply found
                      |               |
                    exit         parse intent
                                      |
                              +-------+-------+
                              |               |
                          "resend"       free-text
                              |               |
                     re-run pipeline    build follow-up
                     (main.py --brief   prompt with
                      --email)          conversation
                                        context
```

**Why IMAP polling, not IMAP IDLE:**
- IDLE requires a persistent connection (daemon). The existing architecture is scheduled jobs, not daemons.
- IDLE adds complexity: connection management, reconnection logic, crash recovery.
- 5-minute polling meets the <5 min reply latency target from PROJECT.md.
- Gmail App Password already works for SMTP sending -- same credential works for IMAP reading.
- launchd handles crash recovery, logging, and scheduling for free.

**Why not Gmail API:**
- Gmail API requires OAuth scopes (`gmail.readonly` or `gmail.modify`) and token management.
- IMAP with App Password is simpler -- no additional OAuth flow, no token refresh.
- The project already uses Gmail App Password for SMTP. IMAP reuses the same credential.

#### Threading/Reply Identification Strategy

**Method: Message-ID + In-Reply-To headers**

When `mailer.py` sends the morning brief, it should:
1. Generate and record a `Message-ID` header for the outgoing email.
2. Store this Message-ID in SQLite (new table: `brief_messages`).
3. When `reply_watcher.py` checks IMAP, it searches for messages whose `In-Reply-To` header matches today's brief Message-ID.

```sql
-- New table in workout_data.db
CREATE TABLE brief_messages (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,           -- YYYY-MM-DD
    message_id TEXT NOT NULL,     -- RFC 2822 Message-ID
    thread_id TEXT,               -- Gmail thread ID if available
    sent_at TEXT NOT NULL,        -- ISO timestamp
    reply_processed INTEGER DEFAULT 0
);
```

**Alternative considered: Subject line matching.** Fragile -- users edit subjects. Message-ID is the correct RFC-compliant approach.

#### Reply Intent Classification

Two modes per PROJECT.md:

| Reply Content | Intent | Action |
|--------------|--------|--------|
| "resend" (exact keyword) | Re-pull all data, regenerate brief | Run full pipeline: `main.py --brief --email` |
| Free text (anything else) | Adjustment request | Build a follow-up Claude prompt with (a) original brief context, (b) user's reply text, (c) current data |

For free-text replies, the follow-up prompt structure:

```
System: [same system prompt as morning brief]

User: Here is the morning brief I sent earlier today:
---
{original_brief_text}
---

The user replied with:
---
{user_reply_text}
---

Generate an updated brief incorporating their feedback.
Maintain the same 5-section format.
```

**This means `reply_watcher.py` needs access to the original brief text.** Store it in SQLite alongside the Message-ID.

```sql
ALTER TABLE brief_messages ADD COLUMN brief_text TEXT;
ALTER TABLE brief_messages ADD COLUMN brief_html TEXT;
```

#### New Component: `reply_watcher.py`

```
reply_watcher.py
    |
    +-- connect_imap() --> imaplib.IMAP4_SSL("imap.gmail.com")
    +-- find_replies(today_message_id) --> list[email.message.Message]
    +-- classify_intent(reply_text) --> "resend" | "followup"
    +-- handle_resend() --> subprocess.run(["python", "main.py", "--brief", "--email"])
    +-- handle_followup(original_brief, reply_text) --> call Claude, send email
```

**Dependencies:**
- `imaplib` (stdlib) -- no new pip packages
- `config.py` -- for EMAIL_ADDRESS, GMAIL_APP_PASSWORD
- `workout_store.py` -- for brief_messages table
- `engine.py` -- for build_system_prompt, call_claude
- `mailer.py` -- for format_brief_html, send_brief_smtp

#### Integration Points with Existing Code

| Existing File | Change Needed | Type |
|--------------|--------------|------|
| `mailer.py` | Add Message-ID header to outgoing email; return Message-ID | MODIFY |
| `workout_store.py` | Add `brief_messages` table, store/query methods | MODIFY |
| `main.py` | After sending email, store Message-ID + brief text in SQLite | MODIFY |
| `config.py` | No change -- GMAIL_APP_PASSWORD already exists | NONE |
| `reply_watcher.py` | New module: IMAP connect, reply search, intent classification | NEW |

#### launchd Configuration

```xml
<!-- com.fitness-brief.reply-watcher.plist -->
<key>StartInterval</key>
<integer>300</integer>  <!-- 5 minutes -->
<key>ProgramArguments</key>
<array>
    <string>/path/to/python3</string>
    <string>/path/to/reply_watcher.py</string>
</array>
```

---

### Feature 2: Nutrition Data (Fitbit Food Logging API)

**Simpler integration.** This is a new data fetcher that feeds into the existing prompt.

Per PROJECT.md: Cronometer syncs to Fitbit. So macros are available via the Fitbit Web API food logging endpoint.

#### Data Flow

```
Cronometer app --> Fitbit sync --> Fitbit Food API
                                       |
                                       v
                              data_fetchers.py
                              fetch_nutrition(yesterday)
                                       |
                                       v
                              NutritionData dataclass
                              {calories, protein_g, carbs_g,
                               fat_g, fiber_g, date}
                                       |
                                       v
                              engine.py
                              analyze_nutrition() --> NutritionAnalysis
                              {vs_targets, training_day_adjustment}
                                       |
                                       v
                              build_user_prompt()
                              (new NUTRITION section in prompt)
                                       |
                                       v
                              Claude generates macro coaching
                                       |
                                       v
                              mailer.py
                              (new Nutrition card in HTML)
```

#### New Dataclass

```python
@dataclass(frozen=True)
class NutritionData:
    date: date
    calories: int | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None
    fiber_g: float | None = None
    is_stale: bool = False

    @property
    def has_any_data(self) -> bool:
        return self.protein_g is not None or self.calories is not None
```

#### Fitbit Food API Integration

The Fitbit Web API has a food logging endpoint:
```
GET https://api.fitbit.com/1/user/-/foods/log/date/{date}.json
```

This returns daily totals if the user logs food (or syncs from Cronometer). The existing `get_fitbit_client()` in `data_fetchers.py` already handles auth -- add a new `fetch_nutrition()` function alongside the existing biometric fetchers.

#### Integration Points

| Existing File | Change Needed | Type |
|--------------|--------------|------|
| `data_fetchers.py` | Add `NutritionData` dataclass, `fetch_nutrition()` function | MODIFY |
| `engine.py` | Add `analyze_nutrition()`, add NUTRITION section to `build_user_prompt()` | MODIFY |
| `engine.py` | Update `build_system_prompt()` with macro coaching philosophy | MODIFY |
| `main.py` | Add step between biometrics and readiness: fetch nutrition | MODIFY |
| `mailer.py` | Add Nutrition card to HTML template, add nutrition gauges | MODIFY |
| `config.py` | Add nutrition config: macro targets, floors | MODIFY |
| `config.example.yaml` | Add nutrition section with example macro targets | MODIFY |

#### config.yaml Addition

```yaml
nutrition:
  protein_floor_g: 120       # Minimum daily protein
  fiber_floor_g: 25          # Minimum daily fiber
  # Calorie/carb/fat targets are dynamic (Claude sets based on training day)
  enabled: true              # Toggle nutrition features
```

#### FetchResult Pattern

Follows existing degradation pattern:
```python
# In main.py
nutrition_data, retries, err = retry_fetch(
    lambda: fetch_nutrition(yesterday), "Nutrition"
)
if err:
    nutrition_result = FetchResult(SourceStatus.FAILED, None, _classify_error(err))
else:
    nutrition_result = FetchResult(SourceStatus.OK, nutrition_data)
```

---

### Feature 3: Zone 2 Cardio Recommendations

**Purely engine logic.** No new external APIs. Uses existing biometric data (HR zones, readiness) to determine cardio recommendations.

#### Decision Logic

```
determine_today_plan() currently returns:
  - Workout day (SessionPlan with exercises)
  - Rest day (SessionPlan with rest suggestion)

NEW: Rest day can now include a cardio recommendation:
  - Rest day + green/yellow readiness + <2 cardio sessions this week
    --> Recommend zone 2 cardio
  - Rest day + red readiness
    --> Rest only (no cardio)
  - Rest day + already did 2 cardio sessions this week
    --> Rest only (cap reached)
```

#### Zone 2 Calculation

Using the Karvonen method (per user's Fitbit data providing resting HR):

```python
def compute_zone2_range(age: int, resting_hr: int) -> tuple[int, int]:
    """Compute zone 2 HR range using Karvonen formula.

    Zone 2 = 60-70% of heart rate reserve + resting HR.
    """
    max_hr = 220 - age  # Simple formula; Tanaka (208 - 0.7*age) is alternative
    hr_reserve = max_hr - resting_hr
    low = int(resting_hr + hr_reserve * 0.60)
    high = int(resting_hr + hr_reserve * 0.70)
    return (low, high)
```

#### Cardio Session Plan

```python
@dataclass(frozen=True)
class CardioRecommendation:
    recommended: bool
    modality_options: tuple[str, ...]  # ("treadmill jog", "walking pad + weighted vest", "outdoor run")
    duration_minutes: int              # Scaled by readiness: green=40, yellow=30
    zone2_hr_low: int
    zone2_hr_high: int
    reasoning: str
    weekly_cardio_count: int           # How many done this week already
    weekly_cardio_cap: int = 2
```

#### Modality Selection

Per PROJECT.md, available modalities: treadmill, walking pad + weighted vest, outdoor run, elliptical, stairmaster (no bike, no rowing).

Store in config.yaml:
```yaml
cardio:
  enabled: true
  weekly_cap: 2
  max_duration_minutes: 45
  modalities:
    - "treadmill jog"
    - "walking pad + weighted vest"
    - "outdoor run"
    - "elliptical"
    - "stairmaster"
  duration_by_readiness:
    green: 40
    yellow: 30
    red: 0   # no cardio on red days
```

#### Cardio Tracking

Need to track cardio sessions to enforce the weekly cap. Two options:

**Option A: Derive from Fitbit activity data.** Fitbit HR zone minutes already exist in `BiometricData` (`hr_zone_fat_burn_min`, `hr_zone_cardio_min`). If yesterday had >20 min in fat burn zone, count it as a cardio session.

**Option B: Track in SQLite.** Add a `cardio_sessions` table. When the brief recommends cardio, log it. Problem: we don't know if the user actually did it.

**Recommendation: Option A (derive from Fitbit).** The data is already there. Check the last 7 days of Fitbit data for days with significant cardio zone minutes. This avoids the "did they actually do it?" problem.

```sql
-- Already in biometrics table via store_biometrics()
-- Just need a query: count days in last 7 with hr_zone_fat_burn_min > 20
```

#### Integration Points

| Existing File | Change Needed | Type |
|--------------|--------------|------|
| `engine.py` | Add `compute_zone2_range()`, `CardioRecommendation`, modify `determine_today_plan()` to include cardio on rest days | MODIFY |
| `engine.py` | Update `build_user_prompt()` with CARDIO section | MODIFY |
| `engine.py` | Update `build_system_prompt()` with cardio coaching rules | MODIFY |
| `workout_store.py` | Add query for weekly cardio session count from biometrics | MODIFY |
| `main.py` | Pass resting_hr and cardio history to `determine_today_plan()` | MODIFY |
| `mailer.py` | Add Cardio card to HTML template (or merge with Session card on rest days) | MODIFY |
| `config.py` | Load cardio config from config.yaml | MODIFY |
| `config.example.yaml` | Add cardio section | MODIFY |
| `data_fetchers.py` | No change -- HR zone data already fetched | NONE |

---

### Feature 4: Sauna Recommendations

**Trivial integration.** No new data sources, no new components. Just prompt and display logic.

Add sauna as an optional recommendation on rest days or post-cardio days. Include in `determine_today_plan()` logic and system prompt.

```python
# In SessionPlan or CardioRecommendation
sauna_recommended: bool = False
sauna_reasoning: str = ""
```

Rules:
- Suggest sauna on rest days with green/yellow readiness
- Suggest post-workout sauna after cardio sessions
- Never suggest on red readiness days (heat stress + low recovery = bad)
- Config toggle: `sauna.enabled: true` in config.yaml

| Existing File | Change Needed | Type |
|--------------|--------------|------|
| `engine.py` | Add sauna logic to rest day / cardio recommendation | MODIFY |
| `config.example.yaml` | Add sauna section | MODIFY |
| `config.py` | Load sauna config | MODIFY |

---

## Component Dependency Map (v2)

```
                    config.py (loads .env + config.yaml)
                        |
        +---------------+---------------+
        |               |               |
        v               v               v
  data_fetchers.py  drive_fetcher.py  workout_fetchers.py
  (Fitbit bio +     (Drive CSV)       (Strong/Hevy)
   Withings +
   NEW: nutrition)
        |               |               |
        +-------+-------+-------+-------+
                |
                v
          workout_store.py (SQLite)
          (workouts, biometrics,
           NEW: brief_messages)
                |
                v
           engine.py
           (readiness, session plan,
            NEW: nutrition analysis,
            NEW: zone 2 cardio,
            NEW: sauna logic,
            prompt building)
                |
                v
           mailer.py
           (HTML formatting, SMTP send,
            NEW: nutrition card,
            NEW: cardio card,
            NEW: Message-ID tracking)
                |
                v
            main.py (orchestrator)
                |
                v
      NEW: reply_watcher.py
           (IMAP polling, intent
            classification, re-trigger)
```

---

## Prompt Token Budget

Current `max_tokens: 1000` will be tight with nutrition + cardio sections added. The brief currently has 5 sections. Adding nutrition and cardio context to the user prompt (input) is fine -- that's not token-limited. But the output needs room for:

1. Readiness (existing)
2. Today's Session OR Cardio recommendation (existing, extended)
3. Daily Targets with macros (existing, extended with yesterday's intake analysis)
4. Body Recomp Pulse (existing)
5. Coaching Note (existing)

**Recommendation:** Increase `max_tokens` to 1200-1500 for v2. The current 1000 token limit was set for v1's simpler output. Test with 1200 first.

---

## Suggested Build Order

**Priority: Nutrition first, then cardio, then replies.** Rationale:

1. **Nutrition data fetcher + analysis** -- Simplest integration. Follows existing FetchResult pattern exactly. No new scheduling, no new daemon. Adds immediate coaching value.

2. **Zone 2 cardio logic** -- Pure engine logic. No new external APIs. Builds on existing readiness scoring. Quick to implement once nutrition is done (both modify the same files).

3. **Sauna recommendations** -- Trivial addition once cardio logic exists. Same integration points.

4. **Reply detection** -- Most complex. Requires new module, new launchd job, new SQLite table, IMAP integration. Also the most likely to surface edge cases (email threading quirks, intent misclassification). Build last so the pipeline it triggers is already v2-complete.

```
Phase 1: Nutrition Integration
  - data_fetchers.py: NutritionData + fetch_nutrition()
  - engine.py: analyze_nutrition(), prompt additions
  - main.py: nutrition fetch step
  - mailer.py: nutrition display
  - config: nutrition targets

Phase 2: Zone 2 Cardio + Sauna
  - engine.py: compute_zone2_range(), CardioRecommendation
  - engine.py: modify determine_today_plan() for cardio days
  - workout_store.py: weekly cardio count query
  - main.py: pass cardio data
  - mailer.py: cardio card
  - config: cardio + sauna settings

Phase 3: Conversational Replies
  - mailer.py: Message-ID tracking
  - workout_store.py: brief_messages table
  - main.py: store brief after send
  - reply_watcher.py: new module
  - launchd: new scheduled job
  - Increase max_tokens for richer responses
```

---

## Anti-Patterns to Avoid

### Anti-Pattern: Persistent Daemon for Reply Watching

**What:** Running a long-lived Python process with IMAP IDLE to watch for replies in real-time.

**Why bad:** The entire project uses scheduled jobs (launchd). Adding a daemon introduces: process management, crash recovery, memory leaks, connection timeouts (Gmail drops IDLE connections after ~29 min). It's a fundamentally different operational model.

**Instead:** Use a second launchd job running every 5 minutes. Same operational model as the main pipeline. launchd handles restart-on-crash, logging, and scheduling.

### Anti-Pattern: Gmail API for Reply Reading

**What:** Adding `gmail.readonly` OAuth scope and using Gmail API to read replies.

**Why bad:** Requires new OAuth consent screen, new token management, additional API quota. The project already uses Gmail App Password for SMTP -- IMAP uses the same credential with zero additional setup.

**Instead:** Use `imaplib` (stdlib) with the existing GMAIL_APP_PASSWORD. No new dependencies, no new auth flow.

### Anti-Pattern: Overloading engine.py with I/O

**What:** Adding IMAP reading or API calls directly into engine.py.

**Why bad:** engine.py is currently pure computation (no network calls). This is its most valuable property -- it's trivially testable without mocks.

**Instead:** Keep I/O in fetchers and the new reply_watcher.py. Engine stays pure.

### Anti-Pattern: Storing Nutrition Targets in Code

**What:** Hardcoding protein/fiber floors in engine.py or the system prompt.

**Why bad:** Already hardcoded in the current system prompt ("protein 120-130g"). This makes it impossible to adjust without code changes. For v2, macro targets should come from config.yaml so the user can customize.

**Instead:** Load from `config.yaml` nutrition section. System prompt references config values dynamically.

### Anti-Pattern: Separate SQLite Database for v2 Features

**What:** Creating a new database file for brief_messages, nutrition history, etc.

**Why bad:** The project already has `workout_data.db` via WorkoutStore. Multiple databases create backup complexity and migration headaches.

**Instead:** Add new tables to the existing database. WorkoutStore already handles schema migration via `_ensure_schema()`.

---

## Sources

- [Gmail API Threads documentation](https://developers.google.com/gmail/api/guides/threads) -- threading model for reply detection
- [Python imaplib documentation](https://docs.python.org/3/library/imaplib.html) -- stdlib IMAP client
- [imap_tools library](https://github.com/ikvk/imap_tools) -- higher-level IMAP wrapper (optional)
- [IMAP IDLE for Gmail monitoring](https://community.latenode.com/t/setting-up-real-time-email-monitoring-with-python-imaplib-and-idle-command-for-gmail/30611) -- IDLE connection management considerations
- [Zone 2 Heart Rate Training Guide](https://runbikecalc.com/blog/zone-2-heart-rate-by-age-training-guide) -- Karvonen formula and zone calculations
- [Cleveland Clinic Zone 2 Cardio](https://health.clevelandclinic.org/zone-2-cardio) -- zone 2 definition (60-70% max HR)
- [Fitbit Food Logging API](https://dev.fitbit.com/build/reference/web-api/food-logging/) -- nutrition data endpoint (Cronometer syncs here)

**Confidence:** HIGH for integration points and data flow (based on direct codebase analysis). MEDIUM for Fitbit food API specifics (training data + web search, not verified via Context7). HIGH for IMAP approach (stdlib, well-documented).
