"""Data fetchers for Fitbit (HRV, sleep, resting HR) and Withings (body composition) with token persistence."""

import logging
import sys
import time
from dataclasses import dataclass, fields
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any, Callable

import fitbit
import requests

import config
import token_manager

logger = logging.getLogger("fitness_brief")


# ---------------------------------------------------------------------------
# Degradation support: SourceStatus, FetchResult, retry, error classification
# ---------------------------------------------------------------------------

class SourceStatus(str, Enum):
    """Status of a data source fetch attempt."""
    OK = "ok"
    STALE = "stale"
    FAILED = "failed"


@dataclass(frozen=True)
class FetchResult:
    """Outcome of fetching from a single data source."""
    status: SourceStatus
    data: Any = None
    error_hint: str = ""
    last_available: datetime | None = None
    retries_attempted: int = 0


def retry_fetch(
    fn: Callable,
    source_name: str,
    delays: tuple[int, ...] = (2, 5, 10),
) -> tuple[Any | None, int, Exception | None]:
    """Call fn with retries on failure.

    First call has no delay. On failure, retry len(delays) times with
    increasing sleep between attempts.

    Returns:
        (result_or_None, retries_used, last_error_or_None)
    """
    max_attempts = 1 + len(delays)
    last_error: Exception | None = None

    for attempt in range(max_attempts):
        if attempt > 0:
            wait = delays[attempt - 1]
            logger.info(
                "[RETRY] %s attempt %d/%d (waiting %ds)",
                source_name, attempt + 1, max_attempts, wait,
            )
            time.sleep(wait)
        try:
            result = fn()
            return result, attempt, None
        except Exception as e:
            last_error = e
            logger.warning(
                "[RETRY] %s attempt %d failed: %s: %s",
                source_name, attempt + 1, type(e).__name__, e,
            )

    return None, max_attempts - 1, last_error


