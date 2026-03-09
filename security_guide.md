# Fitness Morning Brief -- Security Guide

This guide covers account isolation, credential rotation, OS-level hardening, and log hygiene for the Fitness Morning Brief pipeline. Follow these procedures to keep your deployment secure.

---

## 1. Account Isolation

### 1.1 Dedicated Google Account (SEC-09)

The pipeline accesses Google Drive (Strong CSV downloads), Gmail (email delivery), and Fitbit (biometrics via Google OAuth). Using a dedicated Google account -- separate from your personal account -- isolates all of this access.

**Why this matters:**
- If OAuth tokens are compromised, the attacker only sees fitness data, not personal email, photos, or documents.
- The Drive folder contains only Strong CSV exports -- no personal files.
- Gmail on this account sends and receives only pipeline emails.

**Setup steps:**

1. Create a new Google account (e.g., `yourname.fitness@gmail.com`).
2. Use this account for all pipeline OAuth consent flows: `google_setup.py`, Fitbit authorization, and Gmail App Password generation.
3. Upload Strong CSV exports to a dedicated folder on this account's Google Drive.
4. Set `EMAIL_ADDRESS` in `.env` to this dedicated address.
5. If you want briefs delivered to your personal inbox, set up Gmail forwarding from the dedicated account.

**Result:** All OAuth tokens, Drive files, and email traffic are confined to an account that contains nothing but fitness pipeline data.

### 1.2 Drive Scope Rationale (SEC-10)

The pipeline uses the `drive.readonly` OAuth scope. A narrower scope (`drive.file`) exists but is **not appropriate** for this workflow.

**Why `drive.file` does not work:**
- `drive.file` only grants access to files the app itself created or that the user explicitly opened through a Google Picker widget.
- The user uploads Strong CSV exports via the Drive web UI or mobile app. These user-uploaded files are invisible to an app with `drive.file` scope.
- Switching to `drive.file` would break the CSV download workflow entirely.

**Why `drive.readonly` is acceptable here:**
- The dedicated Google account (section 1.1) contains only fitness CSVs and pipeline-related files.
- `drive.readonly` on a dedicated account exposes the same data that `drive.file` would on a personal account -- just fitness exports.
- Account isolation provides equivalent security without breaking functionality.

**No code change is needed.** The current scope in `google_setup.py` is correct:
```python
SCOPES = "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/gmail.send"
```

### 1.3 Withings Developer App Isolation (SEC-11)

Register your Withings developer application under a separate email address -- not the same email you use to log into the Withings app or view your health data.

**Why this matters:**
- If developer app credentials (`WITHINGS_CLIENT_ID`, `WITHINGS_CLIENT_SECRET`) are compromised, the attacker cannot also log into your Withings account to view or modify your health data.
- The developer portal and the consumer Withings app are separate systems with separate logins.

**Setup steps:**

