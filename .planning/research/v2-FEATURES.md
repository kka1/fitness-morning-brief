# Feature Landscape: v2 Milestone

**Domain:** Fitness morning brief pipeline -- conversational email, nutrition coaching, zone 2 cardio
**Researched:** 2026-03-13
**Confidence:** MEDIUM (verified against official APIs and domain knowledge; some implementation details need validation during build)

---

## 1. Conversational Email Replies

### Table Stakes

| Feature | Why Expected | Complexity | Dependencies | Notes |
|---------|-------------|------------|--------------|-------|
| "Resend" keyword triggers full pipeline re-run | Core use case -- user wakes up, data was stale or wants fresh read after morning weigh-in | Low | Gmail inbox reading (new capability) | Exact string match, no NLP needed |
| Free-text reply interpreted by Claude | User says "swap squats for leg press today" or "make it a light day" -- Claude interprets and regenerates | Medium | Claude API (existing), Gmail inbox reading (new) | Send original brief + user reply as context to Claude |
| Response is a new standalone email (not thread reply) | Gmail threads get messy; each brief should be self-contained with full HTML formatting | Low | mailer.py (existing SMTP sender) | New subject line with "Updated" prefix |
| Rate limiting on replies | Prevent infinite loops or accidental spam -- max 3 re-sends per day | Low | None | Simple counter in SQLite or memory |
| Reply detection within time window | Only process replies to today's brief, ignore old threads | Low | Gmail message metadata | Check In-Reply-To header or thread ID + date filter |

### Differentiators

| Feature | Value Proposition | Complexity | Dependencies | Notes |
|---------|------------------|------------|--------------|-------|
| Structured command vocabulary | "lighter", "heavier", "skip [exercise]", "add cardio" as recognized commands beyond just "resend" | Medium | Claude prompt engineering | Claude interprets these naturally; document supported commands in email footer |
| Confirmation of what changed | Response email highlights "Based on your request, I changed X, Y, Z" | Low | Claude prompt engineering | Add instruction to Claude to summarize changes |
| Preserve original data, change only recommendation | Re-send uses same biometric data but different coaching interpretation | Low | Cache today's data in SQLite (partially exists) | Avoids re-fetching APIs on every reply |

### Anti-Features

| Anti-Feature | Why Avoid | What to Do Instead |
|-------------|-----------|-------------------|
| Thread-based conversation (multi-turn back and forth) | Email is a terrible chat interface; complexity explodes with conversation state management | Each reply produces one fresh standalone brief. No conversation memory beyond the single exchange |
| Always-on email watching daemon | Requires a long-running process, adds ops burden, failure modes multiply | Poll on a schedule (every 5 min via cron) or use IMAP IDLE in a lightweight watcher |
| Gmail API Pub/Sub push notifications | Requires Google Cloud Pub/Sub topic, IAM permissions, a webhook endpoint (Cloud Function or server), watch renewal every 7 days. Massively over-engineered for single-user personal tool | Use IMAP polling via cron (every 2-5 min) -- zero new infrastructure |
| Processing replies to any email | Security risk and complexity -- could process unrelated emails | Only process replies to emails sent by the pipeline (match Message-ID or subject pattern) |
| Voice/attachment processing | Way out of scope | Text-only replies |

### Implementation Approach: IMAP Polling vs. IMAP IDLE vs. Gmail API Pub/Sub

**Recommendation: IMAP polling via cron (every 2-5 minutes)**

| Approach | Latency | Complexity | Infrastructure | Recommendation |
|----------|---------|------------|----------------|----------------|
| IMAP polling (cron) | 2-5 min avg | Very Low | Existing cron | **Use this** -- simplest, good enough for single user |
| IMAP IDLE | Near-instant | Medium | Long-running process, reconnection logic, supervisor | Overkill for 0-3 replies/day |
| Gmail API Pub/Sub | Near-instant | High | GCP Pub/Sub topic, Cloud Function/webhook, IAM config, 7-day watch renewal | Wildly over-engineered for personal tool |

