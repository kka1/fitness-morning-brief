# Project Research Summary

**Project:** Fitness Morning Brief — v2 Milestone
**Domain:** Personal health pipeline with conversational email, nutrition coaching, zone 2 cardio
**Researched:** 2026-03-13
**Confidence:** MEDIUM (high on stack and architecture; blocked on nutrition data source)

## Executive Summary

v2 adds three features to the existing one-shot daily pipeline: nutrition macro coaching (using Cronometer-logged data), zone 2 cardio recommendations on rest days, and conversational email replies that trigger brief adjustments. The recommended technical path for all three features requires zero new pip dependencies. Email reply detection uses `imaplib` (stdlib) with the existing Gmail App Password. Zone 2 HR targets use the Karvonen formula over existing RHR data. Nutrition pulls from the Fitbit food log API via an updated OAuth scope.

**There is one critical blocking conflict that must be resolved before any nutrition work begins.** The stack researcher found that the Fitbit food log endpoint (`GET /1/user/-/foods/log/date/{date}.json`) returns a full macro summary including protein, carbs, fat, and fiber when data is synced from Cronometer. The pitfalls researcher found, with higher confidence and more community evidence, that Cronometer only syncs **total calories** to Fitbit — not individual macronutrients. If the pitfalls researcher is correct, the Fitbit path for nutrition is useless and the architecture must shift to either the Cronometer API (Gold subscription required) or a CSV export workflow. This must be verified with a live API call before any nutrition code is written.

Architecturally, v2 extends the existing one-shot launchd pipeline in two directions: the main pipeline grows to include a nutrition fetch step and cardio logic in `engine.py`, and a separate second launchd job (`reply_watcher.py`) polls Gmail IMAP every 5 minutes for user replies. The reply watcher must be a separate script — not bolted onto `main.py` — to preserve the clean separation between batch pipeline and event-driven reply handling. The single most dangerous failure mode is an infinite email loop (the system replies to itself), which requires Message-ID tracking and label-based gating from day one.

## Key Findings

### Recommended Stack

The existing stack handles all three v2 features without new packages. `imaplib` and `email` are Python stdlib. The `fitbit` library (0.3.1) already has a `foods_log()` method. Zone 2 HR calculation is five lines of arithmetic. The `requirements.txt` does not change.

Two one-time setup steps are required: (1) add the `nutrition` scope to `fitbit_setup.py` and re-run OAuth, and (2) add a second launchd `.plist` for `reply_watcher.py` with a 5-minute interval. Both are configuration, not code dependencies.

**Core technologies:**
- `imaplib` (stdlib): Gmail inbox polling for reply detection — reuses existing GMAIL_APP_PASSWORD, no new auth
- `fitbit` 0.3.1 `foods_log()`: Fitbit nutrition endpoint — already installed, requires `nutrition` scope re-auth
- Karvonen formula (pure Python): Zone 2 HR range — uses existing resting HR from Fitbit, no library needed
- `launchd` (second job): Reply watcher scheduling — fits existing operational model, handles crash recovery
- SQLite `brief_messages` table (new): Stores Message-ID and brief text for reply threading and loop prevention

**No new pip packages required for any v2 feature.** See `.planning/research/STACK.md` for full detail.

### Expected Features

**Must have (table stakes for v2):**
- Fitbit nutrition scope re-auth + `fetch_nutrition()` — foundation of nutrition coaching
- Display yesterday's macro totals (protein, carbs, fat, fiber) in brief
- Training vs rest day macro target adjustment (higher carbs on training days)
- Protein floor enforcement (100-120g, never recommend below) — from config.yaml
- Fiber floor enforcement (25g minimum)
- Graceful degradation when nutrition data is missing or incomplete
- Zone 2 cardio recommendation on rest days, gated by readiness (green/yellow only)
- Weekly cardio cap (max 2 sessions/week, configurable)
- Duration scaled by readiness: green = 45 min, yellow = 30 min, red = skip
- Zone 2 HR target using Karvonen formula (displays concrete bpm range, not just "zone 2")
- 2-3 modality options per cardio recommendation (from config.yaml modalities list)
- "Resend" keyword reply — triggers full pipeline re-run with fresh data
- Free-text reply — Claude interprets adjustment request, generates updated brief

**Should have (differentiators):**
- Sauna as recovery option on rest/cardio days (opt-in via config, readiness-gated)
- Incomplete food logging detection (flag as "data looks incomplete" if protein < 50g on a logged day)
- Macro trend analysis (7-day average) — needs 2+ weeks of data to accumulate first
- Cardio auto-detection from Fitbit HR zone minutes (count sessions without user confirmation)

