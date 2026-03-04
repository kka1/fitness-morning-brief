# Domain Pitfalls

**Project:** Fitness Morning Brief
**Researched:** 2026-03-04

---

## Critical Pitfalls

### Pitfall 1: Google Health Connect Is NOT a Cloud REST API

**What goes wrong:** The CLAUDE.md references a "Google Health Connect REST API" -- this does not exist. Health Connect is an on-device Android API only. There is no server-side REST endpoint.

**Consequences:** The entire HRV/sleep/RHR pipeline as designed will not work from a Python cron job.

**Prevention:**
- **Option A (Recommended):** Use Google Fit REST API (`fitness.googleapis.com`) -- Pixel Watch syncs to Google Fit cloud
- **Option B:** On-device bridge (Tasker/Android app reads Health Connect → pushes to Google Sheets/Firebase)
- **Verify:** Check if Google Fit REST API still works as of March 2026

**Phase impact:** **Phase 1 blocker.** Must be resolved before any other work.

---

### Pitfall 2: Withings OAuth Token Expiry Cascade

**What goes wrong:** Withings access tokens expire ~3 hours. Refresh tokens are single-use. If script crashes after receiving new tokens but before saving them → permanent auth loss.

**Prevention:**
- Write new tokens to disk IMMEDIATELY upon receiving, before any other processing
- Use atomic file writes (write to temp file, then `os.rename()`)
- Store token history (keep last 3 refresh tokens for debugging)
- Add "token age" check: proactively refresh before expiry, not on 401

**Phase impact:** Must be addressed in data fetcher implementation.

---

### Pitfall 3: HRV Readiness Scoring With Insufficient Baseline

**What goes wrong:** 7-day rolling average is noisy during first month. System produces wildly inaccurate readiness scores early on. User loses trust.

