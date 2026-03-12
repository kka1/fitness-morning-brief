# Fitness Morning Brief

Automated daily pipeline that pulls health and workout data from Fitbit, Withings, and Strong, sends it to the Claude API, and emails a personalized training recommendation every morning.

## What You Get

A styled HTML email every morning with:

- **Readiness score** — HRV-based traffic light (green/yellow/red) adjusted by sleep quality
- **Today's workout** — exercise-by-exercise prescription with progressive overload targets computed from your actual logged performance
- **Daily nutrition targets** — training-day and rest-day calories, protein, hydration
- **Body recomp pulse** — weight/fat/muscle trends over the past 1-2 weeks
- **Coaching note** — specific to today's data, never generic

If any data source is down, the pipeline degrades gracefully using cached data and flags staleness in the email. The brief always sends.

## Data Sources

| Source | What it provides | Auth |
|--------|-----------------|------|
| **Fitbit** (Pixel Watch) | HRV, resting HR, sleep duration/stages/quality | OAuth 2.0 |
| **Withings** scale | Weight, body fat %, muscle mass | OAuth 2.0 |
| **Strong** app (via Google Drive) | Workout history, sets, weights, reps | CSV export → Drive |
| **Hevy** API (optional) | Same as Strong, but automated | API key |

## Quick Start

### 1. Clone and install

```bash
git clone https://github.com/kka1/fitness-morning-brief.git
cd fitness-morning-brief
pip install -r requirements.txt
```

Requires Python 3.10+.

### 2. Configure credentials

```bash
cp .env.example .env        # Fill in API keys and OAuth client IDs
cp config.example.yaml config.yaml  # Customize your profile and training program
```

**`.env`** holds secrets (API keys, OAuth client IDs/secrets, Gmail app password). **`config.yaml`** holds your profile (age, height, training experience), training program (exercises, sets, rep ranges, progression increments), and readiness thresholds.

### 3. Authorize OAuth services

Run each setup script once — they open your browser for consent and save tokens to your system keychain:

```bash
python fitbit_setup.py       # Fitbit (HRV, sleep, resting HR)
python withings_setup.py     # Withings (weight, body fat, muscle)
python google_setup.py       # Google (Drive for Strong CSV + Gmail)
```

### 4. Upload your Strong export

Export workout data from Strong (Profile → Settings → Export), upload the CSV to a Google Drive folder, and set `GOOGLE_DRIVE_FOLDER_ID` in `.env` to that folder's ID.

### 5. Run

```bash
# Full pipeline — generates brief and sends email
python main.py --brief --email

# Preview without sending (saves HTML to logs/dry_run/)
python main.py --brief --dry-run

# Just fetch biometrics (debug)
python main.py --fetch

# Just sync workouts
python main.py --sync-workouts
```

### 6. Schedule daily runs

```bash
# macOS (launchd — survives sleep/wake)
python setup_launchd.py install --time 07:00 --tz US/Central

# Or use the idempotent wrapper (safe to call on every wake/login)
python run_if_needed.py
```

## How It Works

```
main.py --brief --email
  ├── Fetch Fitbit biometrics (HRV, RHR, sleep)
  ├── Fetch Withings body composition (weight, fat %, muscle)
  ├── Sync workouts (Drive CSV → SQLite)
  ├── Compute readiness (HRV vs 14-day baseline + sleep modifier)
  ├── Determine today's session (A/B/C rotation, rest day logic)
  ├── Compute per-exercise progression targets (double progression)
  ├── Build Claude prompt (biometrics + history + targets)
  ├── Call Claude API → structured morning brief
  └── Format HTML email → send via Gmail SMTP
```

### Readiness Scoring

| HRV vs. 14-day avg | Status | Guidance |
|---------------------|--------|----------|
| > 105% | Green | Push hard — full volume |
| 85–105% | Yellow | Train as planned — maintain loads |
| < 85% | Red | Deload (~70% weight) or rest |

Sleep can downgrade one level: if sleep < 6h or efficiency < 75%, yellow → red.

### Progressive Overload (Double Progression)

Each exercise follows double progression logic based on your actual logged sets:

1. **Hit top of rep range** → increase weight by the configured increment, reset to min reps
2. **Within rep range** → repeat same weight, aim for +1 rep
3. **Stalled 3 sessions** (no weight or rep progress) → auto-deload 10% and rebuild

## Project Structure

```
fitness-morning-brief/
├── main.py                 # Pipeline orchestrator (CLI entry point)
├── config.py               # Loads .env + config.yaml, enforces file permissions
├── engine.py               # Readiness scoring, prompt building, Claude API
├── mailer.py               # HTML email formatting + SMTP sending
├── data_fetchers.py        # Fitbit + Withings API clients
├── workout_store.py        # SQLite persistence (workouts, biometrics, PRs)
├── workout_fetchers.py     # Hevy API + Strong CSV parser
├── drive_fetcher.py        # Google Drive CSV downloader
├── token_manager.py        # Secure token storage (system keychain)
├── fitbit_setup.py         # One-time Fitbit OAuth setup
├── withings_setup.py       # One-time Withings OAuth setup
├── google_setup.py         # One-time Google OAuth setup
├── setup_launchd.py        # Install/uninstall daily schedule (macOS)
├── run_if_needed.py        # Idempotent daily wrapper
├── test_e2e.py             # Black-box E2E tests
├── .env.example            # Secrets template
├── config.example.yaml     # Training program + thresholds template
├── requirements.txt        # Python dependencies
└── security_guide.md       # Credential rotation + account isolation guide
```

## Configuration

### User Profile (`config.yaml`)

```yaml
user_profile:
  age: 30
  gender: "female"
  height_cm: 160
  training_experience: "intermediate"

goal: "body recomposition"
training_days_per_week: 3
```

### Training Program (`config.yaml`)

Define your sessions with exercises, sets, rep ranges, and progression increments:

```yaml
sessions:
  1:
    name: "Full Body 1"
    exercises:
      - name: "Romanian Deadlift (Barbell)"
        sets: 2
        rep_range: "5-10"
        progression_lbs: 5
      - name: "Pull Up Negative"
        sets: 2
        rep_range: "5-8"
        progression_lbs: 0
        progression: "+1 rep"
  2:
    name: "Full Body 2"
    exercises: [...]
```

### Readiness Thresholds (`config.yaml`)

```yaml
hrv_baseline_days: 14
hrv_thresholds:
  green: 1.05
  yellow_low: 0.85

sleep_thresholds:
  min_hours: 6.0
  min_efficiency_pct: 75
```

## Security

- **Secrets** (`.env`, tokens) are gitignored and never committed
- **Tokens** stored in system keychain (macOS Keychain / Linux encrypted file)
- **File permissions** enforced to 600 (owner-only) on startup
- **Prompt injection** prevented — all user-sourced text (exercise names, workout notes) is sanitized before inclusion in Claude prompts
- **Pipeline timeout** — 180-second global alarm prevents zombie processes under cron/launchd
- See `security_guide.md` for credential rotation procedures and account isolation recommendations

## License

Private project. Not licensed for redistribution.