**Defer to post-v2:**
- HRV/RHR trend correlation with cardio impact (needs weeks of zone 2 data)
- Nutrition streak/consistency tracking
- Multi-turn conversation memory beyond one exchange per day
- Weather-aware outdoor cardio suggestions (requires new weather API dependency)
- Calorie counting — explicitly excluded; macro grams only

See `.planning/research/v2-FEATURES.md` for complete feature breakdown and anti-features.

### Architecture Approach

v2 is an additive extension of the existing stateless pipeline. The main pipeline (`main.py`) gets one new data fetch step (nutrition, after biometrics) and engine changes for cardio logic. A new independent script (`reply_watcher.py`) handles reply detection and runs as a separate launchd job. All new state goes into the existing `workout_data.db` SQLite database via new tables — no second database. `engine.py` stays pure computation (no I/O); all network calls remain in fetchers and `reply_watcher.py`.

**Major components added or modified:**
1. `data_fetchers.py` — add `NutritionData` dataclass and `fetch_nutrition()` using existing Fitbit client
2. `engine.py` — add `analyze_nutrition()`, `compute_zone2_range()`, `CardioRecommendation`, modify `determine_today_plan()` for cardio on rest days
3. `mailer.py` — add Message-ID header tracking on outgoing emails; add nutrition and cardio cards to HTML
4. `workout_store.py` — add `brief_messages` table for reply threading and loop prevention; add weekly cardio count query
5. `reply_watcher.py` (new) — IMAP connect, reply search by Message-ID, intent classification, resend vs adjustment routing
6. `main.py` — add nutrition fetch step; store Message-ID + brief text after send; pass resting_hr to `determine_today_plan()`
7. Second launchd `.plist` — `reply_watcher.py` every 5 minutes, 7 AM–10 PM window

See `.planning/research/ARCHITECTURE.md` for full integration map, dataclass definitions, and anti-patterns.

### Critical Pitfalls

1. **Cronometer only syncs calories to Fitbit, not macros** — The entire nutrition architecture is blocked on this. If confirmed, must use Cronometer API (Gold subscription) or CSV export instead of Fitbit food log. Run a test API call before writing any nutrition code. See v2-PITFALLS.md #2.

2. **Infinite email reply loop** — Sender and recipient are the same Gmail address. The reply watcher will see system-sent briefs as new messages and loop. Prevent with: Message-ID tracking in SQLite, label gating (`brief-processed` label), hard cap of 3 adjusted briefs per day. Must be implemented before any other reply logic. See v2-PITFALLS.md #1.

3. **Reply watcher as daemon, not polling job** — Running a long-running process with IMAP IDLE breaks the existing launchd-based operational model. macOS sleep kills it; SQLite locking conflicts with main pipeline; reconnection logic adds complexity. Use a second launchd job polling every 5 minutes instead. See v2-PITFALLS.md #3.

4. **max_tokens too low for expanded brief** — v1 uses 1000 tokens. v2 adds nutrition + cardio sections (~400-600 more tokens needed). Increase to 2000 in config.yaml before adding any new prompt sections. One-line change. See v2-PITFALLS.md #10.

5. **Cardio undermining strength recovery** — Zone 2 on marginal readiness days accumulates fatigue, especially at a caloric deficit. Gate cardio on GREEN readiness only (yellow = optional 20-min walk maximum). Cap at 2 sessions/week. Implement HRV trend monitoring to auto-pause cardio if 7-day average drops >10%. See v2-PITFALLS.md #6.

## Implications for Roadmap

Based on research, the three v2 features have clear dependencies and a natural build order. Nutrition must come first (Fitbit re-auth is a blocking setup step), cardio is pure logic that piggybacks on the same files, and replies are the most architecturally distinct and should come last when the pipeline they re-trigger is already v2-complete.

### Phase 1: Nutrition Data Source Verification (prerequisite, ~1 hour)

**Rationale:** This is a validation gate, not a build phase. The entire nutrition architecture depends on whether Cronometer syncs macros to Fitbit. Doing this first prevents building the wrong integration. Estimate: 1 hour including Fitbit scope re-auth and one live API call.

**Delivers:** A confirmed data source decision. Either (a) Fitbit food log returns macros and Phase 2 proceeds as designed, or (b) macros are missing and Phase 2 pivots to Cronometer API or CSV export.

**Addresses:** All table stakes nutrition features (blocked until source is confirmed)

**Avoids:** Pitfall #2 in v2-PITFALLS.md (wasted build on wrong data path)

