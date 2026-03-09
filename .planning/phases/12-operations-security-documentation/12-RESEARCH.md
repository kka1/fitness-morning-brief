# Phase 12: Operations Security & Documentation - Research

**Researched:** 2026-03-09
**Domain:** OAuth scope narrowing, credential rotation, log hygiene, account isolation (macOS)
**Confidence:** MEDIUM (drive.file scope has a critical compatibility issue requiring user decision)

## Summary

This phase covers six security gaps: narrowing Google Drive OAuth scope, documenting account isolation, credential rotation guidance, dedicated OS user for scheduling, and log auto-deletion. Research uncovered that **the `drive.file` scope narrowing has a critical breaking change** -- it cannot access files uploaded by the user via the web interface, only files created or opened by the app itself. This means the current workflow (user uploads Strong CSV to a Drive folder, app lists and downloads it) would break with `drive.file`. The remaining requirements (log rotation, credential rotation docs, account isolation docs, dedicated OS user) are straightforward documentation and configuration tasks.

**Primary recommendation:** Proceed with `drive.file` scope but acknowledge that the user must use Google Picker or open the CSV through the app for it to gain access. Alternatively, the planner should flag this tradeoff for the user to confirm before implementing the scope change.

## Standard Stack

No new libraries needed. This phase is primarily documentation and configuration changes.

### Core (already in project)
| Library | Version | Purpose | Status |
|---------|---------|---------|--------|
| `logging.handlers.TimedRotatingFileHandler` | stdlib | 30-day log auto-deletion | Already implemented in `main.py` |
| `requests` | existing | OAuth token operations | Already used |

### Tools (documentation references)
| Tool | Purpose | When Referenced |
|------|---------|----------------|
| `sysadminctl` | macOS user creation CLI | Dedicated OS user setup docs |
| `launchd` plist | Service scheduling | Already decided (prior phases) |
| Google Cloud Console | OAuth scope configuration | Scope narrowing docs |
| Anthropic Console | API key regeneration | Credential rotation docs |
| Withings Developer Portal | App credential management | Credential rotation docs |

## Architecture Patterns

### Pattern 1: Credential Rotation Documentation Structure

**What:** A `security_guide.md` file with per-service rotation instructions.
**When to use:** This is the deliverable for SEC-12.

Structure:
```
security_guide.md
  1. Account Isolation
     - Dedicated Google account setup
     - Withings developer app under separate email
  2. Credential Rotation (per service)
     - Anthropic API key
     - Google OAuth client credentials
     - Google OAuth refresh token (re-consent)
     - Withings OAuth client credentials
     - Withings refresh token
     - Gmail App Password
  3. Dedicated OS User
     - macOS user creation
     - launchd plist under that user
     - File permissions
  4. Log Hygiene
     - How rotation works
     - Verifying old logs are deleted
```

### Pattern 2: Google Drive Scope Change (code + re-consent)

**What:** Change `google_setup.py` SCOPES constant from `drive.readonly` to `drive.file`, then re-run OAuth flow.
**Critical caveat:** With `drive.file`, the app can ONLY access files it created or that the user explicitly opened/shared via Google Picker. Files uploaded by the user through the Drive web UI will NOT be visible to the app.

Current code in `google_setup.py` line 22:
```python
SCOPES = "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/gmail.send"
```

Change to:
```python
SCOPES = "https://www.googleapis.com/auth/drive.file https://www.googleapis.com/auth/gmail.send"
```

Then user must re-run `python google_setup.py` to trigger re-consent.

### Pattern 3: Dedicated macOS User for launchd

**What:** Create a non-admin, no-login macOS user to run the pipeline via launchd.
**How:**
```bash
# Create user (requires admin/sudo)
sudo sysadminctl -addUser fitness_brief -fullName "Fitness Brief Service" -password "" -shell /usr/bin/false

# The user's home directory is auto-provisioned at /Users/fitness_brief
# Copy project files there and set ownership
sudo cp -R /path/to/fitness-brief /Users/fitness_brief/fitness-brief
sudo chown -R fitness_brief:staff /Users/fitness_brief/fitness-brief
```

launchd plist uses `UserName` key:
```xml
<key>UserName</key>
<string>fitness_brief</string>
```

**Note:** LaunchDaemons (in `/Library/LaunchDaemons/`) run as root by default but can specify UserName. LaunchAgents (in `~/Library/LaunchAgents/`) run as the logged-in user. For a dedicated user, use a LaunchDaemon with UserName key.

