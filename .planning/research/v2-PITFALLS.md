# v2 Domain Pitfalls: Conversational Email, Nutrition, Zone 2 Cardio

**Project:** Fitness Morning Brief v2
**Researched:** 2026-03-13
**Scope:** Pitfalls specific to adding reply-to-adjust, nutrition coaching, zone 2 cardio, and sauna recommendations to the existing v1 pipeline.

---

## Critical Pitfalls

Mistakes that cause rewrites, infinite loops, or fundamentally broken features.

---

### Pitfall 1: Infinite Email Reply Loop (Self-Replying)

**What goes wrong:** The system sends a brief. The reply watcher detects the brief itself (or the adjusted brief) as a new reply. The system generates another brief. The watcher detects that. Endless loop. Gmail rate limits hit. Inbox flooded.

**Why it happens:** The sender and recipient are the same Gmail address (`EMAIL_ADDRESS` in config). When the system sends a reply in the same thread, it appears as a new message in INBOX. Without careful filtering, the watcher picks it up as a user reply.

**Warning signs:**
- Multiple briefs arriving within seconds of each other
- Claude API costs spiking unexpectedly
- Gmail sending rate limit errors (500/day for consumer Gmail)

**Consequences:** Inbox flooded, API credits burned, Gmail account temporarily suspended for spam-like behavior.

**Prevention:**
1. **Label-based gating:** After sending any brief (original or adjusted), apply a custom label like `brief-processed`. The watcher query excludes messages with this label: `in:inbox label:brief-reply -label:brief-processed`.
2. **Sender check:** Skip any message where `From` header matches `SENDER_EMAIL`. Since sender and recipient are the same address, check the `Message-ID` and `In-Reply-To` headers instead -- only process messages that are *replies to* system-sent messages (have `In-Reply-To` matching a system `Message-ID`).
3. **Cooldown window:** After sending an adjusted brief, ignore all messages in that thread for 60 seconds.
4. **Rate limiter:** Hard cap of 3 adjusted briefs per day. After 3, reply with "Daily adjustment limit reached."
5. **Message-ID tracking:** Store every `Message-ID` the system sends in SQLite. Never process a message whose `Message-ID` is in that table.

**Detection:** Log every message the watcher considers processing with its `Message-ID`, `From`, and `In-Reply-To`. Alert if >2 adjustments fire within 5 minutes.

**Phase:** Must be solved in the reply watcher's core loop, before any other reply features.

**Confidence:** HIGH -- this is the #1 failure mode for email bots. Every email bot tutorial warns about it.

---

### Pitfall 2: Cronometer Does NOT Sync Macros to Fitbit -- Only Calories

**What goes wrong:** The v2 plan assumes "pull macro data (carbs, fat, protein, fiber) from Fitbit API (synced from Cronometer)." But Cronometer only exports **total calories** to Fitbit, not individual macronutrients. The Fitbit `GET /1/user/-/foods/log/date/{date}.json` endpoint will return a `summary` with `calories` populated but `carbs`, `fat`, `protein`, and `fiber` all at zero or reflecting only foods logged directly in Fitbit (not Cronometer).

**Why it happens:** Cronometer's Fitbit integration uses Fitbit's food logging API to push a single aggregate calorie entry, not individual food items with nutritional breakdown. This is a Cronometer limitation, not a Fitbit API limitation.

**Warning signs:**
- Fitbit food log shows one entry like "Cronometer Import" with correct calories but zero macros
- `summary.protein` returns 0 despite the user logging 120g in Cronometer
- The pipeline works in testing with manually-logged Fitbit foods but fails with real Cronometer data

**Consequences:** Nutrition coaching section of the brief will say "you ate 0g protein yesterday" -- worse than having no nutrition data at all. Destroys user trust.