**Action:** Add `nutrition` scope to `fitbit_setup.py`, re-authorize, call `GET /1/user/-/foods/log/date/{yesterday}.json`, inspect whether `summary.protein > 0` with Cronometer data present.

### Phase 2: Nutrition Integration

**Rationale:** Simplest integration after the data source is confirmed. Follows the existing `FetchResult` / retry pattern exactly. Adds immediate coaching value. Modifies `data_fetchers.py` and `engine.py`, which are also touched by cardio — doing both in close sequence minimizes context switching.

**Delivers:** Yesterday's macro totals in the brief. Training vs rest day target adjustment. Protein and fiber floor enforcement. Graceful degradation when data is incomplete or missing.

**Uses:** `fitbit` 0.3.1 `foods_log()` (or Cronometer API/CSV if pivot needed); existing FetchResult pattern; config.yaml nutrition section

**Implements:** `NutritionData` dataclass, `fetch_nutrition()`, `analyze_nutrition()`, nutrition card in `mailer.py`

**Avoids:** Pitfalls #7 (incomplete data timing — staleness threshold), #11 (Fitbit scope re-auth needed), #12 (loggedFood vs logged_food key name — handle both defensively)

**Research flag:** NEEDS RESEARCH if Cronometer API is required — OAuth flow and endpoint shape need documentation review. Standard patterns if Fitbit path is confirmed.

### Phase 3: Zone 2 Cardio + Sauna

**Rationale:** Pure engine logic — no new API dependencies. Builds directly on existing readiness scoring and `determine_today_plan()`. Touches the same files as nutrition (engine.py, mailer.py, config.yaml). Doing it immediately after nutrition minimizes context switching.

**Delivers:** Zone 2 cardio recommendation on rest days with concrete HR target (bpm range), duration cap, 2-3 modality options from config. Sauna suggestion on green/yellow rest days (opt-in). Readiness-gated scheduling (green = up to 45 min, yellow = 20-30 min walk, red = skip).

**Uses:** Karvonen formula (pure Python); existing resting HR from Fitbit; config.yaml cardio/sauna sections

**Implements:** `compute_zone2_range()`, `CardioRecommendation` dataclass, modified `determine_today_plan()`, weekly cardio count query in `workout_store.py`, cardio card in `mailer.py`

**Avoids:** Pitfalls #5 (HR method mismatch — use Karvonen, show concrete bpm numbers), #6 (cardio undermining recovery — gate on GREEN readiness only), #9 (sauna safety — opt-in config, never on red readiness), #15 (wrong modalities — config-driven list)

**Research flag:** Standard patterns — no research-phase needed. Karvonen formula is documented; integration points are clear from architecture research.

### Phase 4: Conversational Email Replies

**Rationale:** Most architecturally distinct feature. Requires a new script, new SQLite table, new launchd job, and careful loop prevention logic. Build last so the pipeline it triggers is already v2-complete (nutrition + cardio in the brief). This prevents the awkward state where reply-adjusted briefs are v1 quality while the main pipeline is v2.

**Delivers:** "Resend" keyword re-runs full pipeline with fresh data. Free-text replies trigger Claude-adjusted briefs using same day's data. Adjusted briefs sent as standalone emails (not threaded). Rate limited to 3 adjustments per day. Sauna and cardio adjustments work because those sections are already in the brief by this phase.

**Uses:** `imaplib` (stdlib); existing GMAIL_APP_PASSWORD; Message-ID RFC 2822 headers; second launchd .plist (5-min interval)

**Implements:** `reply_watcher.py` (new module), `brief_messages` SQLite table, Message-ID generation in `mailer.py`, intent classification (keyword first, Claude second), lock file for race condition prevention with morning pipeline

**Avoids:** Pitfalls #1 (infinite loop — Message-ID tracking + label gating + rate limit), #3 (daemon anti-pattern — polling via launchd), #4 (Gmail OAuth complexity — IMAP + App Password), #8 (reply parsing ambiguity — keyword detection before Claude), #13 (race condition with morning pipeline — lock file at 8:25-8:40 AM), #14 (hallucinated exercises in adjusted briefs — route through existing validation pipeline)

**Research flag:** Standard patterns for IMAP/launchd — no research-phase needed. Loop prevention logic requires careful unit testing, not external research.

### Phase Ordering Rationale

- Verification gate before all else: the Cronometer macro conflict is the only architectural unknown; resolving it in 1 hour prevents a week of wrong implementation
- Nutrition before cardio: both touch the same files; Fitbit re-auth is a setup prerequisite for nutrition but not cardio; doing nutrition first completes the re-auth before cardio work begins
- Cardio before replies: reply-triggered regenerations should produce complete v2 briefs including cardio and nutrition sections; building replies last guarantees this
- Increase max_tokens to 2000 as a first step in Phase 2 (one-line config change) before adding any new prompt sections