def _classify_error(error: Exception | None) -> str:
    """Map an exception to a user-facing error hint."""
    if error is None:
        return "unknown error"
    msg = str(error).lower()
    if "401" in msg or "unauthorized" in msg or "token" in msg:
        return "auth token expired -- re-authorize"
    if "timeout" in msg or "timed out" in msg:
        return "service timeout"
    if "connection" in msg or "network" in msg:
        return "network error"
    if "rate limit" in msg or "429" in msg:
        return "rate limited"
    return "service error"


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
    sleep_quality_score: int | None = None  # Computed from stages + duration + efficiency
    deep_minutes: int | None = None
    rem_minutes: int | None = None
    light_minutes: int | None = None
    wake_minutes: int | None = None
    hrv_deep_rmssd: float | None = None
    breathing_rate: float | None = None
    spo2_avg: float | None = None
    spo2_min: float | None = None
    spo2_max: float | None = None
    skin_temp_deviation: float | None = None
    wake_count: int | None = None
    hr_zone_fat_burn_min: int | None = None
    hr_zone_cardio_min: int | None = None
    hr_zone_peak_min: int | None = None
    active_zone_minutes: int | None = None
    vo2_max_low: float | None = None
    vo2_max_high: float | None = None
    ecg_readings: list | None = None
    steps: int | None = None

    @property
    def has_any_data(self) -> bool:
        """True if any core biometric field has data."""
        return any([
            self.hrv_rmssd is not None,
            self.resting_hr is not None,
            self.sleep_hours is not None,
            self.breathing_rate is not None,
            self.spo2_avg is not None,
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
    """Load Fitbit OAuth tokens from system keychain."""
    return token_manager.load_tokens("fitbit")


def _save_tokens(token_dict: dict) -> None:
    """Token refresh callback for python-fitbit -- saves to system keychain."""
    token_manager.store_tokens("fitbit", token_dict)


# ---------------------------------------------------------------------------
# Nutrition data contract
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class NutritionData:
    """Yesterday's macro intake from Fitbit food API (Cronometer sync)."""

    date: date
    calories: int | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None
    is_missing: bool = True  # True if no data or partial logging

    @property
    def has_data(self) -> bool:
        """True if nutrition data exists and is not flagged as missing."""
        return self.calories is not None and not self.is_missing


# ---------------------------------------------------------------------------
# Withings token management
# ---------------------------------------------------------------------------

def _load_withings_tokens() -> dict | None:
    """Load Withings OAuth tokens from system keychain."""
    return token_manager.load_tokens("withings")


def _save_withings_tokens(tokens: dict) -> None:
    """Save Withings OAuth tokens to system keychain."""
    token_manager.store_tokens("withings", tokens)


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
        timeout=60,
    )
    resp.raise_for_status()
    result = resp.json()

    if result.get("status") != 0:
        raise RuntimeError(
            f"Withings token refresh failed (status={result.get('status')}): {result}"
        )

    # SEC-05: Validate response shape before dict access
    if not isinstance(result.get("body"), dict):
        raise RuntimeError(
            f"Withings token refresh: unexpected response shape (missing 'body' dict): {result}"
        )
    body = result["body"]
    for required_key in ("access_token", "refresh_token", "expires_in"):
        if required_key not in body:
            raise RuntimeError(
                f"Withings token refresh: missing '{required_key}' in response body: {list(body.keys())}"
            )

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
    latest = max(measuregrps, key=lambda g: g.get("date", 0))

    # SEC-05: Validate measure group has expected "date" key
    if "date" not in latest:
        logger.warning("Withings _parse_measuregrps: unexpected response shape: missing 'date' key in measure group")
        return BodyComposition(date=datetime.now(), is_stale=is_stale)

    measure_date = datetime.fromtimestamp(latest["date"])

    values = {}
    for measure in latest.get("measures", []):
        # SEC-05: Validate each measure has required keys before access
        if not isinstance(measure, dict) or "type" not in measure or "value" not in measure or "unit" not in measure:
            logger.warning("Withings _parse_measuregrps: unexpected response shape: malformed measure entry: %s", measure)
            continue
        mtype = measure["type"]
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
        timeout=60,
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
            timeout=60,
        )
        resp.raise_for_status()
        result = resp.json()

        if result.get("status") != 0:
            raise RuntimeError(
                f"Withings API error (status={result.get('status')}): {result}"
            )

        # SEC-05: Validate response shape
        if not isinstance(result.get("body"), dict):
            logger.warning("Withings body composition: unexpected response shape: %s", type(result.get("body")))
            return BodyComposition(date=datetime.now())

        measuregrps = result["body"].get("measuregrps", [])
        if not measuregrps:
            # No data for target date -- fall back to most recent reading
            return _fetch_latest_withings(access_token)

        return _parse_measuregrps(measuregrps, is_stale=False)

    except Exception as e:
        logger.warning("Withings fetch error (returning empty): %s", e)
        return BodyComposition(date=datetime.now())


# ---------------------------------------------------------------------------
# Withings multi-day history fetch
# ---------------------------------------------------------------------------