**Prevention (choose one):**
1. **Cronometer API directly (RECOMMENDED):** Cronometer has its own API (requires Gold subscription, ~$7/month). Endpoint: `GET /api/v1/diary?day=YYYY-MM-DD`. Returns full macro breakdown. This bypasses Fitbit entirely for nutrition.
2. **Cronometer CSV export:** Cronometer can export daily nutrition summaries as CSV. Less automated but free. User could configure an auto-export to Google Drive (similar to Strong CSV workflow).
3. **Manual Fitbit food logging:** If user logs food in Fitbit directly (not Cronometer), macros ARE available via the API. But this means changing the user's food logging tool -- high friction.
4. **Health Connect bridge:** Cronometer syncs full nutrition data to Android Health Connect. A bridge app could push this to a cloud endpoint. Complex but complete.

**Detection:** Before building the nutrition feature, make one test API call to `GET /1/user/-/foods/log/date/{yesterday}.json` and inspect whether `summary.protein > 0`. If not, the Cronometer-to-Fitbit path is confirmed broken for macros.

**Phase:** Must be resolved BEFORE any nutrition coaching development. This is an architecture-level decision that changes the data pipeline.

**Confidence:** HIGH -- multiple Cronometer community forum posts confirm only calories sync. Fitbit community confirms the same.