### Research Flags

Phases needing deeper research during planning:
- **Phase 2 (Nutrition):** Data source is unconfirmed. If Cronometer API is required, need to research OAuth flow at `developer.cronometer.com`, endpoint structure, and Gold subscription cost (~$7/month). If CSV export is chosen, need to design the Google Drive polling workflow (mirrors existing Strong CSV pattern in `drive_fetcher.py`).

Phases with standard patterns (skip research-phase):
- **Phase 3 (Cardio):** Karvonen formula is documented. Integration points map directly to existing `engine.py` patterns.
- **Phase 4 (Replies):** IMAP polling with stdlib is standard. The anti-loop logic is a design problem, not a research problem.

## Confidence Assessment

| Area | Confidence | Notes |
|------|------------|-------|
| Stack | HIGH | Zero new dependencies confirmed. All capabilities present in existing or stdlib libraries. |
| Features | HIGH | Table stakes and differentiators are well-defined. Anti-features are explicitly called out. |
| Architecture | HIGH | Based on direct codebase analysis. Integration points are specific to actual file names and function signatures in the existing codebase. |
| Pitfalls | HIGH | Critical pitfalls sourced from official docs and multiple independent community threads. Macro sync pitfall has HIGH confidence from converging community reports. |

**Overall confidence:** MEDIUM — high on everything except the nutrition data source, which is a binary unknown that determines the Phase 2 architecture entirely.

### Gaps to Address

- **Cronometer macro sync (CRITICAL):** Must be verified with a live API call before Phase 2 begins. If macros are zero, the nutrition phase architecture changes entirely. Options if Fitbit path is broken: Cronometer API (paid Gold subscription), Cronometer CSV export to Drive (free, mirrors Strong CSV workflow), or defer nutrition coaching to v3.
- **Cronometer retroactive sync behavior:** Does editing a food entry in Cronometer update the Fitbit record retroactively? This affects whether reply-triggered brief regenerations get updated nutrition data or stale data.
- **Gmail App Password IMAP read:** SMTP sending is confirmed working. IMAP reading with the same App Password has not been tested in this project. Should be verified early in Phase 4 before investing in reply logic.
- **Fitbit `loggedFood` vs `logged_food` key name:** August 2025 single community report of field rename. Needs live API verification. Handle defensively with both key names during Phase 2 build regardless.

## Sources

### Primary (HIGH confidence)
- [Fitbit Get Food Log API](https://dev.fitbit.com/build/reference/web-api/nutrition/get-food-log/) — response format, required scope, URL pattern
- [Gmail API Scopes](https://developers.google.com/workspace/gmail/api/auth/scopes) — scope classification, sensitivity levels
- [Python imaplib docs](https://docs.python.org/3/library/imaplib.html) — stdlib IMAP client
- [Google App Passwords + IMAP status](https://support.google.com/a/answer/14114704) — App Passwords work for IMAP in 2025
- [Zone 2 HR Calculator (heromovement.net)](https://www.heromovement.net/blog/zone2-calculator/) — Karvonen vs MAF vs %MaxHR comparison
- [python-fitbit API docs](https://python-fitbit.readthedocs.io/en/latest/) — `foods_log()` method confirmation

### Secondary (MEDIUM confidence)
- [Cronometer Fitbit integration docs](https://support.cronometer.com/hc/en-us/articles/16959494055700-Fitbit) — sync direction confirmed
- [Cronometer community: sync takes hours](https://forums.cronometer.com/discussion/343/how-often-does-fitbit-sync-to-chronometer) — latency warning
- [Fitbit community: macros not importing from Cronometer](https://community.fitbit.com/t5/Third-Party-Integrations/Cronometer-data-calories-and-macros-not-importing-to-Fitbit-app/td-p/5620100) — key source for macro sync conflict
- [Cronometer community: only calories exported to Fitbit](https://forums.cronometer.com/discussion/3402/cronometer-export-to-fitbit) — corroborates macro sync conflict

### Tertiary (LOW confidence — needs validation)
- [Fitbit community: loggedFood changed to logged_food](https://community.fitbit.com/t5/Web-API-Development/Nutrition-log-loggedFood-changed-unexpectedly-to-logged-food/td-p/5772376) — single report, needs verification against live API

---
*Research completed: 2026-03-13*
*Ready for roadmap: yes, pending Cronometer macro sync verification (Phase 1 gate)*