### Anti-Patterns to Avoid
- **Sharing OAuth credentials between personal and service accounts:** Each account should have its own OAuth consent and tokens.
- **Using `drive` (full access) scope:** This is a restricted scope requiring Google verification. `drive.readonly` is sensitive but passable; `drive.file` is non-sensitive.
- **Hardcoding rotation dates:** Use documentation reminders (calendar events), not code-level expiration checks for credential rotation.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Log auto-deletion | Custom cleanup script | `TimedRotatingFileHandler(backupCount=30)` | Already implemented; stdlib handles edge cases |
| macOS user creation | Manual `dscl` commands | `sysadminctl -addUser` | Apple's recommended tool since macOS 10.13 |
| Token revocation | Custom revocation endpoint | Google/Withings revocation endpoints | Standard OAuth2 revocation URLs exist |
| Credential rotation reminders | In-app expiry tracking | Calendar reminders + documented procedure | Simpler, more reliable for single-user project |

## Common Pitfalls

### Pitfall 1: drive.file Scope Breaks Existing CSV Download Workflow
**What goes wrong:** After narrowing to `drive.file`, the app can no longer list or download CSVs that the user uploaded to Drive via the web interface. The `files.list` API call returns empty results because the app never "created or opened" those files.
**Why it happens:** `drive.file` is a per-file consent model. Only files the app creates, or files the user explicitly opens with the app (via Google Picker API), are accessible.
**How to avoid:** Two options:
  1. Keep `drive.readonly` but document why (acceptable for a personal-use project with a dedicated Google account)
  2. Switch to `drive.file` but change the upload workflow so the app creates/uploads the file (e.g., user copies CSV to a local path, app uploads it to Drive, then app can access it)
**Warning signs:** After scope change, `download_latest_csv()` returns `False` with empty files list.

### Pitfall 2: Google OAuth Re-consent Loses Refresh Token
**What goes wrong:** When changing scopes, user must re-consent. If `prompt=consent` is not set, Google may not return a new refresh_token.
**Why it happens:** Google only returns refresh_token on first consent or when explicitly forced.
**How to avoid:** The existing `google_setup.py` already has `"prompt": "consent"` (line 71), so this is handled.

### Pitfall 3: macOS Dedicated User Cannot Access Keychain
**What goes wrong:** A headless service user created with `/usr/bin/false` shell cannot access macOS Keychain for credential storage.
**Why it happens:** Keychain access requires a login session.
**How to avoid:** Store credentials in `.env` and `token_store.json` files with restrictive permissions (`chmod 600`), not in Keychain. This project already uses file-based credential storage.

### Pitfall 4: sysadminctl UID Assignment
**What goes wrong:** The `-UID` parameter is silently ignored in recent macOS versions, so the assigned UID may not be a "service account" UID (below 500).
**Why it happens:** Apple deprecated custom UID assignment.
**How to avoid:** Accept the auto-assigned UID. The user account will still be non-admin and no-login. Hide from login screen by setting UID < 500 manually via `dscl` if cosmetically important.

### Pitfall 5: Log Rotation File Naming
**What goes wrong:** If `backupCount` is changed or interval is modified, old log files with different naming patterns may not be cleaned up.
**Why it happens:** `TimedRotatingFileHandler` uses the interval to determine which files match the rotation pattern for deletion.
**How to avoid:** Keep the rotation config consistent (daily, 30 backups). Document the config in `security_guide.md` so it's not accidentally changed.

## Code Examples

### Changing Google Drive Scope in google_setup.py
```python
# Before (current - sensitive scope, full read access to all Drive files)
SCOPES = "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/gmail.send"

# After (non-sensitive scope, app-created/opened files only)
SCOPES = "https://www.googleapis.com/auth/drive.file https://www.googleapis.com/auth/gmail.send"
```

### Verifying Log Rotation Config (already in main.py lines 45-52)
```python
# Source: main.py (already implemented)
fh = TimedRotatingFileHandler(
    filename=str(Path(log_dir) / "pipeline.log"),
    when="midnight",
    interval=1,
    backupCount=retention_days,  # Default 30 from config.py
    encoding="utf-8",
)
```

### Creating Dedicated macOS User
```bash
# Create non-admin, no-login user
sudo sysadminctl -addUser fitness_brief \
  -fullName "Fitness Brief Service" \
  -password "$(openssl rand -base64 32)" \
  -shell /usr/bin/false

# Lock the account (prevent interactive login)
sudo pwpolicy -u fitness_brief -setpolicy "isDisabled=1"

# Set file permissions
sudo chown -R fitness_brief:staff /path/to/fitness-brief/
sudo chmod 700 /path/to/fitness-brief/
sudo chmod 600 /path/to/fitness-brief/.env
sudo chmod 600 /path/to/fitness-brief/token_store.json
```

### Credential Rotation: Anthropic API Key
```
1. Go to console.anthropic.com/settings/keys
2. Click "Create Key" to generate a new key
3. Update .env: ANTHROPIC_API_KEY=sk-ant-new-key-here
4. Test: python main.py --dry-run
5. Delete the old key in the Anthropic console
```