**Prevention:**
- **Cold start:** First 14 days → always output "yellow" with note "Baseline building"
- Use 14-day rolling average (not 7-day) for readiness classification
- Check coefficient of variation -- if CV >15%, baseline is unstable
- Handle missing days in rolling average (don't distort it)

**Phase impact:** Build cold-start logic in readiness engine before going live.

---

### Pitfall 4: Strong CSV Export Quirks

**What goes wrong:**
- Full history exported every time (not incremental) → growing file
- Exercise names are free text ("Bench Press" vs "BB Bench" vs "Flat Bench")
- No unit indicator in CSV (kg or lbs depends on app settings)
- Notes fields can contain commas, breaking naive parsing
- Sets with 0 reps (failed sets) may not be marked distinctly

**Prevention:**
- Use Python's `csv` module (handles quoted fields correctly)
- Deduplicate by date + workout name + exercise + set order
- Build exercise name normalization map (user-maintained)
- Configure units in `config.py` (don't guess)
- Cache parsed data in SQLite -- only re-parse if CSV has changed

**Phase impact:** Build CSV parser with normalization from the start.

---

## Moderate Pitfalls

### Pitfall 5: Claude Produces Generic or Unsafe Recommendations

**What goes wrong:**
- Ignores data, gives boilerplate ("listen to your body")
- Recommends +5lb on isolation exercises (25% increase on lateral raises)
- Hallucinates exercises not in user's program
- Response exceeds 1000 max_tokens, gets cut off

**Prevention:**
- Pin Claude to data: "You MUST reference specific numbers from the biometric data"
- Provide exercise whitelist: "Only prescribe exercises from this list"
- Pre-compute overload targets in `engine.py`, pass as constraints to Claude
- Increase max_tokens to 1500-2000
- Specify exact output sections in system prompt

---

### Pitfall 6: Gmail API OAuth 7-Day Token Expiry

**What goes wrong:** Apps in "testing" mode have 7-day token expiry for sensitive scopes (`gmail.send`). Tokens break weekly.

**Prevention:**
- **Consider SMTP with App Password** instead of Gmail API for sending (simpler, never expires)
- If using API: use "Internal" app type (requires Google Workspace)
- Service accounts do NOT work for Gmail consumer accounts

**Phase impact:** Decide SMTP vs API early.

---

### Pitfall 7: Cron Job Silent Failures

**What goes wrong:** Script fails at 7 AM. Nobody knows. No email arrives.

**Prevention:**
- Wrap `main.py` in try/except that sends FAILURE notification email
- Write heartbeat timestamp file on every successful run
- Use `launchd` on macOS instead of cron (handles machine sleep, better logging)
- **Log everything** to rotating file

**Phase impact:** Build monitoring in Phase 1, not later.

---

### Pitfall 8: Token Store Corruption

**What goes wrong:** Single `token_store.json` for all providers. Interrupted write corrupts ALL tokens.

**Prevention:**
- Separate token files per provider: `google_tokens.json`, `withings_tokens.json`
- Atomic writes: write to temp file, then `os.replace()`
- Backup before write (keep `.bak` file)

---

### Pitfall 9: Withings Data Format Quirks

**What goes wrong:** Withings returns weight as `{"value": 7245, "unit": -2}` meaning 72.45 kg. Ignoring `unit` field → 7245 kg displayed.

**Prevention:**
- Always apply: `actual_value = value * (10 ** unit)`
- Filter by `category == 1` (exclude user goals/targets)
- Group by `grpid` to associate weight + fat + muscle from same weigh-in
- Sanity-check: weight 40-200 kg, body fat 3-50%, muscle 20-80 kg

---

### Pitfall 10: Google Drive CSV Polling Race Conditions

**What goes wrong:** File still uploading when script reads it (truncated). User forgets to export (stale data used silently).

**Prevention:**
- Fetch once at pipeline run time, not continuous polling
- Add staleness check: if CSV >7 days old, flag in email
- Check file size twice with short delay to detect upload-in-progress

---

### Pitfall 11: Timezone Confusion

**What goes wrong:** Sources use different timezones (Withings: UTC epoch, Strong CSV: local time, Google Fit: varies). CST/CDT transition breaks cron timing.

**Prevention:**
- Store and process everything in UTC internally
- Use `zoneinfo.ZoneInfo("America/Chicago")` for display
- Use `launchd` (macOS) or systemd timer with timezone awareness

---

### Pitfall 13: Progressive Overload Logic Too Simplistic

**What goes wrong:** +5lb on squat is fine; +5lb on lateral raise is 33% increase. Failed sets shouldn't trigger weight increase.

**Prevention:**
- Categorize exercises: compound vs isolation
- Use rep-range logic: hit top of range for all sets → increase weight
- Detect plateaus (3+ sessions at same weight/reps)
- Pre-compute progression in `engine.py`, pass to Claude as constraints

---

## Phase-Specific Warnings

| Phase | Likely Pitfall | Mitigation |
|-------|---------------|------------|
| Health data access | #1: HC is not REST API | Verify API method FIRST. May need architecture change. |
| OAuth + credentials | #6: Gmail 7-day expiry; #2: Withings cascade; #8: Corruption | SMTP for Gmail. Atomic writes. Separate files. |
| Data fetchers | #4: CSV parsing; #9: Withings format; #10: Drive race | Normalization map. Unit conversion. Staleness checks. |
| Readiness engine | #3: Bad baseline; #13: Simplistic overload | 14-day cold start. Exercise categorization. |
| Claude + email | #5: Generic recs; #12: Formatting | Pin to numbers. Pre-compute overload. |
| Operations | #7: Silent failures; #11: Timezone | launchd on macOS. Heartbeat monitoring. UTC internal. |

## Top 5 Actions

1. **Validate Health Connect API access** (#1) -- architecture depends on this
2. **Use SMTP instead of Gmail API** (#6) -- eliminates most frequent failure
3. **Implement atomic token storage** (#2, #8) -- prevents silent permanent auth loss
4. **Build monitoring from Day 1** (#7) -- pipeline without monitoring = pipeline you'll abandon
5. **Cold-start the readiness engine** (#3) -- don't let bad early recs erode trust