def fetch_withings_history(
    days: int = 14, target_date: date | None = None
) -> list[BodyComposition]:
    """Fetch multiple days of Withings body composition data.

    Unlike fetch_withings_body_composition (single-day, latest only), this
    returns ALL measurement groups across the date range -- needed for
    rolling-average and trend analysis.

    Args:
        days: Number of days of history to fetch (default 14).
        target_date: End date of the range (default today).

    Returns:
        List of BodyComposition objects sorted by date ascending.
        Empty list on any error (graceful degradation).
    """
    try:
        access_token = _ensure_valid_withings_token()
        target = target_date or date.today()

        # Compute date range: (target - days + 1) through end of target day
        start_date = target - timedelta(days=days - 1)
        start_dt = datetime.combine(start_date, datetime.min.time())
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
            timeout=60,
        )
        resp.raise_for_status()
        result = resp.json()

        if result.get("status") != 0:
            raise RuntimeError(
                f"Withings API error (status={result.get('status')}): {result}"
            )

        # SEC-05: Validate response shape
        if not isinstance(result.get("body"), dict):
            logger.warning("Withings history: unexpected response shape: %s", type(result.get("body")))
            return []

        measuregrps = result["body"].get("measuregrps", [])
        if not measuregrps:
            return []

        # Parse ALL measurement groups (not just latest)
        readings: list[BodyComposition] = []
        for grp in measuregrps:
            # SEC-05: Validate each measure group has "date" key
            if not isinstance(grp, dict) or "date" not in grp:
                logger.warning("Withings history: unexpected response shape: malformed measure group: %s", grp)
                continue
            measure_date = datetime.fromtimestamp(grp["date"])
            values: dict[str, float] = {}
            for measure in grp.get("measures", []):
                # SEC-05: Validate each measure has required keys
                if not isinstance(measure, dict) or "type" not in measure or "value" not in measure or "unit" not in measure:
                    logger.warning("Withings history: unexpected response shape: malformed measure entry: %s", measure)
                    continue
                mtype = measure["type"]
                if mtype in MEASURE_TYPES:
                    field_name = MEASURE_TYPES[mtype]
                    values[field_name] = _decode_withings_value(
                        measure["value"], measure["unit"]
                    )
            readings.append(
                BodyComposition(
                    date=measure_date,
                    weight_kg=values.get("weight_kg"),
                    fat_pct=values.get("fat_pct"),
                    muscle_kg=values.get("muscle_kg"),
                    bone_kg=values.get("bone_kg"),
                )
            )

        # Sort by date ascending
        readings.sort(key=lambda r: r.date)
        return readings

    except Exception as e:
        logger.warning("Withings history fetch error: %s", e)
        return []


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
        timeout=60,
    )


# ---------------------------------------------------------------------------
# Data fetch functions
# ---------------------------------------------------------------------------

def fetch_hrv(client: fitbit.Fitbit, target_date: date | None = None) -> dict:
    """Fetch daily HRV from Fitbit. Returns dict with daily_rmssd and deep_rmssd."""
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    try:
        url = f"https://api.fitbit.com/1/user/-/hrv/date/{date_str}.json"
        resp = client.make_request(url)
        # SEC-05: Validate response shape
        if not isinstance(resp, dict):
            logger.warning("Fitbit HRV: unexpected response shape: expected dict, got %s", type(resp))
            return {"daily_rmssd": None, "deep_rmssd": None}
        hrv_data = resp.get("hrv", [])
        if not isinstance(hrv_data, list):
            logger.warning("Fitbit HRV: unexpected response shape: 'hrv' is %s, expected list", type(hrv_data))
            return {"daily_rmssd": None, "deep_rmssd": None}
        if hrv_data:
            if not isinstance(hrv_data[0], dict) or "value" not in hrv_data[0]:
                logger.warning("Fitbit HRV: unexpected response shape: first item missing 'value' key: %s", hrv_data[0])
                return {"daily_rmssd": None, "deep_rmssd": None}
            value = hrv_data[0]["value"]
            return {
                "daily_rmssd": value.get("dailyRmssd"),
                "deep_rmssd": value.get("deepRmssd"),
            }
    except Exception as e:
        logger.warning("HRV fetch error: %s", e)
    return {"daily_rmssd": None, "deep_rmssd": None}


