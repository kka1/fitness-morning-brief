"""Data fetchers for Fitbit (HRV, sleep, resting HR) and Withings (body composition) with token persistence."""

import json
import os
import time
from dataclasses import dataclass, fields
from datetime import date, timedelta

import fitbit
import requests

import config


# ---------------------------------------------------------------------------
# Biometric data contract
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BiometricData:
    """Structured container for all biometric readings from a single day."""

    date: date
    hrv_rmssd: float | None = None
    resting_hr: int | None = None
    sleep_hours: float | None = None
    sleep_efficiency: int | None = None
    sleep_score: None = None  # Not available via Fitbit Web API
    deep_minutes: int | None = None
    rem_minutes: int | None = None
    light_minutes: int | None = None
    wake_minutes: int | None = None
    steps: int | None = None

    @property
    def has_any_data(self) -> bool:
        """True if any core biometric field has data."""
        return any([
            self.hrv_rmssd is not None,
            self.resting_hr is not None,
            self.sleep_hours is not None,
        ])

    def to_dict(self) -> dict:
        """Serialize all fields to a JSON-compatible dict."""
        return {
            f.name: (getattr(self, f.name).isoformat()
                     if f.name == "date" else getattr(self, f.name))
            for f in fields(self)
        }


# ---------------------------------------------------------------------------
# Token persistence
# ---------------------------------------------------------------------------

def _load_tokens() -> dict | None:
    """Load OAuth tokens from token_store.json. Returns None if missing."""
    path = config.FITBIT_TOKEN_FILE
    if not path.exists():
        return None
    with open(path) as f:
        return json.load(f)


def _save_tokens(token_dict: dict) -> None:
    """Atomic write callback for python-fitbit token refresh."""
    path = str(config.FITBIT_TOKEN_FILE)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w") as f:
        json.dump(token_dict, f, indent=2)
    os.rename(tmp_path, path)


# ---------------------------------------------------------------------------
# Withings token management
# ---------------------------------------------------------------------------

def _load_withings_tokens() -> dict | None:
    """Load Withings OAuth tokens from token_store.json. Returns None if missing."""
    path = config.FITBIT_TOKEN_FILE
    if not path.exists():
        return None
    with open(path) as f:
        data = json.load(f)
    return data.get("withings")


def _save_withings_tokens(tokens: dict) -> None:
    """Atomic write of Withings tokens, preserving existing Fitbit tokens."""
    path = str(config.FITBIT_TOKEN_FILE)
    tmp_path = path + ".tmp"

    # Read existing data to preserve Fitbit tokens
    existing = {}
    if os.path.exists(path):
        with open(path) as f:
            existing = json.load(f)

    existing["withings"] = tokens

    with open(tmp_path, "w") as f:
        json.dump(existing, f, indent=2)
    os.rename(tmp_path, path)


def _refresh_withings_token(tokens: dict) -> dict:
    """Refresh expired Withings access token. Saves BOTH new access and refresh tokens (rotation)."""
    resp = requests.post(
        "https://wbsapi.withings.net/v2/oauth2",
        data={
            "action": "requesttoken",
            "grant_type": "refresh_token",
            "client_id": config.WITHINGS_CLIENT_ID,
            "client_secret": config.WITHINGS_CLIENT_SECRET,
            "refresh_token": tokens["refresh_token"],
        },
    )
    resp.raise_for_status()
    result = resp.json()

    if result.get("status") != 0:
        raise RuntimeError(
            f"Withings token refresh failed (status={result.get('status')}): {result}"
        )

    body = result["body"]
    new_tokens = {
        "access_token": body["access_token"],
        "refresh_token": body["refresh_token"],  # MUST save — Withings rotates refresh tokens
        "expires_at": time.time() + body["expires_in"],
        "userid": str(body.get("userid", tokens.get("userid", ""))),
    }
    _save_withings_tokens(new_tokens)
    return new_tokens


def _ensure_valid_withings_token() -> str:
    """Return a valid Withings access token, refreshing if needed."""
    tokens = _load_withings_tokens()
    if tokens is None:
        raise RuntimeError("No Withings tokens. Run: python withings_setup.py")

    # Refresh 60 seconds before expiry to avoid edge-case failures
    if tokens.get("expires_at", 0) < time.time() + 60:
        tokens = _refresh_withings_token(tokens)

    return tokens["access_token"]


# ---------------------------------------------------------------------------
# Fitbit client
# ---------------------------------------------------------------------------

def get_fitbit_client() -> fitbit.Fitbit:
    """Create an authenticated Fitbit client with auto-refresh."""
    tokens = _load_tokens()
    if tokens is None:
        raise RuntimeError("No Fitbit tokens. Run: python fitbit_setup.py")

    return fitbit.Fitbit(
        client_id=config.FITBIT_CLIENT_ID,
        client_secret=config.FITBIT_CLIENT_SECRET,
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        expires_at=tokens.get("expires_at"),
        refresh_cb=_save_tokens,
    )


# ---------------------------------------------------------------------------
# Data fetch functions
# ---------------------------------------------------------------------------