**Rationale:** The user sends maybe 0-1 replies per day. A 2-5 minute detection delay is imperceptible. IMAP polling is a cron one-liner with zero new infrastructure. The pipeline already runs via cron/launchd. Gmail App Password already exists for SMTP sending -- the same credential works for IMAP reading.

### Reply Processing Flow

```
cron (every 2-5 min, 7 AM - 9 PM only)
  -> check_replies.py
     -> IMAP login (Gmail App Password -- already have this)
     -> Search INBOX for replies to today's brief
       (Subject contains "Re:" + today's date, or In-Reply-To matches sent Message-ID)
     -> If no replies: exit (most runs)
     -> If "resend" (case-insensitive): re-run full pipeline with fresh data
     -> If free text: call Claude with [original brief context + user request] -> generate adjusted brief
     -> Send new email (standalone, not threaded, subject prefixed "Updated:")
     -> Mark original reply as read / apply "Processed" label
     -> Enforce rate limit (max 3/day, tracked in SQLite)
```

### Critical Dependency

The existing project uses Gmail SMTP with App Password for sending. IMAP reading also works with App Password -- no new auth flow needed. This is the key insight that makes this feature low-complexity.

---

## 2. Nutrition Coaching (Daily Macro Tracking)

### Table Stakes

| Feature | Why Expected | Complexity | Dependencies | Notes |
|---------|-------------|------------|--------------|-------|
| Pull yesterday's macros from Fitbit API | Foundation of nutrition coaching -- need actual intake data | Medium | Fitbit API nutrition scope (**NEW -- requires re-auth**), Cronometer sync to Fitbit | Endpoint: `GET /1/user/-/foods/log/date/{date}.json` |
| Display macro totals in brief | User needs to see what they ate vs. targets | Low | Fitbit nutrition data fetch (above) | Add to Daily Targets card or new Nutrition card |
| Training vs rest day target adjustment | Macro needs differ: higher carbs on training days, moderate on rest | Low | Session plan (existing -- knows if today is workout or rest) | Claude already generates targets; now with real data to compare against |
| Protein floor enforcement (100-120g) | Body recomp requires adequate protein; never recommend below floor | Low | config.yaml (add macro_floors section) | Hard constraint in prompt, not just suggestion |
| Fiber floor enforcement (25g) | Digestive health baseline | Low | config.yaml | Same as protein -- hard floor |
| Graceful degradation when no food data | Cronometer may not sync, user may not log | Low | Existing degradation patterns in data_fetchers.py | Fall back to generic targets (current behavior) |

### Differentiators

| Feature | Value Proposition | Complexity | Dependencies | Notes |
|---------|------------------|------------|--------------|-------|
| Streak/consistency tracking | "You've logged nutrition 5/7 days this week" -- motivates logging habit | Low | SQLite storage of daily macro data | Simple counter query |
| Trend analysis (7-day macro averages) | "Your protein has averaged 95g this week -- 25g below target" | Medium | Multi-day Fitbit nutrition fetch or local SQLite cache | Similar pattern to body comp trending (already implemented) |
| Specific food timing suggestions | "You hit your protein target -- nice. Consider front-loading carbs pre-workout tomorrow" | Low | Claude prompt engineering | Just add yesterday's data + training schedule to prompt |
| Incomplete logging detection | If protein < 50g for a logged day, flag as "data looks incomplete" instead of coaching on bad data | Low | Simple threshold check | Prevents misleading advice from partial data |

### Anti-Features