def fetch_resting_hr(client: fitbit.Fitbit, target_date: date | None = None) -> dict:
    """Fetch resting heart rate and HR zones from Fitbit.

    Returns dict with resting_hr (int) and hr_zones (dict of zone minutes).
    """
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    default = {"resting_hr": None, "hr_zones": {"fat_burn": None, "cardio": None, "peak": None}}
    try:
        url = f"https://api.fitbit.com/1/user/-/activities/heart/date/{date_str}/1d.json"
        resp = client.make_request(url)
        # SEC-05: Validate response shape
        if not isinstance(resp, dict):
            logger.warning("Fitbit resting HR: unexpected response shape: expected dict, got %s", type(resp))
            return default
        heart_data = resp.get("activities-heart", [])
        if not isinstance(heart_data, list):
            logger.warning("Fitbit resting HR: unexpected response shape: 'activities-heart' is %s, expected list", type(heart_data))
            return default
        if heart_data:
            if not isinstance(heart_data[0], dict):
                logger.warning("Fitbit resting HR: unexpected response shape: first item is %s, expected dict", type(heart_data[0]))
                return default
            value = heart_data[0].get("value", {})
            if not isinstance(value, dict):
                logger.warning("Fitbit resting HR: unexpected response shape: 'value' is %s, expected dict", type(value))
                return default
            rhr = value.get("restingHeartRate")
            zones = {"fat_burn": None, "cardio": None, "peak": None}
            zone_name_map = {"Fat Burn": "fat_burn", "Cardio": "cardio", "Peak": "peak"}
            for zone in value.get("heartRateZones", []):
                key = zone_name_map.get(zone.get("name"))
                if key:
                    zones[key] = zone.get("minutes")
            return {"resting_hr": rhr, "hr_zones": zones}
    except Exception as e:
        logger.warning("Resting HR fetch error: %s", e)
    return default


def fetch_sleep(client: fitbit.Fitbit, target_date: date | None = None) -> dict:
    """Fetch sleep data from Fitbit v1.2 API (includes stage breakdown).

    Returns dict with sleep_hours, efficiency, stage minutes, 30-day averages,
    and a computed sleep_quality_score (0-100).
    """
    target = target_date or date.today()
    result = {
        "sleep_hours": None,
        "efficiency": None,
        "deep_minutes": None,
        "rem_minutes": None,
        "light_minutes": None,
        "wake_minutes": None,
        "wake_count": None,
        "deep_avg_minutes": None,
        "rem_avg_minutes": None,
        "wake_avg_minutes": None,
        "sleep_quality_score": None,
    }
    try:
        # Use v1.2 endpoint — returns sleep stages and 30-day averages
        date_str = target.strftime("%Y-%m-%d")
        url = f"https://api.fitbit.com/1.2/user/-/sleep/date/{date_str}.json"
        resp = client.make_request(url)
        # SEC-05: Validate response shape
        if not isinstance(resp, dict):
            logger.warning("Fitbit sleep: unexpected response shape: expected dict, got %s", type(resp))
            return result
        sleep_log = resp.get("sleep", [])
        if not isinstance(sleep_log, list):
            logger.warning("Fitbit sleep: unexpected response shape: 'sleep' is %s, expected list", type(sleep_log))
            return result
        if sleep_log:
            main_sleep = max(sleep_log, key=lambda s: s.get("duration", 0) if isinstance(s, dict) else 0)
            if not isinstance(main_sleep, dict):
                logger.warning("Fitbit sleep: unexpected response shape: sleep entry is %s, expected dict", type(main_sleep))
                return result
            minutes = main_sleep.get("minutesAsleep", 0)
            result["sleep_hours"] = round(minutes / 60, 1)
            result["efficiency"] = main_sleep.get("efficiency")

            levels = main_sleep.get("levels")
            if not isinstance(levels, dict):
                logger.warning("Fitbit sleep: unexpected response shape: 'levels' is %s, expected dict", type(levels))
                # Still have duration/efficiency, just skip stages
            else:
                summary = levels.get("summary", {})
                result["deep_minutes"] = summary.get("deep", {}).get("minutes")
                result["rem_minutes"] = summary.get("rem", {}).get("minutes")
                result["light_minutes"] = summary.get("light", {}).get("minutes")
                result["wake_minutes"] = summary.get("wake", {}).get("minutes")
                result["wake_count"] = summary.get("wake", {}).get("count")
                result["deep_avg_minutes"] = summary.get("deep", {}).get("thirtyDayAvgMinutes")
                result["rem_avg_minutes"] = summary.get("rem", {}).get("thirtyDayAvgMinutes")
                result["wake_avg_minutes"] = summary.get("wake", {}).get("thirtyDayAvgMinutes")

            result["sleep_quality_score"] = _compute_sleep_quality(result)
    except Exception as e:
        logger.warning("Sleep fetch error: %s", e)
    return result