def fetch_hrv(client: fitbit.Fitbit, target_date: date | None = None) -> float | None:
    """Fetch daily HRV (rmssd) from Fitbit. Returns float or None."""
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    try:
        url = f"https://api.fitbit.com/1/user/-/hrv/date/{date_str}.json"
        resp = client.make_request(url)
        hrv_data = resp.get("hrv", [])
        if hrv_data and "value" in hrv_data[0]:
            return hrv_data[0]["value"].get("dailyRmssd")
    except Exception as e:
        print(f"HRV fetch error: {e}")
    return None


def fetch_resting_hr(client: fitbit.Fitbit, target_date: date | None = None) -> int | None:
    """Fetch resting heart rate from Fitbit. Returns int or None."""
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    try:
        url = f"https://api.fitbit.com/1/user/-/activities/heart/date/{date_str}/1d.json"
        resp = client.make_request(url)
        heart_data = resp.get("activities-heart", [])
        if heart_data:
            return heart_data[0].get("value", {}).get("restingHeartRate")
    except Exception as e:
        print(f"Resting HR fetch error: {e}")
    return None


def fetch_sleep(client: fitbit.Fitbit, target_date: date | None = None) -> dict:
    """Fetch sleep data from Fitbit.

    Returns dict with sleep_hours, efficiency, and stage minutes
    (deep_minutes, rem_minutes, light_minutes, wake_minutes).
    """
    target = target_date or date.today()
    result = {
        "sleep_hours": None,
        "efficiency": None,
        "deep_minutes": None,
        "rem_minutes": None,
        "light_minutes": None,
        "wake_minutes": None,
    }
    try:
        resp = client.get_sleep(target)
        sleep_log = resp.get("sleep", [])
        if sleep_log:
            # Use the main sleep entry (longest)
            main_sleep = max(sleep_log, key=lambda s: s.get("duration", 0))
            minutes = main_sleep.get("minutesAsleep", 0)
            result["sleep_hours"] = round(minutes / 60, 1)
            result["efficiency"] = main_sleep.get("efficiency")

            # Extract sleep stage data
            summary = main_sleep.get("levels", {}).get("summary", {})
            result["deep_minutes"] = summary.get("deep", {}).get("minutes")
            result["rem_minutes"] = summary.get("rem", {}).get("minutes")
            result["light_minutes"] = summary.get("light", {}).get("minutes")
            result["wake_minutes"] = summary.get("wake", {}).get("minutes")
    except Exception as e:
        print(f"Sleep fetch error: {e}")
    return result


def fetch_steps(client: fitbit.Fitbit, target_date: date | None = None) -> int | None:
    """Fetch daily step count from Fitbit. Returns int or None."""
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    try:
        url = f"https://api.fitbit.com/1/user/-/activities/date/{date_str}.json"
        resp = client.make_request(url)
        return resp.get("summary", {}).get("steps")
    except Exception as e:
        print(f"Steps fetch error: {e}")
    return None


# ---------------------------------------------------------------------------
# Unified biometric fetch
# ---------------------------------------------------------------------------

def fetch_all_biometrics(target_date: date | None = None) -> BiometricData:
    """Fetch all biometric data for a given date.

    Defaults to yesterday (pipeline runs at 7 AM; overnight data is for
    the previous night).  Returns a BiometricData with all-None fields
    if the Fitbit client cannot be created.
    """
    target = target_date or (date.today() - timedelta(days=1))

    try:
        client = get_fitbit_client()
    except Exception as e:
        print(f"Fitbit client error: {e}")
        return BiometricData(date=target)

    hrv = fetch_hrv(client, target)
    rhr = fetch_resting_hr(client, target)
    sleep = fetch_sleep(client, target)
    steps = fetch_steps(client, target)

    return BiometricData(
        date=target,
        hrv_rmssd=hrv,
        resting_hr=rhr,
        sleep_hours=sleep["sleep_hours"],
        sleep_efficiency=sleep["efficiency"],
        deep_minutes=sleep["deep_minutes"],
        rem_minutes=sleep["rem_minutes"],
        light_minutes=sleep["light_minutes"],
        wake_minutes=sleep["wake_minutes"],
        steps=steps,
    )


# ---------------------------------------------------------------------------
# Validation / test
# ---------------------------------------------------------------------------

def test_fitbit_connection() -> None:
    """Test Fitbit API connection by fetching all data points for today."""
    print("Testing Fitbit API connection...\n")

    bio = fetch_all_biometrics(date.today())

    print(f"Date:             {bio.date}")
    print(f"HRV (dailyRmssd): {bio.hrv_rmssd}")
    print(f"Resting HR:       {bio.resting_hr}")
    print(f"Sleep hours:      {bio.sleep_hours}")
    print(f"Sleep efficiency: {bio.sleep_efficiency}")
    print(f"Deep minutes:     {bio.deep_minutes}")
    print(f"REM minutes:      {bio.rem_minutes}")
    print(f"Light minutes:    {bio.light_minutes}")
    print(f"Wake minutes:     {bio.wake_minutes}")
    print(f"Steps:            {bio.steps}")

    status = "SUCCESS - data retrieved" if bio.has_any_data else "Connected but no data for today (try yesterday)"
    print(f"\nAPI connection: {status}")


if __name__ == "__main__":
    test_fitbit_connection()