**Sources:**
- [Cronometer Fitbit integration docs](https://support.cronometer.com/hc/en-us/articles/16959494055700-Fitbit)
- [Cronometer community: only calories exported](https://forums.cronometer.com/discussion/3402/cronometer-export-to-fitbit)
- [Fitbit community: macros not importing](https://community.fitbit.com/t5/Third-Party-Integrations/Cronometer-data-calories-and-macros-not-importing-to-Fitbit-app/td-p/5620100)

---

### Pitfall 3: Execution Model Shift -- Batch to Always-On

**What goes wrong:** v1 runs once per day via launchd (8:30 AM), finishes in <180 seconds, done. Adding a reply watcher means a second process must run continuously (or poll frequently). This creates:
- A long-running process that can crash silently
- Two separate processes sharing state (SQLite, tokens, config)
- The 180-second `signal.alarm()` timeout in `main.py` would kill a polling loop
- macOS can sleep/suspend the machine, killing the watcher

**Why it happens:** Email reply detection is fundamentally event-driven or polling-based. You cannot do it in a batch pipeline without adding a separate execution path.

**Warning signs:**
- Reply watcher stops responding after macOS sleep
- SQLite "database is locked" errors when both processes access the DB
- User replies at 2 PM but adjustment arrives at 8:30 AM next day (watcher died)

**Consequences:** Reply feature appears broken intermittently. User stops trusting it. Debugging is hard because the failure is temporal (depends on when the machine was awake).

**Prevention:**
1. **Polling via launchd (RECOMMENDED for single-user macOS):** Instead of a long-running watcher, add a second launchd job that runs every 5 minutes during waking hours (e.g., 7 AM - 10 PM). Script checks for unprocessed replies, handles them, exits. Each run is <30 seconds. No long-running process. Survives sleep/wake.
2. **Gmail API push via Pub/Sub:** Google's recommended approach. Gmail sends push notifications to a Cloud Pub/Sub topic when new emails arrive. Requires a cloud endpoint (Cloud Function or Cloud Run) to receive webhooks. Overkill for single-user but eliminates polling.
3. **Shared nothing:** The reply handler should be a completely separate script (`reply_handler.py`) that imports from the same modules but has its own entry point, logging, and timeout. Do NOT bolt reply handling onto `main.py`.
4. **SQLite WAL mode:** Enable Write-Ahead Logging on the SQLite database to allow concurrent reads from both processes: `PRAGMA journal_mode=WAL;`

**Detection:** Add a heartbeat check -- if the reply watcher hasn't checked for replies in >10 minutes, log a warning. Include "last reply check" timestamp in the next morning brief.

**Phase:** Architecture decision needed before implementation. The polling-via-launchd approach is simplest and fits the existing pattern.

**Confidence:** HIGH -- architectural reality of the current setup.

---

### Pitfall 4: Gmail API OAuth Scope Expansion Requires Re-Authorization

**What goes wrong:** The existing system uses SMTP with Gmail App Password for sending. Reading emails requires the Gmail API with OAuth and the `gmail.readonly` scope (or `gmail.modify` to apply labels). This means:
- Setting up a new Google Cloud OAuth consent screen (or modifying existing one)
- Adding `gmail.readonly` and `gmail.modify` scopes
- Going through OAuth consent flow
- Managing Gmail API token refresh (the 7-day testing mode expiry problem from v1 PITFALLS.md #6)
- If app is in "testing" mode, tokens expire every 7 days

**Why it happens:** SMTP can send but cannot read. IMAP can read but Google has deprecated IMAP for OAuth-only access. The Gmail API is the only supported way to read Gmail programmatically in 2026.

**Warning signs:**
- "Token expired" errors every 7 days
- OAuth consent screen showing "This app isn't verified" warning
- `gmail.readonly` scope classified as "sensitive" by Google, requiring verification for production

**Prevention:**
1. **Use IMAP with App Password (SIMPLER):** Despite Google pushing OAuth, IMAP with App Password still works in 2026 for consumer Gmail accounts with 2FA enabled. Use `imaplib` in Python. No OAuth needed. Same App Password already configured for SMTP sending. This is the path of least resistance.
2. **If using Gmail API:** Request `gmail.readonly` and `gmail.modify` scopes. Use "Internal" app type if you have Google Workspace. For consumer accounts, apply for verification to avoid 7-day token expiry (or accept re-authorizing weekly during development).
3. **Separate token storage:** Gmail API tokens should be stored separately from Fitbit/Withings tokens. Use the existing `token_manager.py` keychain pattern.

**Detection:** Monitor for 401/403 errors in the reply watcher logs. Include token expiry timestamp in heartbeat checks.

**Phase:** Decision between IMAP+App Password vs Gmail API needed before reply watcher implementation.

**Confidence:** HIGH -- verified against current Google auth documentation.

---

## Moderate Pitfalls

Mistakes that cause wrong recommendations, bad UX, or technical debt.

---

### Pitfall 5: Zone 2 HR Calculation Method Mismatch

**What goes wrong:** Different zone 2 calculation methods produce dramatically different heart rate ranges:

For a 32-year-old female with resting HR 55 and max HR ~188:
- **% Max HR method (60-70%):** 113-132 bpm
- **Karvonen/HRR method (60-70%):** 135-148 bpm
- **MAF method (180-age):** Max 148 bpm

The Karvonen range is 22 bpm higher than the % Max HR range at the lower end. If the system recommends "keep HR at 120 bpm" using % Max HR but the user's Fitbit zones use Karvonen, the user will think they're not working hard enough -- or vice versa.

**Why it happens:** There is no universal standard for "zone 2." Fitbit uses its own proprietary zone calculation. The system, Fitbit, and exercise science literature may all define "zone 2" differently.

**Prevention:**
1. **Use Karvonen method:** It accounts for fitness level via resting HR. The system already has resting HR from Fitbit. Formula: `target = resting_hr + (max_hr - resting_hr) * intensity`.
2. **Store the method in config.yaml:** Let the user choose `zone2_method: karvonen|maf|pct_max` and `max_hr: 188` (or compute from age: `208 - 0.7 * age`).
3. **Display the actual HR range:** Don't say "zone 2 cardio." Say "keep HR between 135-148 bpm." Concrete numbers prevent confusion.
4. **Cross-reference with Fitbit zones:** The Fitbit API returns the user's configured HR zones. Use those as a reference point and note any discrepancy: "Your Fitbit Zone 2 is 111-139, but your aerobic base is 135-148."

**Detection:** Compare the system's recommended zone 2 range against Fitbit's `heartRateZones` from the activities/heart endpoint. Log a warning if they differ by >15 bpm.

**Phase:** Must be decided during zone 2 feature design, before first cardio recommendation.

**Confidence:** HIGH -- the math is straightforward; the zone definitions are documented.

---

### Pitfall 6: Cardio Recommendations That Undermine Strength Recovery

**What goes wrong:** The system recommends zone 2 cardio on a rest day when the user's readiness is yellow or marginal. The cardio session, while low-intensity, adds volume and delays recovery. Next strength session suffers. Over time, strength progress stalls and the user blames the system.

**Why it happens:** Zone 2 cardio *is* recovery-compatible in theory, but not always in practice. Contributing factors:
- User is a beginner-intermediate lifter (recovery capacity is lower than advanced lifters)
- Total weekly stress (work, sleep debt, life) isn't captured in HRV alone
- Accumulated fatigue from 3 strength sessions + 2 cardio sessions + daily steps may exceed recovery capacity at a caloric deficit (body recomp goal = deficit or maintenance)

**Warning signs:**
- HRV trending downward over 2-3 weeks after adding cardio
- Strength stalls or regressions coinciding with cardio introduction
- User reporting increased fatigue in brief replies

**Prevention:**
1. **Gate cardio on readiness:** Only recommend cardio when readiness is GREEN. Yellow = optional walk only. Red = no cardio.
2. **Weekly cardio cap:** Maximum 2 sessions/week, configurable in `config.yaml`. Start with 1/week for first 2 weeks.
3. **HRV trend monitoring:** If 7-day HRV average drops >10% after introducing cardio, automatically reduce or pause cardio recommendations. Include this logic in the readiness engine.
4. **Duration scaling:** Green readiness = up to 45 min. Yellow = 20-25 min walk only. Never exceed `cardio_max_duration_min` from config.
5. **Strength-first principle:** Never recommend cardio on a day that could be used for a missed strength session. If the user missed a strength day, prioritize makeup over cardio.
6. **Ramp-up period:** First 2 weeks: 1 session, 20-25 min. Weeks 3-4: 1-2 sessions, 25-35 min. Week 5+: up to 2 sessions, 35-45 min.

**Detection:** Track weekly cardio volume alongside strength metrics. Alert if strength stalls coincide with cardio introduction.

**Phase:** Cardio recommendation logic must include readiness gating from day 1. Ramp-up schedule should be in config.yaml.

**Confidence:** MEDIUM -- the interaction between cardio volume and strength recovery at a deficit is well-established in exercise science, but individual variation is high.

---

### Pitfall 7: Nutrition Data Timing -- User Logs Food After Brief Is Sent

**What goes wrong:** The brief runs at 8:30 AM and pulls "yesterday's" food log. But the user logged dinner at 9 PM and it synced to Fitbit by 10 PM. However, Cronometer's sync to Fitbit can be delayed by hours (Fitbit throttles Cronometer's API calls). So the 8:30 AM pull may show incomplete data for yesterday.

Worse: if the user replies to adjust the brief at noon, the reply handler re-pulls nutrition data. Now yesterday's data is complete but the system generates confusing advice like "you only ate 800 calories yesterday" because it pulled a partial day on the first pass.

**Why it happens:** Cronometer-to-Fitbit sync latency is unpredictable (30 min to several hours). Food logging happens throughout the day. The pipeline runs at a fixed time.

**Warning signs:**
- Macro totals are implausibly low (e.g., 500 calories for a full day)
- Nutrition recommendations change between the original brief and a reply-adjusted brief
- User reports "it said I didn't eat enough protein but I logged 130g"

**Prevention:**
1. **Staleness threshold:** If total calories < 800 for a supposedly complete day, flag as "incomplete data" and skip nutrition coaching rather than giving bad advice.
2. **Show the raw numbers:** Always display "Yesterday's intake: X cal, Yg protein, Zg carbs, Wg fat" so the user can immediately see if data is wrong.
3. **Fallback to weekly average:** If yesterday's data looks incomplete, use a 7-day average for macro recommendations.
4. **Note the data source time:** "Last food sync: 11:42 PM" helps the user judge whether data is complete.
5. **If using Cronometer API directly:** This problem is reduced because Cronometer has the complete log regardless of Fitbit sync status.

**Detection:** Compare yesterday's calories against the user's TDEE estimate. If <50% of TDEE, flag as likely incomplete.

**Phase:** Nutrition data validation should be built before the coaching logic that depends on it.

**Confidence:** HIGH for the sync delay issue (multiple community reports). MEDIUM for the specific calorie thresholds.

**Sources:**
- [Cronometer community: sync takes hours](https://forums.cronometer.com/discussion/343/how-often-does-fitbit-sync-to-chronometer)
- [Fitbit community: syncing issues](https://community.fitbit.com/t5/Third-Party-Integrations/Cronometer-data-calories-and-macros-not-importing-to-Fitbit-app/td-p/5620100)

---

### Pitfall 8: Reply Parsing Ambiguity -- "Resend" vs Free Text

**What goes wrong:** The user replies "resend please" or "can you resend" or "Re: send me a new one" or "don't resend, just adjust the squat weight." The system must distinguish:
- **Resend command:** Re-run the full pipeline with fresh data, generate entirely new brief
- **Adjustment request:** Keep existing data, modify specific recommendations via Claude
- **Irrelevant email:** "Thanks!" or forwarded spam or newsletter auto-reply

Misclassifying any of these causes confusion. Treating "thanks!" as a resend wastes an API call. Treating "lower the squat weight to 95lb" as a resend ignores the user's specific request.

**Why it happens:** Natural language is ambiguous. Email replies often include quoted text from the original brief, making the actual user message hard to isolate.

**Warning signs:**
- System resends when user wanted an adjustment
- System tries to interpret "thanks" as a workout modification
- Quoted original brief text gets interpreted as new instructions

**Prevention:**
1. **Extract user text only:** Strip quoted text (lines starting with `>`) and email signatures before processing. Gmail typically marks quoted text with `>` in plaintext or `<blockquote>` in HTML.
2. **Keyword detection first:** Check for exact keywords before sending to Claude: `resend`, `re-send`, `new brief`, `refresh` = resend. Everything else = adjustment.
3. **Ignore short non-commands:** If the cleaned reply is <5 words and doesn't match a command, ignore it. Reply with "I didn't understand. Reply RESEND for a fresh brief, or describe what you'd like changed."
4. **Confirmation for destructive actions:** If classified as "resend," reply with the new brief. If classified as "adjustment," echo back the interpretation: "Adjusting squat to 95lb. Here's your updated brief."
5. **Max token budget for reply context:** When forwarding to Claude for interpretation, only include the user's reply text (not the entire original brief thread). Keeps costs down and reduces hallucination.

**Detection:** Log every reply with its classification (resend/adjust/ignore) and the cleaned text. Review logs weekly during initial rollout.

**Phase:** Reply parsing is the first step of the reply handler. Build and test this before the Claude adjustment logic.

**Confidence:** MEDIUM -- the exact edge cases depend on how the user actually writes replies, which is unknowable in advance. Start simple, iterate.

---

### Pitfall 9: Sauna Recommendations Without Safety Guards

**What goes wrong:** The system recommends sauna when:
- User is dehydrated (low water intake, high activity day)
- User is on medications that impair thermoregulation (antihistamines, beta-blockers, diuretics)
- User just finished a high-intensity session and is already heat-stressed
- User is in a caloric deficit and already has impaired recovery

**Why it happens:** Sauna is generally beneficial for recovery (increased blood flow, heat shock proteins, relaxation) but has real contraindications that a data-driven system cannot detect. The system has no visibility into hydration status, medications, or subjective heat tolerance.

**Warning signs:**
- User replies saying "felt dizzy in sauna"
- Recommending sauna on red readiness days

**Prevention:**
1. **Only recommend on green/yellow readiness days.** Never on red.
2. **Only recommend on rest days or after strength training.** Not before strength (impairs performance).
3. **Add disclaimers:** "If you feel lightheaded, exit immediately. Hydrate before and after."
4. **Make it opt-in via config.yaml:** `sauna_enabled: true/false`. Default to false. User explicitly enables.
5. **Cap frequency:** Maximum 2-3 sessions per week.
6. **Include hydration cue:** "Drink 16oz water before sauna. Goal: 500ml+ during session."
7. **Do NOT recommend specific temperatures or durations** -- leave those to the user's judgment based on their sauna setup.

**Detection:** N/A -- sauna safety issues are not detectable from biometric data. Prevention is the only strategy.

**Phase:** Sauna logic is the simplest v2 feature. Can be added to the system prompt as a conditional recommendation with safety guardrails.

**Confidence:** MEDIUM -- sauna research supports benefits (Frontiers in Sports 2025), but individual contraindications are unknowable by the system.

---

### Pitfall 10: Claude Max Tokens Insufficient for Expanded Brief

**What goes wrong:** v1 uses `max_tokens: 1000`. v2 adds nutrition coaching (macro targets, yesterday's intake analysis), zone 2 cardio recommendations (HR range, duration, modality options), and sauna recommendations. The brief gets truncated mid-sentence because 1000 tokens is not enough.

**Why it happens:** Each new section adds ~100-200 tokens. Nutrition analysis with macro breakdown: ~150 tokens. Cardio recommendation with 3 modality options: ~100 tokens. Sauna: ~50 tokens. Total v2 brief needs ~1400-1800 tokens.

**Warning signs:**
- Brief text ends mid-word or mid-sentence
- Coaching note section is missing
- Body recomp section is truncated

**Prevention:**
1. **Increase `max_tokens` to 2000** in `config.yaml` (and update `config.py` default).
2. **Monitor actual token usage:** Log `response.usage.output_tokens` from each Claude call. If consistently >80% of max, increase the limit.
3. **Prioritize sections in system prompt:** Tell Claude to output sections in priority order (readiness, session, nutrition, recomp, cardio, coaching, sauna) so truncation cuts the least critical content.
4. **Cost impact:** Going from 1000 to 2000 tokens roughly doubles the Claude API cost per call. At Sonnet pricing (~$15/M output tokens), this is ~$0.03/day -> ~$0.06/day. Negligible.

**Detection:** Check if the Claude response ends with a complete section. If the last line doesn't look like a sentence ending (no period, no closing section), log a truncation warning.

**Phase:** Increase max_tokens before adding any new prompt sections. This is a 1-line config change.

**Confidence:** HIGH -- the math is straightforward.

---

### Pitfall 11: Fitbit API "nutrition" Scope Not Currently Authorized

**What goes wrong:** The existing Fitbit OAuth setup requested scopes for `heartrate`, `sleep`, `activity`, etc. but may not have included `nutrition`. Adding the nutrition scope requires re-authorizing the Fitbit OAuth tokens. The user must go through the consent flow again.

**Why it happens:** OAuth scopes are set at authorization time. You cannot add scopes to an existing token -- you must request a new token with the expanded scope set.

**Warning signs:**
- 403 "Insufficient scope" errors when calling `/foods/log/` endpoint
- Fitbit token works for HRV/sleep but fails for food data

**Prevention:**
1. **Check existing scopes:** Before building anything, inspect the current Fitbit token's scopes. The token response includes a `scope` field listing authorized scopes.
2. **Re-authorize with `nutrition` scope:** Update `fitbit_setup.py` to include `nutrition` in the scope list. Run the setup flow once.
3. **Document the migration:** Users upgrading from v1 to v2 need to re-authorize Fitbit. Include this in the v2 setup guide.
4. **If using Cronometer API instead:** This pitfall is irrelevant -- you won't need the Fitbit nutrition scope at all. But you'll need a new Cronometer API token.

**Detection:** Make a test API call to the food log endpoint immediately after the scope decision is made. Don't wait until the nutrition feature is built.

**Phase:** Must be resolved during nutrition data source selection, before building the nutrition feature.

**Confidence:** HIGH -- OAuth scope behavior is well-documented.

---

### Pitfall 12: Fitbit API Field Name Breaking Change (loggedFood vs logged_food)

**What goes wrong:** As of August 2025, Fitbit changed the JSON response key for food log entries from `loggedFood` (camelCase) to `logged_food` (snake_case). Code written against the documented API (which still shows `loggedFood`) will break when it encounters the actual response.

**Why it happens:** Fitbit API documentation is often behind actual API behavior. The field naming change was not announced in advance.

**Warning signs:**
- KeyError or missing data when parsing food log responses
- "No food logged" when user has food logged

**Prevention:**
1. **Handle both formats:** Check for both `loggedFood` and `logged_food` keys: `entry.get("loggedFood") or entry.get("logged_food", {})`.
2. **Add response shape validation:** Like the existing SEC-05 pattern in `data_fetchers.py`, validate the response structure before accessing nested keys.
3. **Log raw API responses** at DEBUG level during initial development so field name issues are immediately visible.

**Detection:** Write a test that calls the food log endpoint and asserts on the actual key names returned. Run this before building the parser.

**Phase:** Address during food log API integration. If using Cronometer API instead of Fitbit food logs, this pitfall is irrelevant.

**Confidence:** MEDIUM -- based on a single community report from August 2025. The change may have been reverted, or may only affect certain account types.

**Sources:**
- [Fitbit community: loggedFood changed to logged_food](https://community.fitbit.com/t5/Web-API-Development/Nutrition-log-loggedFood-changed-unexpectedly-to-logged-food/td-p/5772376)

---

## Minor Pitfalls

Mistakes that cause annoyance but are fixable without major rework.

---

### Pitfall 13: Reply Handler and Morning Brief Race Condition

**What goes wrong:** User replies to yesterday's brief at 8:25 AM. The reply handler starts processing. At 8:30 AM, the morning brief pipeline fires. Both processes hit Claude API simultaneously. Both try to send emails. User gets two emails within minutes -- the adjustment to yesterday's brief and today's new brief.

**Prevention:**
1. **Lock file:** Both processes check for a lock file (`/tmp/fitness_brief.lock`) before processing. If locked, queue and retry in 2 minutes.
2. **Time blackout:** The reply handler skips processing between 8:25-8:40 AM (morning brief window). Process queued replies after the brief completes.
3. **Thread separation:** Tag adjusted briefs with a different subject pattern so they don't confuse the user. Original: "Morning Training Brief -- Thursday, March 13". Adjusted: "Updated Brief -- Thursday, March 13".

**Phase:** Build the lock mechanism early in reply handler development.

**Confidence:** MEDIUM -- edge case but realistic for a single-user system.

---

### Pitfall 14: Claude Hallucinating Exercises in Adjusted Briefs

**What goes wrong:** User replies "swap squats for leg press." Claude generates an adjusted brief with leg press but also adds exercises not in the user's program (e.g., "add hip thrusts for glute activation"). The hallucination detection in v1 (`_validate_exercises` in `engine.py`) may not run on adjusted briefs if the reply handler bypasses the normal pipeline.

**Prevention:**
1. **Reuse the validation pipeline:** Adjusted briefs MUST pass through the same `generate_brief()` function with `valid_exercises` enforcement. Don't create a separate "quick adjustment" path that skips validation.
2. **Expanded exercise whitelist:** When processing adjustments, include both the current session's exercises AND any exercises from config.yaml that could be reasonable swaps. Maintain a `swap_candidates` list in config.
3. **Echo the constraint:** In the adjustment prompt to Claude, explicitly state: "Only use exercises from this list: [list]. Do not add exercises not on this list."

**Phase:** When building the adjustment flow, ensure it routes through existing validation.

**Confidence:** HIGH -- this is a known behavior pattern of Claude that the v1 codebase already addresses.

---

### Pitfall 15: Cardio Modality Recommendations Don't Match User's Equipment

**What goes wrong:** The system recommends "30 minutes on the rowing machine" but the user explicitly excluded rowing from their preferences. Or recommends "outdoor run" when it's raining/snowing.

**Prevention:**
1. **Config-driven modalities:** Already planned in PROJECT.md: treadmill, walking pad + weighted vest, outdoor run, elliptical, stairmaster. Store these in `config.yaml` under `cardio_modalities`.
2. **Weather-agnostic default:** Don't recommend outdoor activities as the primary option. List indoor options first, outdoor as "alternative if weather permits."
3. **Rotate modalities:** Track which modality was last recommended. Cycle through the list to add variety.

**Phase:** Add `cardio_modalities` to `config.yaml` schema during cardio feature implementation.

**Confidence:** HIGH -- straightforward configuration.

---

## Phase-Specific Warnings

| Phase Topic | Likely Pitfall | Severity | Mitigation |
|-------------|---------------|----------|------------|
| Nutrition data source selection | #2: Cronometer only syncs calories to Fitbit | CRITICAL | Test Fitbit food API first. Likely need Cronometer API or CSV. |
| Fitbit scope expansion | #11: Need `nutrition` scope re-auth | MODERATE | Re-run OAuth flow with expanded scopes. |
| Reply watcher architecture | #3: Batch-to-always-on shift | CRITICAL | Use polling via launchd, not long-running process. |
| Reply watcher core loop | #1: Infinite reply loop | CRITICAL | Label gating + Message-ID tracking + rate limiting. |
| Gmail read access | #4: OAuth scope expansion | MODERATE | Consider IMAP + App Password (simplest). |
| Reply parsing | #8: Resend vs free text ambiguity | MODERATE | Keyword detection first, Claude interpretation second. |
| Zone 2 HR calculation | #5: Method mismatch with Fitbit | MODERATE | Use Karvonen, show concrete HR numbers, cross-ref Fitbit zones. |
| Cardio scheduling | #6: Undermining strength recovery | MODERATE | Gate on green readiness, cap at 2/week, ramp up gradually. |
| Nutrition coaching | #7: Incomplete food data timing | MODERATE | Staleness threshold, show raw numbers, fallback to weekly avg. |
| Claude prompt expansion | #10: Max tokens too low | MINOR | Increase to 2000 before adding new sections. |
| Sauna recommendations | #9: Safety without visibility | MODERATE | Opt-in config, readiness gating, hydration cues. |
| Adjusted briefs | #14: Hallucinated exercises | MODERATE | Route through existing validation pipeline. |

## Top 5 Actions Before Building v2

1. **Test Cronometer-to-Fitbit macro sync** (#2) -- if macros are zero, the entire nutrition architecture changes. This is a 10-minute test that could save weeks of wasted work.
2. **Decide IMAP vs Gmail API for reading replies** (#4) -- IMAP+App Password is dramatically simpler. Gmail API gives you labels and Pub/Sub but adds OAuth complexity.
3. **Build the reply watcher as a separate polling script** (#3) -- not a long-running daemon, not bolted onto main.py. Launchd every 5 minutes.
4. **Implement infinite loop prevention from day 1** (#1) -- label gating, Message-ID tracking, rate limiting. Test by sending the system a reply and verifying it processes exactly once.
5. **Increase max_tokens to 2000** (#10) -- 1-line config change, do it before adding any new prompt sections.