def _compute_sleep_quality(sleep: dict) -> int | None:
    """Compute a 0-100 sleep quality score from duration, stages, and efficiency.

    Scoring breakdown (100 points total):
      - Duration: 30 pts (7-9h optimal)
      - Deep sleep: 25 pts (>60 min optimal for adults)
      - REM sleep: 25 pts (>90 min optimal for adults)
      - Efficiency: 10 pts (>90% optimal)
      - Low wake time: 10 pts (<30 min optimal)
    """
    hours = sleep.get("sleep_hours")
    if hours is None:
        return None

    score = 0

    # Duration: 30 pts — peaks at 7-9h, tapers outside
    if 7 <= hours <= 9:
        score += 30
    elif 6 <= hours < 7:
        score += 20
    elif 9 < hours <= 10:
        score += 25
    elif 5 <= hours < 6:
        score += 10
    # else: 0 pts

    # Deep sleep: 25 pts — 60+ min is optimal, scale linearly
    deep = sleep.get("deep_minutes")
    if deep is not None:
        score += min(25, round(deep / 60 * 25))

    # REM sleep: 25 pts — 90+ min is optimal, scale linearly
    rem = sleep.get("rem_minutes")
    if rem is not None:
        score += min(25, round(rem / 90 * 25))

    # Efficiency: 10 pts
    eff = sleep.get("efficiency")
    if eff is not None:
        if eff >= 90:
            score += 10
        elif eff >= 80:
            score += 6
        elif eff >= 70:
            score += 3

    # Wake time: 10 pts — <30 min optimal
    wake = sleep.get("wake_minutes")
    if wake is not None:
        if wake <= 30:
            score += 10
        elif wake <= 45:
            score += 6
        elif wake <= 60:
            score += 3

    return min(100, score)


def fetch_steps(client: fitbit.Fitbit, target_date: date | None = None) -> int | None:
    """Fetch daily step count from Fitbit. Returns int or None."""
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    try:
        url = f"https://api.fitbit.com/1/user/-/activities/date/{date_str}.json"
        resp = client.make_request(url)
        return resp.get("summary", {}).get("steps")
    except Exception as e:
        logger.warning("Steps fetch error: %s", e)
    return None


def fetch_spo2(client: fitbit.Fitbit, target_date: date | None = None) -> dict:
    """Fetch SpO2 data from Fitbit. Returns dict with avg, min, max or all None."""
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    default = {"avg": None, "min": None, "max": None}
    try:
        url = f"https://api.fitbit.com/1/user/-/spo2/date/{date_str}.json"
        resp = client.make_request(url)
        value = resp.get("value")
        if value:
            return {
                "avg": value.get("avg"),
                "min": value.get("min"),
                "max": value.get("max"),
            }
    except Exception as e:
        logger.warning("SpO2 fetch error: %s", e)
    return default


def fetch_breathing_rate(client: fitbit.Fitbit, target_date: date | None = None) -> float | None:
    """Fetch breathing rate from Fitbit. Returns float or None."""
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    try:
        url = f"https://api.fitbit.com/1/user/-/br/date/{date_str}.json"
        resp = client.make_request(url)
        br_data = resp.get("br", [])
        if br_data and "value" in br_data[0]:
            return br_data[0]["value"].get("breathingRate")
    except Exception as e:
        logger.warning("Breathing rate fetch error: %s", e)
    return None


