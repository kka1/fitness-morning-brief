"""Centralized config loading from .env and config.yaml."""

import os
import stat
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# SEC-07: Absolute path resolution for cron/launchd compatibility
# ---------------------------------------------------------------------------
_PROJECT_ROOT = Path(__file__).parent.resolve()


# ---------------------------------------------------------------------------
# SEC-02: File permission hardening (chmod 600 on sensitive files)
# ---------------------------------------------------------------------------

def enforce_file_permissions() -> None:
    """Set chmod 600 (owner-only read/write) on sensitive files if they exist."""
    sensitive_files = [
        _PROJECT_ROOT / ".env",
        _PROJECT_ROOT / "token_store.json",
        _PROJECT_ROOT / "credentials.json",
    ]
    for filepath in sensitive_files:
        if filepath.exists():
            current_mode = os.stat(filepath).st_mode & 0o777
            if current_mode != 0o600:
                os.chmod(filepath, stat.S_IRUSR | stat.S_IWUSR)


enforce_file_permissions()

# ---------------------------------------------------------------------------
# 1. Load .env
# ---------------------------------------------------------------------------
load_dotenv(_PROJECT_ROOT / ".env")

# Required env vars — empty string treated as missing
_REQUIRED_ENV = [
    "ANTHROPIC_API_KEY",
    "FITBIT_CLIENT_ID",
    "WITHINGS_CLIENT_ID",
    "WITHINGS_CLIENT_SECRET",
    "EMAIL_ADDRESS",
]

_missing = [k for k in _REQUIRED_ENV if not os.environ.get(k)]
if _missing:
    print(
        f"Missing required .env keys: {', '.join(_missing)}\n"
        "Copy .env.example to .env and fill in your credentials.",
        file=sys.stderr,
    )
    sys.exit(1)

# Expose credentials as module-level constants
ANTHROPIC_API_KEY: str = os.environ["ANTHROPIC_API_KEY"]
FITBIT_CLIENT_ID: str = os.environ["FITBIT_CLIENT_ID"]
FITBIT_CLIENT_SECRET: str = os.environ.get("FITBIT_CLIENT_SECRET", "")
WITHINGS_CLIENT_ID: str = os.environ["WITHINGS_CLIENT_ID"]
WITHINGS_CLIENT_SECRET: str = os.environ["WITHINGS_CLIENT_SECRET"]
GOOGLE_CLIENT_ID: str = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET: str = os.environ.get("GOOGLE_CLIENT_SECRET", "")
EMAIL_ADDRESS: str = os.environ["EMAIL_ADDRESS"]
HEVY_API_KEY: str = os.environ.get("HEVY_API_KEY", "")
GOOGLE_DRIVE_FOLDER_ID: str = os.environ.get("GOOGLE_DRIVE_FOLDER_ID", "")
GMAIL_APP_PASSWORD: str = os.environ.get("GMAIL_APP_PASSWORD", "")
SENDER_EMAIL: str = os.environ.get("SENDER_EMAIL", EMAIL_ADDRESS)

# ---------------------------------------------------------------------------
# 2. Load config.yaml
# ---------------------------------------------------------------------------
_CONFIG_PATH = _PROJECT_ROOT / "config.yaml"

if not _CONFIG_PATH.exists():
    raise FileNotFoundError(
        "config.yaml not found. Copy config.example.yaml to config.yaml and customize."
    )

with open(_CONFIG_PATH) as f:
    _program = yaml.safe_load(f)

# ---------------------------------------------------------------------------
# 3. Validate config.yaml structure
# ---------------------------------------------------------------------------

def _validate_config(cfg: dict) -> None:
    """Validate config.yaml has all required fields."""
    # Top-level required keys
    for key in ("sessions", "hrv_thresholds", "training_days_per_week"):
        if key not in cfg:
            raise ValueError(f"config.yaml missing required key: '{key}'")

    # Sessions validation
    sessions = cfg["sessions"]
    if not isinstance(sessions, dict) or len(sessions) == 0:
        raise ValueError("config.yaml 'sessions' must be a non-empty dict")

    for session_key, session in sessions.items():
        prefix = f"sessions.{session_key}"
        if not isinstance(session.get("name"), str):
            raise ValueError(f"{prefix} must have a 'name' (string)")
        exercises = session.get("exercises")
        if not isinstance(exercises, list) or len(exercises) == 0:
            raise ValueError(f"{prefix} must have a non-empty 'exercises' list")
        for i, ex in enumerate(exercises):
            ex_prefix = f"{prefix}.exercises[{i}]"
            if not isinstance(ex.get("name"), str):
                raise ValueError(f"{ex_prefix} must have a 'name' (string)")
            if not isinstance(ex.get("sets"), int):
                raise ValueError(f"{ex_prefix} must have 'sets' (int)")
            if not isinstance(ex.get("rep_range"), str):
                raise ValueError(f"{ex_prefix} must have 'rep_range' (string)")
            # progression_lbs OR progression (string) — at least one required
            if "progression_lbs" not in ex and "progression" not in ex:
                raise ValueError(
                    f"{ex_prefix} must have 'progression_lbs' (number) or 'progression' (string)"
                )

    # HRV thresholds validation
    hrv = cfg["hrv_thresholds"]
    for key in ("green", "yellow_low", "red"):
        if key not in hrv or not isinstance(hrv[key], (int, float)):
            raise ValueError(f"hrv_thresholds.{key} must be a number")