| Anti-Feature | Why Avoid | What to Do Instead |
|-------------|-----------|-------------------|
| Calorie counting in the brief | User explicitly excluded this (PROJECT.md: "focus on macro targets not calories") | Show macro grams only. Claude can reason about energy balance internally but output macro grams, not calories |
| Specific food recommendations ("eat chicken breast") | Not a meal planning app; Cronometer handles food choices | Recommend macro targets and patterns ("aim for 30g protein at breakfast") |
| Food logging through the brief | Cronometer is the logging app; duplicating this adds zero value | Reference Cronometer data via Fitbit sync only |
| Real-time macro tracking throughout the day | Daily batch pipeline, not a real-time app | Yesterday's totals inform today's targets. Period |
| Micronutrient coaching | Cronometer already tracks 84 nutrients; adding this is noise in a morning brief | Macros only: protein, carbs, fat, fiber |
| Deficit/surplus calorie detection | Related to calorie counting -- explicitly excluded | Let Claude reason about body comp trends instead |

### Fitbit Nutrition API Details (HIGH confidence -- verified against official docs)

**Endpoint:** `GET https://api.fitbit.com/1/user/-/foods/log/date/{yyyy-MM-dd}.json`

**Required scope:** `nutrition`

**CRITICAL:** This scope is NOT in the current Fitbit setup. Current scopes in `fitbit_setup.py`:
```
heartrate sleep activity oxygen_saturation respiratory_rate temperature cardio_fitness electrocardiogram
```
Must add `nutrition` and re-run `python fitbit_setup.py` to re-authorize.

**Response summary object (what we care about):**
```json
{
  "summary": {
    "calories": 1850,
    "carbs": 180.5,
    "fat": 65.2,
    "fiber": 28.0,
    "protein": 115.3,
    "sodium": 2100.0,
    "water": 2500.0
  }
}
```

We only need the `summary` object -- individual food items are unnecessary.

### Cronometer -> Fitbit Sync Reliability (LOW confidence -- community reports only)