def fetch_skin_temp(client: fitbit.Fitbit, target_date: date | None = None) -> float | None:
    """Fetch skin temperature deviation from Fitbit. Returns float or None."""
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    try:
        url = f"https://api.fitbit.com/1/user/-/temp/skin/date/{date_str}.json"
        resp = client.make_request(url)
        temp_data = resp.get("tempSkin", [])
        if temp_data and "value" in temp_data[0]:
            return temp_data[0]["value"].get("nightlyRelative")
    except Exception as e:
        logger.warning("Skin temp fetch error: %s", e)
    return None


def fetch_azm(client: fitbit.Fitbit, target_date: date | None = None) -> int | None:
    """Fetch Active Zone Minutes from Fitbit. Returns int total or None."""
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    try:
        url = f"https://api.fitbit.com/1/user/-/activities/active-zone-minutes/date/{date_str}/1d.json"
        resp = client.make_request(url)
        azm_data = resp.get("activities-active-zone-minutes", [])
        if azm_data and "value" in azm_data[0]:
            value = azm_data[0]["value"]
            # Try total AZM first, then sum individual zones
            total = value.get("activeZoneMinutes")
            if total is not None:
                return int(total)
            # Fallback: sum individual zone minutes
            fat_burn = value.get("fatBurnActiveZoneMinutes", 0) or 0
            cardio = value.get("cardioActiveZoneMinutes", 0) or 0
            peak = value.get("peakActiveZoneMinutes", 0) or 0
            total_sum = fat_burn + cardio + peak
            return int(total_sum) if total_sum > 0 else None
    except Exception as e:
        logger.warning("AZM fetch error: %s", e)
    return None


def fetch_vo2_max(client: fitbit.Fitbit, target_date: date | None = None) -> dict:
    """Fetch VO2 Max (cardio score) from Fitbit. Returns dict with low and high or both None."""
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    default = {"low": None, "high": None}
    try:
        url = f"https://api.fitbit.com/1/user/-/cardioscore/date/{date_str}.json"
        resp = client.make_request(url)
        cardio_data = resp.get("cardioScore", [])
        if cardio_data and "value" in cardio_data[0]:
            value = cardio_data[0]["value"]
            vo2_max = value.get("vo2Max")
            if vo2_max is not None:
                # Handle string range "XX-YY" format
                if isinstance(vo2_max, str) and "-" in vo2_max:
                    parts = vo2_max.split("-")
                    return {"low": float(parts[0]), "high": float(parts[1])}
                # Handle numeric single value
                val = float(vo2_max)
                return {"low": val, "high": val}
    except Exception as e:
        logger.warning("VO2 Max fetch error: %s", e)
    return default


def fetch_ecg(client: fitbit.Fitbit, target_date: date | None = None) -> list | None:
    """Fetch recent ECG readings from Fitbit. Returns list of reading summaries or None."""
    target = target_date or (date.today() - timedelta(days=7))
    date_str = target.strftime("%Y-%m-%d")
    try:
        url = f"https://api.fitbit.com/1/user/-/ecg/list.json?afterDate={date_str}&sort=desc&limit=10&offset=0"
        resp = client.make_request(url)
        readings = resp.get("ecgReadings", [])
        if not readings:
            return None
        # Return summaries only (strip waveform data to keep payload small)
        return [
            {
                "start_time": r.get("startTime"),
                "avg_hr": r.get("averageHeartRate"),
                "classification": r.get("resultClassification"),
            }
            for r in readings
        ]
    except Exception as e:
        logger.warning("ECG fetch error: %s", e)
    return None


# ---------------------------------------------------------------------------
# Nutrition fetch (Fitbit food log API)
# ---------------------------------------------------------------------------

