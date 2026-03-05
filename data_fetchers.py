"""Data fetchers for Fitbit (HRV, sleep, resting HR) and Withings (body composition) with token persistence."""

import json
import os
import sys
import time
from dataclasses import dataclass, fields
from datetime import date, datetime, timedelta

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
# Withings measure types
# ---------------------------------------------------------------------------

WITHINGS_MEASURE_URL = "https://wbsapi.withings.net/measure"
WITHINGS_WEIGHT = 1
WITHINGS_FAT_RATIO = 6
WITHINGS_MUSCLE_MASS = 76
WITHINGS_BONE_MASS = 88
MEASURE_TYPES = {1: "weight_kg", 6: "fat_pct", 76: "muscle_kg", 88: "bone_kg"}


# ---------------------------------------------------------------------------
# Body composition data contract
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BodyComposition:
    """Structured container for body composition readings from Withings."""

    date: datetime
    weight_kg: float | None = None
    fat_pct: float | None = None
    muscle_kg: float | None = None
    bone_kg: float | None = None
    is_stale: bool = False

    @property
    def weight_lbs(self) -> float | None:
        """Convert weight from kg to lbs."""
        if self.weight_kg is not None:
            return round(self.weight_kg * 2.20462, 1)
        return None

    @property
    def has_any_data(self) -> bool:
        """True if any core body composition field has data."""
        return any([
            self.weight_kg is not None,
            self.fat_pct is not None,
            self.muscle_kg is not None,
        ])

    def to_dict(self) -> dict:
        """Serialize all fields to a JSON-compatible dict."""
        result = {}
        for f in fields(self):
            val = getattr(self, f.name)
            if f.name == "date":
                result[f.name] = val.isoformat() if val else None
            else:
                result[f.name] = val
        result["weight_lbs"] = self.weight_lbs
        return result


# ---------------------------------------------------------------------------
# Withings value decoding and parsing
# ---------------------------------------------------------------------------

def _decode_withings_value(value: int, unit: int) -> float:
    """Decode Withings encoded value: real_value = value * 10^unit."""
    return round(value * (10 ** unit), 2)


def _parse_measuregrps(measuregrps: list, is_stale: bool = False) -> BodyComposition:
    """Parse Withings measure groups into a BodyComposition dataclass.

    Takes the most recent measurement group and extracts known measure types.
    """
    latest = max(measuregrps, key=lambda g: g["date"])
    measure_date = datetime.fromtimestamp(latest["date"])

    values = {}
    for measure in latest.get("measures", []):
        mtype = measure.get("type")
        if mtype in MEASURE_TYPES:
            field_name = MEASURE_TYPES[mtype]
            values[field_name] = _decode_withings_value(
                measure["value"], measure["unit"]
            )

    return BodyComposition(
        date=measure_date,
        weight_kg=values.get("weight_kg"),
        fat_pct=values.get("fat_pct"),
        muscle_kg=values.get("muscle_kg"),
        bone_kg=values.get("bone_kg"),
        is_stale=is_stale,
    )


def _fetch_latest_withings(access_token: str) -> BodyComposition:
    """Fallback: fetch the most recent Withings measurement regardless of date."""
    resp = requests.post(
        WITHINGS_MEASURE_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        data={
            "action": "getmeas",
            "category": 1,
            "lastupdate": 0,
        },
    )
    resp.raise_for_status()
    result = resp.json()

    if result.get("status") != 0:
        raise RuntimeError(
            f"Withings API error (status={result.get('status')}): {result}"
        )

    measuregrps = result.get("body", {}).get("measuregrps", [])
    if not measuregrps:
        return BodyComposition(date=datetime.now(), is_stale=True)

    return _parse_measuregrps(measuregrps, is_stale=True)


def fetch_withings_body_composition(target_date: date | None = None) -> BodyComposition:
    """Fetch body composition data from Withings for a given date.

    Falls back to most recent reading if no data exists for the target date.
    Returns BodyComposition with all-None fields on any error (graceful degradation).
    """
    try:
        access_token = _ensure_valid_withings_token()
        target = target_date or date.today()

        # Compute midnight-to-midnight UNIX timestamps for target date
        start_dt = datetime.combine(target, datetime.min.time())
        end_dt = datetime.combine(target + timedelta(days=1), datetime.min.time())
        start_ts = int(start_dt.timestamp())
        end_ts = int(end_dt.timestamp())

        resp = requests.post(
            WITHINGS_MEASURE_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "action": "getmeas",
                "category": 1,
                "startdate": start_ts,
                "enddate": end_ts,
            },
        )
        resp.raise_for_status()
        result = resp.json()

        if result.get("status") != 0:
            raise RuntimeError(
                f"Withings API error (status={result.get('status')}): {result}"
            )

        measuregrps = result.get("body", {}).get("measuregrps", [])
        if not measuregrps:
            # No data for target date -- fall back to most recent reading
            return _fetch_latest_withings(access_token)

        return _parse_measuregrps(measuregrps, is_stale=False)

    except Exception as e:
        print(f"Withings fetch error: {e}")
        return BodyComposition(date=datetime.now())


# ---------------------------------------------------------------------------
# Withings validation / test
# ---------------------------------------------------------------------------

def test_withings_connection() -> None:
    """Test Withings API connection by fetching current body composition."""
    print("Testing Withings API connection...\n")

    bc = fetch_withings_body_composition()

    print(f"Date:       {bc.date}")
    print(f"Weight:     {bc.weight_kg} kg ({bc.weight_lbs} lbs)")
    print(f"Body fat:   {bc.fat_pct}%")
    print(f"Muscle:     {bc.muscle_kg} kg")
    print(f"Bone:       {bc.bone_kg} kg")
    print(f"Stale data: {bc.is_stale}")

    if bc.has_any_data:
        print("\nAPI connection: SUCCESS - body composition data retrieved")
    else:
        print("\nAPI connection: No data retrieved (check tokens or weigh-in history)")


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
    if "--withings" in sys.argv:
        test_withings_connection()
    else:
        test_fitbit_connection()