Community reports indicate sync delays of several hours. Implications:
- Morning brief at 7 AM may not have yesterday's complete food log if user logged dinner late
- **Mitigation:** Always fetch yesterday's data (not today's). By 7 AM, yesterday should be fully synced
- **Mitigation:** If protein < 50g for a day that has any food logged, flag as "incomplete logging" rather than coaching on bad data
- **Needs validation:** Does Cronometer sync retroactively update Fitbit's food log? Or is it a one-time push per food entry?
- **Needs validation:** Exact accuracy of macro values after sync (does Cronometer's fiber data survive the sync?)

### Prompt Integration

Add to user prompt (after biometrics, before session plan):
```
YESTERDAY'S NUTRITION (from Cronometer via Fitbit)
- Protein: {protein}g (target: {protein_target}g) -- {over/under by Xg}
- Carbs: {carbs}g
- Fat: {fat}g
- Fiber: {fiber}g (target: 25g minimum) -- {met/under by Xg}
- Logging status: {complete/incomplete/no data}

Adjust today's macro targets based on:
- Today is a {training/rest} day
- Protein floor: 100-120g (never recommend below this)
- Fiber floor: 25g
- Carbs: higher on training days, moderate on rest days
- If yesterday's data is incomplete or missing, provide general targets
```

---

## 3. Zone 2 Cardio Recommendations

### Table Stakes

| Feature | Why Expected | Complexity | Dependencies | Notes |
|---------|-------------|------------|--------------|-------|
| Recovery-based scheduling (only on non-lifting days) | Cardio on lifting days interferes with strength recovery | Low | Session plan (existing -- knows rest vs workout day) | Simple gate: if rest day AND readiness >= yellow, offer cardio |
| Max 2 sessions per week | Prevents over-training; user goal is strength-first, cardio supports recovery | Low | Weekly cardio session counter (new SQLite tracking or prompt-only) | Track how many cardio days recommended this week |
| Duration scaled by readiness | Green = up to 45 min, Yellow = up to 30 min, Red = skip or very light walk | Low | Readiness engine (existing) | Map readiness status to duration cap |
| 45-minute hard cap | User gets bored beyond 45 min | Low | config.yaml | Simple constraint |
| 2-3 modality options per session | User picks what sounds good: treadmill OR walking pad + vest OR outdoor run | Low | config.yaml (modality list) | Rotate or randomize suggestions |
| Heart rate zone target in recommendation | User needs to know what HR to maintain during cardio | Low | User profile (age 32) + Fitbit RHR data | Calculate and display target range |
| Sauna as recovery option | Available at gym, good for recovery on any day | Low | None | Recommend 15-20 min post-workout or standalone on rest days |

### Differentiators

| Feature | Value Proposition | Complexity | Dependencies | Notes |
|---------|------------------|------------|--------------|-------|
| HRV/RHR trend feedback on cardio impact | "Your RHR has dropped 2bpm since starting zone 2 sessions 3 weeks ago" | Medium | HRV/RHR history (existing in SQLite) | Correlate cardio frequency with biometric improvement over time |
| Adaptive modality rotation | Don't suggest treadmill 3 times in a row; rotate through options | Low | Track last recommended modalities | Simple rotation or random without replacement |
| Cardio auto-detection from Fitbit HR data | Check if user actually did zone 2 cardio yesterday (sustained HR in zone 2 range for 20+ min) | Medium | Fitbit HR zone data (already fetched) | Could auto-count cardio sessions without user confirmation |

### Anti-Features

| Anti-Feature | Why Avoid | What to Do Instead |
|-------------|-----------|-------------------|
| HIIT or high-intensity cardio | Conflicts with strength recovery; user goal is zone 2 specifically for HRV/RHR improvement | Zone 2 only. Always. Never suggest intervals or tempo work |
| Bike or rowing | User explicitly excluded these modalities (uncomfortable/disliked) | Treadmill, walking pad + weighted vest, outdoor run, elliptical, stairmaster only |
| Mandatory cardio framing | Cardio is optional and recovery-dependent; forcing it causes resentment | "If you'd like cardio today, here are options..." framing |
| Cardio on lifting days | Interferes with strength recovery, the primary goal | Cardio only on rest days. 3 lifting days + max 2 cardio days = 5 active days, 2 full rest |
| Cardio duration > 45 min | User gets bored; diminishing returns for zone 2 beyond this | Hard cap at 45 min. Most sessions 25-40 min |
| Weather-aware outdoor suggestions | Requires weather API -- new dependency, moderate complexity | Just include outdoor run as an option; user decides based on weather |

### Zone 2 Heart Rate Calculation (HIGH confidence -- standard formulas)

For a 32-year-old female:

| Method | Formula | Zone 2 Range | Notes |
|--------|---------|-------------|-------|
| Percentage of Max HR | (220 - 32) x 60-70% | 113-132 bpm | Standard, conservative |
| Karvonen (with RHR) | RHR + 60-70% x (MaxHR - RHR) | ~137-150 bpm (assuming RHR ~60) | More personalized, uses available RHR data |
| MAF (Maffetone) | 180 - age, then -10 to 0 | 138-148 bpm | Popular for aerobic base building |

**Recommendation:** Use Karvonen formula because we already have RHR from Fitbit. It produces the most personalized zone. Formula: `Target HR = RHR + (pct) * (220 - age - RHR)` where pct ranges from 0.60 to 0.70. Make the method configurable in config.yaml for flexibility.

### Readiness-to-Cardio Mapping

| Readiness | Cardio Recommendation | Duration Cap | Modality Options | Sauna |
|-----------|----------------------|-------------|-----------------|-------|
| Green | Zone 2 recommended | 45 min | All 5 | Optional post-cardio |
| Yellow | Zone 2 optional | 30 min | All 5 | Recommended |
| Red | Skip cardio; walk or sauna only | 15-20 min walk | Walking pad only | Strongly recommended |

### Available Modalities (from user preferences)

1. **Treadmill** -- incline walking (3-4% grade) or light jog
2. **Walking pad + weighted vest** -- low impact, can do at home
3. **Outdoor run** -- most enjoyable, weather dependent
4. **Elliptical** -- low impact, easy to maintain zone 2
5. **Stairmaster** -- higher perceived effort, may drift above zone 2 (include HR warning)

**Sauna** -- not cardio but recovery tool. 15-20 min. Recommend on any day, especially yellow/red readiness.

### Prompt Integration

Add to user prompt (after session plan, before body recomp):
```
CARDIO STATUS
- Zone 2 sessions this week so far: {count}/2
- Today's readiness: {status}
- Cardio recommendation: {recommended/optional/skip}
- Duration cap: {duration} min
- Zone 2 HR target: {low}-{high} bpm ({method} method, based on RHR {rhr}bpm)

AVAILABLE MODALITIES (pick 2-3 to suggest):
- Treadmill (incline walk or light jog)
- Walking pad + weighted vest
- Outdoor run
- Elliptical
- Stairmaster
- Sauna (recovery, not cardio -- 15-20 min)

Rules:
- Never suggest cardio on lifting days
- Never exceed {max_duration} min
- If readiness is red, suggest walking or sauna only
- Frame cardio as optional, not mandatory
```

---

## Feature Dependencies

```
Nutrition Coaching          Zone 2 Cardio           Conversational Email
      |                          |                         |
[Fitbit re-auth             [Readiness engine         [IMAP reading
 with nutrition scope]       already exists]            via App Password]
      |                          |                         |
fetch_nutrition()           determine_cardio_plan()   check_replies.py
      |                          |                    (new cron job)
      |                          |                         |
      +--------- both feed -----+                         |
                    |                                      |
             build_user_prompt()                           |
                    |                                      |
             Claude generates brief  <---------------------+
                    |                        (reply triggers re-generation
             format_brief_html()              with same data + user request)
             (new sections/cards)
```

### Build Order Recommendation

1. **Nutrition first** -- requires Fitbit re-auth (blocking step), but the data fetch itself is simple and mirrors existing patterns in `data_fetchers.py`. Can be tested independently with `--fetch` flag.
2. **Zone 2 cardio second** -- purely logic/prompt changes, no new API dependencies. Builds on existing readiness engine and session plan. Can be added to the prompt and tested with `--brief --dry-run`.
3. **Conversational email last** -- depends on both nutrition and cardio being in the pipeline so that reply-triggered regenerations produce the complete v2 brief. Also the most architecturally distinct feature (new cron job, IMAP reading, reply processing logic).

---

## MVP Recommendation

For v2 MVP, prioritize in this order:

1. **Fitbit nutrition data fetch** (table stakes) -- re-auth with nutrition scope, fetch yesterday's summary, display in brief
2. **Training vs rest day macro targets with floors** (table stakes) -- protein 100-120g floor, fiber 25g floor, dynamic carb/fat based on training day
3. **Zone 2 cardio on rest days** (table stakes) -- readiness-gated, duration-capped, 2-3 modality options with HR target
4. **"Resend" keyword reply** (table stakes) -- simplest reply path, validates IMAP infrastructure
5. **Free-text reply** (table stakes) -- Claude interprets adjustment request, generates new brief

Defer to post-v2:
- **Macro trend analysis** (7-day averages) -- needs data accumulation; add after 2+ weeks of nutrition data
- **HRV/RHR correlation with cardio** -- needs weeks of zone 2 data to show meaningful trends
- **Cardio auto-detection from Fitbit** -- check HR zones to auto-count sessions; adds complexity for uncertain value
- **Streak/consistency tracking** -- nice motivator but not essential for coaching quality
- **Structured command vocabulary** -- Claude handles free text well enough; formal commands can come later

---

## Config Changes Required

### config.yaml additions

```yaml
# Nutrition coaching
nutrition:
  protein_floor_g: 120
  fiber_floor_g: 25
  incomplete_threshold_g: 50   # if total protein < this, flag as incomplete logging

# Zone 2 cardio
cardio:
  enabled: true
  max_sessions_per_week: 2
  max_duration_min: 45
  zone2_method: "karvonen"     # "percentage" | "maf" | "karvonen"
  zone2_pct_low: 0.60
  zone2_pct_high: 0.70
  modalities:
    - "treadmill (incline walk or light jog)"
    - "walking pad + weighted vest"
    - "outdoor run"
    - "elliptical"
    - "stairmaster"
  sauna_available: true
  sauna_duration_min: 20

# Reply handling
reply:
  enabled: true
  max_per_day: 3
  check_hours: [7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21]
```

### Fitbit scopes update

File: `fitbit_setup.py`, line 17
```python
# Current:
SCOPES = "heartrate sleep activity oxygen_saturation respiratory_rate temperature cardio_fitness electrocardiogram"

# Updated:
SCOPES = "heartrate sleep activity oxygen_saturation respiratory_rate temperature cardio_fitness electrocardiogram nutrition"
```
Then re-run `python fitbit_setup.py` to re-authorize with the new scope.

### Claude max_tokens increase

Current: 1000 tokens. With nutrition + cardio sections, increase to 1400-1500. The brief adds ~2 new content sections (nutrition coaching detail + cardio recommendation with modalities).

---

## Cross-Feature Integration Points

| Integration | What Connects | v2 Approach |
|-------------|---------------|-------------|
| Nutrition -> Cardio | Could adjust cardio intensity based on calorie intake | Skip -- let Claude reason about it in the prompt naturally |
| Cardio -> Nutrition | Post-cardio carb recommendation | Low value for zone 2 (minimal calorie burn at this intensity) |
| Reply -> Nutrition | "I skipped lunch, adjust targets" | Claude handles naturally in free-text reply path |
| Reply -> Cardio | "Add cardio today" on a lifting day | Let Claude decide; may override rest-day-only rule if user explicitly asks |
| Nutrition + Cardio -> Readiness | Both provide context for better readiness interpretation | Already flows through the prompt -- Claude sees everything |

---

## Sources

### Verified (HIGH confidence)
- Fitbit Get Food Log endpoint: [Fitbit Dev Docs](https://dev.fitbit.com/build/reference/web-api/nutrition/get-food-log/) -- response format, required scope, URL pattern
- Fitbit Nutrition API overview: [Fitbit Dev Docs](https://dev.fitbit.com/build/reference/web-api/nutrition/)
- Gmail API push notifications requirements: [Google Developers](https://developers.google.com/workspace/gmail/api/guides/push) -- Pub/Sub requirements, 7-day watch renewal
- Zone 2 cardio definition and benefits: [Cleveland Clinic](https://health.clevelandclinic.org/zone-2-cardio), [Transparent Labs 2026 Guide](https://www.transparentlabs.com/blogs/all/zone-2-cardio)
- Zone 2 HR calculation methods: [HERO Movement Zone 2 Calculator](https://www.heromovement.net/blog/zone2-calculator/), [Zone Two Calculator](https://www.zonetwocalculator.com/)
- Python imaplib: [Python docs](https://docs.python.org/3/library/imaplib.html)
- IMAPClient IDLE: [IMAPClient docs](https://imapclient.readthedocs.io/en/2.1.0/advanced.html)

### Partially verified (MEDIUM confidence)
- Cronometer -> Fitbit sync behavior: [Cronometer Support](https://support.cronometer.com/hc/en-us/articles/16959494055700-Fitbit), [Fitbit Community](https://community.fitbit.com/t5/Third-Party-Integrations/Cronometer-data-calories-and-macros-not-importing-to-Fitbit-app/td-p/5620100) -- community reports of multi-hour delays
- IMAP polling vs IDLE comparison: Multiple community sources agree polling is appropriate for low-volume personal use

### Unverified (LOW confidence -- needs validation during build)
- Cronometer retroactive sync behavior (does updating a food entry in Cronometer update Fitbit?)
- Exact macro accuracy after Cronometer -> Fitbit sync (does fiber data survive?)
- Gmail App Password IMAP read compatibility (sending confirmed; reading should work but untested in this project)