def fetch_nutrition(
    client: fitbit.Fitbit, target_date: date | None = None
) -> NutritionData:
    """Fetch daily nutrition summary from Fitbit food log API.

    Pulls yesterday's macros by default (pipeline runs at 7 AM, so yesterday
    is the most recent complete day).

    Returns NutritionData with is_missing=True on any error or if calories
    fall below the partial_logging_threshold (treat incomplete logging as
    missing data).
    """
    target = target_date or (date.today() - timedelta(days=1))
    date_str = target.strftime("%Y-%m-%d")
    try:
        url = f"https://api.fitbit.com/1/user/-/foods/log/date/{date_str}.json"
        resp = client.make_request(url)

        # SEC-05: Validate response shape
        if not isinstance(resp, dict):
            logger.warning(
                "Fitbit nutrition: unexpected response shape: expected dict, got %s",
                type(resp),
            )
            return NutritionData(date=target)

        summary = resp.get("summary")
        if not isinstance(summary, dict):
            logger.warning(
                "Fitbit nutrition: unexpected response shape: 'summary' is %s, expected dict",
                type(summary),
            )
            return NutritionData(date=target)

        calories = summary.get("calories")
        if calories is None or calories == 0:
            return NutritionData(date=target, is_missing=True)

        # Partial logging detection: suspiciously low calories
        threshold = config.NUTRITION_CONFIG["partial_logging_threshold"]
        if calories < threshold:
            logger.info(
                "Nutrition: %s calories below partial threshold (%d < %d), treating as missing",
                date_str, calories, threshold,
            )
            return NutritionData(date=target, is_missing=True)

        return NutritionData(
            date=target,
            calories=int(calories),
            protein_g=summary.get("protein"),
            carbs_g=summary.get("carbs"),
            fat_g=summary.get("fat"),
            is_missing=False,
        )

    except Exception as e:
        logger.warning("Nutrition fetch error: %s", e)
        return NutritionData(date=target)


# ---------------------------------------------------------------------------
# Cardio activity log fetch (Phase 15)
# ---------------------------------------------------------------------------