1. Go to [developer.withings.com](https://developer.withings.com).
2. Register using a different email than your Withings consumer account (e.g., use the dedicated Google account from section 1.1, or a separate developer email).
3. Create an application and note the `client_id` and `client_secret`.
4. Store these in `.env`:
   ```
   WITHINGS_CLIENT_ID=your_client_id
   WITHINGS_CLIENT_SECRET=your_client_secret
   ```
5. Run `python withings_setup.py` to complete OAuth authorization (this authorizes the developer app to access your consumer Withings data).

---

## 2. Credential Rotation (SEC-12)

### 2.1 Rotation Schedule

Rotate all credentials on a quarterly basis (every 3 months). Set a recurring calendar reminder with the subject "Rotate Fitness Brief credentials" that includes a link to this guide.

**Rotation order:** Rotate credentials one service at a time. Verify each service works before moving to the next. This makes it easy to identify which rotation caused an issue.

### 2.2 Anthropic API Key

1. Go to [console.anthropic.com/settings/keys](https://console.anthropic.com/settings/keys).
2. Click "Create Key" to generate a new API key.
3. Copy the new key (it is only shown once).
4. Update `.env`:
   ```
   ANTHROPIC_API_KEY=your-new-api-key-here
   ```
5. Verify the new key works:
   ```bash
   python main.py --brief --dry-run
   ```
   Confirm that the Claude API returns a valid brief.
6. Return to the Anthropic console and delete the old key.

### 2.3 Google OAuth Client Secret

1. Go to [Google Cloud Console](https://console.cloud.google.com) > APIs & Services > Credentials.
2. Find your OAuth 2.0 Client ID and click "Reset Secret."
3. Copy the new client secret.
4. Update `.env`:
   ```
   GOOGLE_CLIENT_SECRET=new-secret-here
   ```
5. Delete the Google tokens from `token_store.json` (remove the `"google"` key) to force re-authorization.
6. Re-run the setup flow:
   ```bash
   python google_setup.py
   ```
   Complete the browser consent flow when prompted.
7. Verify Drive access works:
   ```bash
   python drive_fetcher.py
   ```
   Confirm it lists or downloads a CSV from your Drive folder.

### 2.4 Google OAuth Refresh Token (Re-consent)

The `google_setup.py` script uses `prompt=consent`, which forces Google to issue a new refresh token every time the setup flow runs. This means:

- After rotating the client secret (section 2.3), re-running `google_setup.py` automatically issues a fresh refresh token.
- You do not need to manually revoke or rotate the refresh token separately.
- The new refresh token is saved to `token_store.json` under the `"google"` key.

### 2.5 Withings OAuth Client Secret

1. Go to [developer.withings.com](https://developer.withings.com) > Dashboard > Your App.
2. Regenerate the client secret.
3. Copy the new secret.
4. Update `.env`:
   ```
   WITHINGS_CLIENT_SECRET=new-secret-here
   ```
5. Re-run the Withings setup to re-authorize with the new secret:
   ```bash
   python withings_setup.py
   ```
   Complete the browser consent flow when prompted.
6. Verify Withings data is accessible by running the pipeline:
   ```bash
   python main.py --brief --dry-run
   ```
   Confirm weight/body fat data appears in the output.

### 2.6 Gmail App Password

1. Sign into the dedicated Google account at [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords).
2. Delete the old app password entry for this pipeline.
3. Generate a new app password (select "Mail" and your device type).
4. Copy the 16-character password.
5. Update `.env`:
   ```
   GMAIL_APP_PASSWORD=new-password-here
   ```
6. Verify email delivery:
   ```bash
   python main.py --brief --email
   ```
   Confirm the brief email arrives in your inbox.

### 2.7 Token Revocation (Optional Cleanup)

After rotating credentials, you can optionally revoke old tokens for defense in depth. This is not required since generating new credentials implicitly invalidates old sessions for most services.

- **Google:** Send a POST request to revoke the old refresh token:
  ```bash
  curl -X POST "https://oauth2.googleapis.com/revoke?token=OLD_REFRESH_TOKEN"
  ```
- **Withings:** Re-running `withings_setup.py` inherently invalidates the old refresh token (Withings only allows one active refresh token per user-app pair).
- **Anthropic:** Deleting the old key in the console (step 6 in section 2.2) is sufficient.

---

## 3. Dedicated OS User (SEC-14)

### 3.1 When to Use

- **Recommended** for shared machines or servers where multiple users have login access. A dedicated OS user ensures the pipeline runs with minimal permissions and cannot access other users' files.
- **Optional** for personal-use Macs where you are the sole user. On a single-user machine, file permissions on `.env` and `token_store.json` (`chmod 600`) provide adequate protection.

**Benefit:** Process isolation. The pipeline's cron/launchd job runs under a separate user account, so even if the pipeline code is compromised, the attacker cannot access your home directory, browser sessions, or SSH keys.

### 3.2 macOS Setup Procedure

1. **Create a non-admin, no-login user:**
   ```bash
   sudo sysadminctl -addUser fitness_brief \
     -fullName "Fitness Brief Service" \
     -password "$(openssl rand -base64 32)" \
     -shell /usr/bin/false
   ```
   The random password is intentional -- no one needs to log in interactively.

2. **Lock the account to prevent interactive login:**
   ```bash
   sudo pwpolicy -u fitness_brief -setpolicy "isDisabled=1"
   ```

3. **Copy project files and set ownership:**
   ```bash
   sudo mkdir -p /Users/fitness_brief/fitness-brief
   sudo cp -R /path/to/your/fitness-brief/ /Users/fitness_brief/fitness-brief/
   sudo chown -R fitness_brief:staff /Users/fitness_brief/fitness-brief
   sudo chmod 700 /Users/fitness_brief/fitness-brief
   sudo chmod 600 /Users/fitness_brief/fitness-brief/.env
   sudo chmod 600 /Users/fitness_brief/fitness-brief/token_store.json
   ```

4. **Create a LaunchDaemon** (not LaunchAgent -- daemons run without a user session):

   Create `/Library/LaunchDaemons/com.fitness-brief.pipeline.plist`:
   ```xml
   <?xml version="1.0" encoding="UTF-8"?>
   <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
     "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
   <plist version="1.0">
   <dict>
     <key>Label</key>
     <string>com.fitness-brief.pipeline</string>
     <key>UserName</key>
     <string>fitness_brief</string>
     <key>ProgramArguments</key>
     <array>
       <string>/usr/bin/python3</string>
       <string>/Users/fitness_brief/fitness-brief/main.py</string>
       <string>--brief</string>
       <string>--email</string>
     </array>
     <key>WorkingDirectory</key>
     <string>/Users/fitness_brief/fitness-brief</string>
     <key>StartCalendarInterval</key>
     <dict>
       <key>Hour</key>
       <integer>13</integer>
       <key>Minute</key>
       <integer>0</integer>
     </dict>
     <key>StandardOutPath</key>
     <string>/Users/fitness_brief/fitness-brief/logs/launchd_stdout.log</string>
     <key>StandardErrorPath</key>
     <string>/Users/fitness_brief/fitness-brief/logs/launchd_stderr.log</string>
   </dict>
   </plist>
   ```

5. **Load the daemon:**
   ```bash
   sudo launchctl load /Library/LaunchDaemons/com.fitness-brief.pipeline.plist
   ```

### 3.3 Caveats

- **No Keychain access.** The dedicated user has no login session, so macOS Keychain is unavailable. All credentials must be stored in `.env` and `token_store.json` with `chmod 600` permissions.
- **Updates require sudo.** To modify files owned by `fitness_brief`, you must use `sudo` or temporarily change ownership.
- **UID assignment is automatic.** On modern macOS, `sysadminctl` assigns the next available UID. Custom UIDs via the `-UID` flag may be ignored.
- **OAuth re-consent requires temporary access.** When rotating credentials (section 2), you may need to temporarily run setup scripts as your main user, then copy updated tokens to the dedicated user's directory.

---

## 4. Log Hygiene (SEC-15)

### 4.1 How It Works (Already Implemented)

The pipeline uses Python's `TimedRotatingFileHandler` for automatic log rotation and deletion. This is configured in `main.py`'s `setup_logging()` function:

- **Rotation frequency:** Daily (at midnight).
- **Retention period:** Controlled by `log_retention_days` in `config.yaml` (default: 30 days).
- **Automatic deletion:** The handler automatically removes log files older than the retention period. No cron job or manual cleanup is needed.
- **Log directory:** Specified by `log_dir` in `config.yaml` (default: `logs/`).

### 4.2 Relevant Code (main.py)

The logging setup in `main.py` (`setup_logging` function, lines 24-62):

```python
fh = TimedRotatingFileHandler(
    filename=str(Path(log_dir) / "pipeline.log"),
    when="midnight",
    interval=1,
    backupCount=retention_days,  # from config.yaml, default 30
    encoding="utf-8",
)
```

The `backupCount` parameter controls how many rotated files are kept. When a new rotation occurs and the count exceeds `backupCount`, the oldest file is deleted.

Configuration in `config.py` (lines 137-139):

```python
_logging = _program.get("logging", {})
LOG_RETENTION_DAYS: int = _logging.get("retention_days", 30)
LOG_DIR: str = str(_PROJECT_ROOT / _logging.get("log_dir", "logs"))
```

### 4.3 Verifying Log Rotation

To confirm log rotation is working correctly:

1. **List current log files:**
   ```bash
   ls -la logs/
   ```
   You should see `pipeline.log` (current) and rotated files named `pipeline.log.YYYY-MM-DD`.

2. **Count rotated files:**
   ```bash
   ls logs/pipeline.log.* 2>/dev/null | wc -l
   ```
   The count should never exceed the `backupCount` value (default: 30).

3. **Check the oldest rotated file:**
   ```bash
   ls -t logs/pipeline.log.* 2>/dev/null | tail -1
   ```
   Its date should be no more than `retention_days` days ago.

4. **Change retention period:** Edit `config.yaml`:
   ```yaml
   logging:
     retention_days: 14  # reduce to 14 days
     log_dir: logs
   ```

### 4.4 Why This Matters

- **PII in logs.** Pipeline logs contain personal health data: HRV readings, resting heart rate, sleep scores, weight, body fat percentage, and workout details.
- **Auto-deletion prevents accumulation.** Without rotation, logs would grow indefinitely, storing months or years of health data on disk.
- **30-day default balances debugging and privacy.** Thirty days provides enough history to diagnose intermittent issues (API failures, data gaps) without long-term exposure of personal health metrics.
- **No manual intervention required.** The `TimedRotatingFileHandler` handles deletion automatically as part of each log rotation event.