### Credential Rotation: Google OAuth (re-consent flow)
```
1. Go to console.cloud.google.com > APIs & Services > Credentials
2. For the OAuth 2.0 Client ID, click "Reset Secret"
3. Update .env: GOOGLE_CLIENT_SECRET=new-secret-here
4. Re-run: python google_setup.py (triggers full re-consent)
5. Verify: python drive_fetcher.py (downloads test CSV)
```

### Credential Rotation: Withings OAuth
```
1. Go to developer.withings.com > Dashboard > Your App
2. Regenerate client secret
3. Update .env: WITHINGS_CLIENT_SECRET=new-secret-here
4. Re-run: python withings_setup.py (triggers re-consent)
5. Verify: python main.py --fetch (if Withings data appears, tokens work)
```

### Credential Rotation: Gmail App Password
```
1. Go to myaccount.google.com/apppasswords
2. Delete old app password
3. Generate new app password
4. Update .env: GMAIL_APP_PASSWORD=new-password-here
5. Test: python main.py --brief --email (sends test email)
```

### Token Revocation (Google)
```python
# Revoke Google OAuth tokens (for cleanup or rotation)
import requests
requests.post(
    "https://oauth2.googleapis.com/revoke",
    params={"token": refresh_token},
    headers={"Content-Type": "application/x-www-form-urlencoded"},
)
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `drive.readonly` (sensitive) | `drive.file` (non-sensitive) | Google recommendation since 2023 | Simpler OAuth verification, but per-file access model |
| `dscl` for macOS user mgmt | `sysadminctl` | macOS 10.13+ (2017) | Apple-recommended, auto-provisions home dir |
| Manual log cleanup scripts | `TimedRotatingFileHandler` | Python stdlib (long-standing) | Zero-maintenance rotation |

## Open Questions

1. **drive.file scope compatibility with current workflow**
   - What we know: `drive.file` scope will break the current `drive_fetcher.py` workflow because user-uploaded CSVs in a Drive folder are not "app-created or app-opened" files.
   - What's unclear: Whether the user is willing to accept a workflow change (e.g., use the app to upload CSVs, or use Google Picker).
   - Recommendation: **FLAG THIS FOR USER DECISION.** Options:
     - (A) Keep `drive.readonly` on a dedicated Google account (acceptable security: isolated account limits blast radius)
     - (B) Switch to `drive.file` but change the upload workflow (user runs a local script to upload CSV, which makes the app the "creator")
     - (C) Switch to `drive.file` and skip Drive entirely (user puts CSV at a local path, no Drive API needed)
   - The planner should present these options as a decision point in the plan.

2. **Dedicated OS user practical value**
   - What we know: Creating a `fitness_brief` macOS user with no-login shell provides process isolation.
   - What's unclear: For a single-user personal project on a personal Mac, the operational overhead (sudo for updates, file permission management) may outweigh the security benefit.
   - Recommendation: Document the procedure but mark it as "recommended for shared machines" and "optional for personal use."

3. **Withings credential rotation**
   - What we know: Withings allows regenerating client secrets via the developer portal.
   - What's unclear: The exact UI steps (developer portal changes frequently). Withings documentation is sparse on credential management.
   - Recommendation: Write generic steps with LOW confidence; the user should verify against the current portal UI.

## Sources

### Primary (HIGH confidence)
- [Google Drive API Scopes](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) - drive.file vs drive.readonly behavior
- [Python logging.handlers docs](https://docs.python.org/3/library/logging.handlers.html) - TimedRotatingFileHandler backupCount behavior
- [Anthropic API Key Best Practices](https://support.claude.com/en/articles/9767949-api-key-best-practices-keeping-your-keys-safe-and-secure) - rotation guidance
- [Apple Creating Launch Daemons](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html) - UserName key in plists

### Secondary (MEDIUM confidence)
- [sysadminctl Man Page](https://ss64.com/mac/sysadminctl.html) - macOS user creation
- [Google OAuth Best Practices](https://developers.google.com/identity/protocols/oauth2/resources/best-practices) - token revocation
- [launchd Tutorial](https://www.launchd.info/) - daemon vs agent, UserName key
- [Google Issue Tracker: drive.file on shared folder](https://issuetracker.google.com/issues/330555392) - confirms drive.file limitations

### Tertiary (LOW confidence)
- [rclone Drive docs](https://rclone.org/drive/) - confirms drive.file cannot see web-uploaded files (community source)
- Withings developer portal - credential rotation steps (not verified against current UI)

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - no new libraries, all stdlib/existing
- Architecture (docs structure): HIGH - straightforward documentation task
- drive.file scope change: MEDIUM - technically clear but has breaking compatibility issue requiring user decision
- Dedicated OS user: MEDIUM - procedure is documented but UID assignment quirk on modern macOS
- Credential rotation docs: MEDIUM - Anthropic/Google well-documented, Withings sparse
- Log auto-deletion: HIGH - already implemented, just needs documentation

**Research date:** 2026-03-09
**Valid until:** 2026-04-09 (stable domain, 30 days)