def fetch_activity_log(
    client: fitbit.Fitbit,
    start_date: date,
) -> list[dict]:
    """Fetch cardio activities from Fitbit Activity Log API.

    Queries the activity log for entries after start_date, filters to cardio
    activities using case-insensitive substring matching against configured
    cardio_activity_names.

    Args:
        client: Authenticated Fitbit client.
        start_date: Fetch activities after this date.

    Returns:
        List of dicts with keys: activity_name, duration_ms, start_time, average_hr.
        Returns empty list on any error (graceful degradation).
    """
    try:
        date_str = start_date.strftime("%Y-%m-%dT00:00:00")
        url = (
            f"https://api.fitbit.com/1/user/-/activities/list.json"
            f"?afterDate={date_str}&sort=asc&limit=20&offset=0"
        )
        resp = client.make_request(url)

        # SEC-05: Validate response shape
        if not isinstance(resp, dict):
            logger.warning(
                "Fitbit activity log: unexpected response shape: expected dict, got %s",
                type(resp),
            )
            return []

        activities = resp.get("activities")
        if not isinstance(activities, list):
            logger.warning(
                "Fitbit activity log: unexpected response shape: 'activities' is %s, expected list",
                type(activities),
            )
            return []

        # Filter to cardio activities using case-insensitive substring matching
        cardio_names = [n.lower() for n in config.CARDIO_CONFIG["cardio_activity_names"]]
        cardio_activities: list[dict] = []

        for activity in activities:
            if not isinstance(activity, dict):
                continue
            activity_name = activity.get("activityName", "")
            name_lower = activity_name.lower()

            # Check if any configured cardio name is a substring of this activity name
            if any(cn in name_lower for cn in cardio_names):
                entry = {
                    "activity_name": activity_name,
                    "duration_ms": activity.get("duration", 0),
                    "start_time": activity.get("startTime", ""),
                    "average_hr": activity.get("averageHeartRate"),
                }
                cardio_activities.append(entry)
                logger.info(
                    "Cardio activity detected: %s (%d min, HR=%s)",
                    activity_name,
                    entry["duration_ms"] // 60000,
                    entry["average_hr"],
                )

        return cardio_activities

    except Exception as e:
        logger.warning("Activity log fetch error: %s", e)
        return []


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
        logger.warning("Fitbit client error: %s", e)
        return BiometricData(date=target)

    hrv = fetch_hrv(client, target)
    rhr_data = fetch_resting_hr(client, target)
    sleep = fetch_sleep(client, target)
    steps = fetch_steps(client, target)
    spo2 = fetch_spo2(client, target)
    br = fetch_breathing_rate(client, target)
    skin_temp = fetch_skin_temp(client, target)
    azm = fetch_azm(client, target)
    vo2 = fetch_vo2_max(client, target)
    ecg = fetch_ecg(client, target)
    hr_zones = rhr_data.get("hr_zones", {})

    return BiometricData(
        date=target,
        hrv_rmssd=hrv["daily_rmssd"],
        resting_hr=rhr_data["resting_hr"],
        sleep_hours=sleep["sleep_hours"],
        sleep_efficiency=sleep["efficiency"],
        sleep_quality_score=sleep["sleep_quality_score"],
        deep_minutes=sleep["deep_minutes"],
        rem_minutes=sleep["rem_minutes"],
        light_minutes=sleep["light_minutes"],
        wake_minutes=sleep["wake_minutes"],
        hrv_deep_rmssd=hrv["deep_rmssd"],
        breathing_rate=br,
        spo2_avg=spo2["avg"],
        spo2_min=spo2["min"],
        spo2_max=spo2["max"],
        skin_temp_deviation=skin_temp,
        wake_count=sleep["wake_count"],
        hr_zone_fat_burn_min=hr_zones.get("fat_burn"),
        hr_zone_cardio_min=hr_zones.get("cardio"),
        hr_zone_peak_min=hr_zones.get("peak"),
        active_zone_minutes=azm,
        vo2_max_low=vo2["low"],
        vo2_max_high=vo2["high"],
        ecg_readings=ecg,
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
    print(f"HRV (deepRmssd):  {bio.hrv_deep_rmssd}")
    print(f"Resting HR:       {bio.resting_hr}")
    print(f"Sleep hours:      {bio.sleep_hours}")
    print(f"Sleep efficiency: {bio.sleep_efficiency}")
    print(f"Deep minutes:     {bio.deep_minutes}")
    print(f"REM minutes:      {bio.rem_minutes}")
    print(f"Light minutes:    {bio.light_minutes}")
    print(f"Wake minutes:     {bio.wake_minutes}")
    print(f"Wake count:       {bio.wake_count}")
    print(f"Breathing rate:   {bio.breathing_rate}")
    print(f"SpO2 avg:         {bio.spo2_avg}")
    print(f"SpO2 min:         {bio.spo2_min}")
    print(f"SpO2 max:         {bio.spo2_max}")
    print(f"Skin temp dev:    {bio.skin_temp_deviation}")
    print(f"HR zone fat burn: {bio.hr_zone_fat_burn_min} min")
    print(f"HR zone cardio:   {bio.hr_zone_cardio_min} min")
    print(f"HR zone peak:     {bio.hr_zone_peak_min} min")
    print(f"Active zone min:  {bio.active_zone_minutes}")
    print(f"VO2 Max low:      {bio.vo2_max_low}")
    print(f"VO2 Max high:     {bio.vo2_max_high}")
    print(f"ECG readings:     {bio.ecg_readings}")
    print(f"Steps:            {bio.steps}")

    status = "SUCCESS - data retrieved" if bio.has_any_data else "Connected but no data for today (try yesterday)"
    print(f"\nAPI connection: {status}")


if __name__ == "__main__":
    if "--withings" in sys.argv:
        test_withings_connection()
    else:
        test_fitbit_connection()