_validate_config(_program)

# ---------------------------------------------------------------------------
# 4. Expose derived constants
# ---------------------------------------------------------------------------
USER_PROFILE: dict = _program.get("user_profile", {})
GOAL: str = _program.get("goal", "body recomposition")
SESSIONS: dict = _program["sessions"]
HRV_THRESHOLDS: dict = _program["hrv_thresholds"]
TRAINING_DAYS_PER_WEEK: int = _program["training_days_per_week"]
HRV_BASELINE_DAYS: int = _program.get("hrv_baseline_days", 14)
SLEEP_THRESHOLDS: dict = _program.get("sleep_thresholds", {"min_hours": 6.0, "min_efficiency_pct": 75})
MAX_WEEKLY_WEIGHT_LOSS_PCT: float = _program.get("max_weekly_weight_loss_pct", 1.0)
STRONG_CSV_PATH: str = str(_PROJECT_ROOT / _program.get("strong_csv_path", "strong_export.csv"))
PRS: dict = _program.get("prs", {})

# Nutrition coaching (Phase 14)
_nutrition = _program.get("nutrition", {})
NUTRITION_CONFIG: dict = {
    "protein_g_per_lb": _nutrition.get("protein_g_per_lb", 1.0),
    "training_day_cal_per_lb": _nutrition.get("training_day_cal_per_lb", 15),
    "rest_day_cal_per_lb": _nutrition.get("rest_day_cal_per_lb", 12.5),
    "protein_floor_g": _nutrition.get("protein_floor_g", 100),
    "fat_floor_g": _nutrition.get("fat_floor_g", 50),
    "compensation_rate": _nutrition.get("compensation_rate", 0.3),
    "partial_logging_threshold": _nutrition.get("partial_logging_threshold", 800),
    "training_day_carb_pct": _nutrition.get("training_day_carb_pct", 0.45),
    "rest_day_carb_pct": _nutrition.get("rest_day_carb_pct", 0.30),
}

# Zone 2 Cardio (Phase 15)
_cardio = _program.get("cardio", {})
CARDIO_CONFIG: dict = {
    "modalities": _cardio.get("modalities", [
        {"name": "Treadmill", "intensity": "moderate"},
        {"name": "Walking pad + weighted vest", "intensity": "low"},
        {"name": "Outdoor run", "intensity": "high"},
        {"name": "Elliptical", "intensity": "moderate"},
        {"name": "Stairmaster", "intensity": "high"},
    ]),
    "max_duration_minutes": _cardio.get("max_duration_minutes", 45),
    "zone2_intensity_low": _cardio.get("zone2_intensity_low", 0.60),
    "zone2_intensity_high": _cardio.get("zone2_intensity_high", 0.70),
    "ramp_schedule": _cardio.get("ramp_schedule", [
        {"weeks": [1, 2], "cap": 1},
        {"weeks": [3, 4], "cap": 2},
    ]),
    "post_ramp_cap_green_threshold": _cardio.get("post_ramp_cap_green_threshold", 0.6),
    "post_ramp_max_cap": _cardio.get("post_ramp_max_cap", 3),
    "cardio_activity_names": _cardio.get("cardio_activity_names", [
        "walk", "treadmill", "run", "outdoor run", "elliptical",
        "stair stepper", "cycling", "bike",
    ]),
}

# Reply watcher (Phase 16)
_reply = _program.get("reply", {})
REPLY_CONFIG: dict = {
    "window_start": _reply.get("window_start", "10:00"),
    "window_end": _reply.get("window_end", "13:00"),
    "poll_interval_min": _reply.get("poll_interval_min", 10),
    "daily_cap": _reply.get("daily_cap", 2),
    "vacation_max_days": _reply.get("vacation_max_days", 7),
    "sick_max_days": _reply.get("sick_max_days", 14),
}

# Claude API configuration (optional in config.yaml — sensible defaults)
_claude = _program.get("claude", {})
CLAUDE_MODEL: str = _claude.get("model", "claude-sonnet-4-20250514")
CLAUDE_TEMPERATURE: float = _claude.get("temperature", 0.3)
CLAUDE_MAX_TOKENS: int = _claude.get("max_tokens", 1000)

# Email delivery (optional in config.yaml — sensible defaults)
_email = _program.get("email", {})
SEND_TIME: str = _email.get("send_time", "10:00")
TIMEZONE: str = _email.get("timezone", "US/Central")

# Logging (optional in config.yaml — sensible defaults)
_logging = _program.get("logging", {})
LOG_RETENTION_DAYS: int = _logging.get("retention_days", 30)
LOG_DIR: str = str(_PROJECT_ROOT / _logging.get("log_dir", "logs"))

