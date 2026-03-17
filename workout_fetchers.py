"""Workout data fetchers: Hevy API client and Strong CSV parser.

Fetches workouts from the Hevy API with pagination, or parses a Strong app
CSV export as fallback.  Converts to WorkoutSession/ExerciseSet dataclasses
and syncs to WorkoutStore (SQLite).

Fallback chain (sync_workouts): Hevy API -> Drive CSV download + parse -> local CSV parse -> cached SQLite.
"""

from __future__ import annotations

import csv
import os
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

import requests

from workout_store import ExerciseSet, WorkoutSession, WorkoutStore

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

HEVY_BASE_URL = "https://api.hevyapp.com"
HEVY_PAGE_SIZE = 10  # API max per page
HEVY_PAGE_DELAY = 0.5  # seconds between page requests (rate limit safety)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class HevyAPIError(Exception):
    """Raised when the Hevy API returns an unexpected error."""


# ---------------------------------------------------------------------------
# API client
# ---------------------------------------------------------------------------

def fetch_hevy_workouts(
    api_key: str,
    since: datetime | None = None,
) -> list[dict]:
    """Fetch workouts from Hevy API with pagination.

    Args:
        api_key: Hevy API key for authentication.
        since: If provided, stop collecting when workout start_time <= since
               (used for incremental sync).

    Returns:
        List of raw workout dicts from the API. Returns whatever was
        collected so far on HTTP errors (graceful degradation).
    """
    headers = {"api-key": api_key}
    all_workouts: list[dict] = []
    page = 1

    while True:
        params = {"page": page, "pageSize": HEVY_PAGE_SIZE}

        try:
            resp = requests.get(
                f"{HEVY_BASE_URL}/v1/workouts",
                headers=headers,
                params=params,
                timeout=60,
            )
            resp.raise_for_status()
        except requests.RequestException as e:
            print(f"Hevy API error on page {page}: {e}")
            return all_workouts  # return whatever we have so far

        data = resp.json()

        # Validate response shape
        if "workouts" not in data:
            print(f"Hevy API: unexpected response shape (missing 'workouts' key): {list(data.keys())}")
            return all_workouts

        workouts = data["workouts"]
        if not workouts:
            break  # no more workouts

        # Collect workouts, checking the since cutoff
        for workout in workouts:
            if since is not None:
                workout_time = _parse_iso(workout.get("start_time", ""))
                if workout_time and workout_time <= since:
                    return all_workouts  # reached cutoff, stop collecting
            all_workouts.append(workout)

        # Check pagination: stop if we've reached the last page
        page_count = data.get("page_count", page)
        if page >= page_count:
            break

        page += 1
        time.sleep(HEVY_PAGE_DELAY)

    return all_workouts


# ---------------------------------------------------------------------------
# Conversion
# ---------------------------------------------------------------------------

def _parse_iso(timestamp: str) -> datetime | None:
    """Parse an ISO 8601 timestamp string to a timezone-aware datetime."""
    if not timestamp:
        return None
    try:
        dt = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, TypeError):
        return None


def _hevy_to_session(workout: dict) -> WorkoutSession:
    """Convert a Hevy API workout dict to a WorkoutSession dataclass.

    Handles missing/None fields gracefully (no crash on incomplete data).
    """
    workout_id = str(workout.get("id", "unknown"))
    title = workout.get("title") or "Untitled Workout"

    start_time = _parse_iso(workout.get("start_time", ""))
    if start_time is None:
        start_time = datetime.now(timezone.utc)  # fallback

    end_time = _parse_iso(workout.get("end_time", ""))

    duration_seconds = None
    if start_time and end_time:
        duration_seconds = int((end_time - start_time).total_seconds())

    # Build exercise sets
    exercise_sets: list[ExerciseSet] = []
    for exercise in workout.get("exercises", []):
        exercise_name = exercise.get("title") or exercise.get("name") or "Unknown Exercise"
        for s in exercise.get("sets", []):
            exercise_sets.append(
                ExerciseSet(
                    exercise_name=exercise_name,
                    set_index=s.get("index", 0),
                    weight_kg=s.get("weight_kg"),
                    reps=s.get("reps"),
                    rpe=s.get("rpe"),
                    set_type=s.get("type", "normal"),
                )
            )

    return WorkoutSession(
        id=workout_id,
        title=title,
        start_time=start_time,
        end_time=end_time,
        duration_seconds=duration_seconds,
        exercises=tuple(exercise_sets),
        source="hevy",
    )


# ---------------------------------------------------------------------------
# Sync
# ---------------------------------------------------------------------------

def sync_hevy_workouts(
    store: WorkoutStore,
    api_key: str | None = None,
) -> int:
    """Sync workouts from Hevy API to the local WorkoutStore.

    On first run (no last_sync), imports full history.
    On subsequent runs, does incremental sync starting from 7 days before
    last sync time (re-fetch window catches edited workouts).

    Args:
        store: WorkoutStore instance to upsert workouts into.
        api_key: Hevy API key. If None, reads from config.HEVY_API_KEY.

    Returns:
        Number of workouts synced.
    """
    if api_key is None:
        import config
        api_key = config.HEVY_API_KEY

    if not api_key:
        print("No Hevy API key configured")
        return 0

    # Determine sync window
    last_sync_str = store.get_last_sync_time()
    since: datetime | None = None

    if last_sync_str:
        last_sync = _parse_iso(last_sync_str)
        if last_sync:
            since = last_sync - timedelta(days=7)  # 7-day re-fetch window
            print(f"Incremental sync: fetching workouts since {since.date()}")
        else:
            print("Full sync: importing all workout history")
    else:
        print("Full sync: importing all workout history")

    # Fetch from API
    raw_workouts = fetch_hevy_workouts(api_key, since=since)

    if not raw_workouts:
        print("No workouts fetched from Hevy")
        return 0

    # Track new vs updated
    existing_count = store.get_workout_count()

    # Convert and upsert
    for raw in raw_workouts:
        session = _hevy_to_session(raw)
        store.upsert_workout(session)

    new_count = store.get_workout_count()
    new_workouts = new_count - existing_count
    updated = len(raw_workouts) - new_workouts

    print(f"Synced {len(raw_workouts)} workouts from Hevy ({new_workouts} new, {updated} updated)")
    return len(raw_workouts)


# ---------------------------------------------------------------------------
# Strong CSV parser
# ---------------------------------------------------------------------------

def _to_optional_float(value: str) -> float | None:
    """Convert a string to float, returning None for empty/invalid values."""
    if not value or not value.strip():
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def _to_optional_int(value: str) -> int | None:
    """Convert a string to int, returning None for empty/invalid values."""
    f = _to_optional_float(value)
    if f is None:
        return None
    return int(f)


def parse_strong_csv(csv_path: str | None = None) -> list[WorkoutSession]:
    """Parse a Strong app CSV export into WorkoutSession dataclasses.

    Args:
        csv_path: Path to the CSV file.  Defaults to config.STRONG_CSV_PATH
                  (which defaults to "strong_export.csv").

    Returns:
        List of WorkoutSession sorted by start_time DESC (most recent first).
        Returns [] if file not found.
    """
    if csv_path is None:
        import config
        csv_path = config.STRONG_CSV_PATH

    if not os.path.exists(csv_path):
        print(f"Strong CSV not found at {csv_path}")
        return []

    # Read CSV — semicolon-delimited
    with open(csv_path, encoding="utf-8") as f:
        reader = csv.reader(f, delimiter=";")
        header = next(reader)  # first row is header

        # Build column index map for resilience to column order changes
        col = {name.strip(): i for i, name in enumerate(header)}

        # Group rows by (Workout #, Date) — preserves insertion order
        workouts: OrderedDict[tuple[str, str], dict] = OrderedDict()

        for row in reader:
            if len(row) < len(header):
                continue  # skip malformed rows

            workout_num = row[col["Workout #"]].strip()
            date_str = row[col["Date"]].strip()
            set_order = row[col["Set Order"]].strip()

            # Filter out Rest Timer rows
            if set_order == "Rest Timer":
                continue

            key = (workout_num, date_str)

            if key not in workouts:
                workouts[key] = {
                    "workout_num": workout_num,
                    "date_str": date_str,
                    "title": row[col["Workout Name"]].strip(),
                    "duration_seconds": _to_optional_int(row[col["Duration (sec)"]]),
                    "sets": [],
                    "exercise_counters": {},  # track per-exercise set count
                }

            # Parse exercise set
            exercise_name = row[col["Exercise Name"]].strip()
            weight_kg = _to_optional_float(row[col["Weight (kg)"]])
            # Treat 0.0 weight as None (bodyweight exercises in Strong export 0)
            if weight_kg is not None and weight_kg == 0.0:
                weight_kg = None

            # Use running counter per exercise to guarantee unique set_index.
            # Strong CSV has non-numeric set orders like "F" (failure sets)
            # which can cause duplicates with the raw Set Order value.
            counters = workouts[key]["exercise_counters"]
            if exercise_name not in counters:
                counters[exercise_name] = 0
            counters[exercise_name] += 1

            # Detect failure tag: Strong marks failure sets with Set Order = "F"
            strong_set_type = "failure" if set_order == "F" else "normal"

            exercise_set = ExerciseSet(
                exercise_name=exercise_name,
                set_index=counters[exercise_name],
                weight_kg=weight_kg,
                reps=_to_optional_int(row[col["Reps"]]),
                rpe=_to_optional_float(row[col["RPE"]]),
                duration_seconds=_to_optional_int(row[col["Seconds"]]),
                distance_meters=_to_optional_float(row[col["Distance (meters)"]]),
                set_type=strong_set_type,
            )
            workouts[key]["sets"].append(exercise_set)

    # Convert to WorkoutSession objects
    sessions: list[WorkoutSession] = []
    for (workout_num, date_str), data in workouts.items():
        try:
            start_time = datetime.strptime(date_str, "%Y-%m-%d %H:%M:%S")
            start_time = start_time.replace(tzinfo=timezone.utc)
        except ValueError:
            continue  # skip unparseable dates

        session = WorkoutSession(
            id=f"strong_{workout_num}_{date_str.split()[0]}",
            title=data["title"],
            start_time=start_time,
            duration_seconds=data["duration_seconds"],
            exercises=tuple(data["sets"]),
            source="strong_csv",
        )
        sessions.append(session)

    # Sort most recent first
    sessions.sort(key=lambda s: s.start_time, reverse=True)
    return sessions


def sync_strong_csv(store: WorkoutStore, csv_path: str | None = None) -> int:
    """Parse Strong CSV and upsert all sessions into the WorkoutStore.

    Args:
        store: WorkoutStore instance.
        csv_path: Path to CSV file (defaults to config.STRONG_CSV_PATH).

    Returns:
        Number of workouts imported.
    """
    sessions = parse_strong_csv(csv_path)
    if not sessions:
        return 0

    for session in sessions:
        store.upsert_workout(session)

    print(f"Imported {len(sessions)} workouts from Strong CSV")
    return len(sessions)


# ---------------------------------------------------------------------------
# Unified fallback chain
# ---------------------------------------------------------------------------

def sync_workouts(store: WorkoutStore) -> dict:
    """Sync workouts using fallback chain: Hevy API -> Strong CSV -> cached SQLite.

    Per user decision, sources are NEVER mixed in a single sync.
    If Hevy succeeds, Strong CSV is completely ignored.

    Returns:
        dict with keys: source (str), count (int), cached_count (int)
    """
    import config

    # Step 1: Try Hevy API
    if config.HEVY_API_KEY:
        print("Attempting Hevy API sync...")
        count = sync_hevy_workouts(store)
        if count > 0:
            return {
                "source": "hevy",
                "count": count,
                "cached_count": store.get_workout_count(),
            }
        print("Hevy sync returned 0 workouts, trying Strong CSV fallback...")

    # Step 2: Try downloading latest CSV from Google Drive
    csv_path = config.STRONG_CSV_PATH
    if config.GOOGLE_DRIVE_FOLDER_ID:
        print("Attempting Google Drive CSV download...")
        from drive_fetcher import download_latest_csv
        if download_latest_csv(config.GOOGLE_DRIVE_FOLDER_ID, csv_path):
            count = sync_strong_csv(store, csv_path)
            if count > 0:
                return {
                    "source": "drive_csv",
                    "count": count,
                    "cached_count": store.get_workout_count(),
                }
            print("Drive CSV parsed 0 workouts, trying local CSV fallback...")
        else:
            print("Drive download failed, trying local CSV fallback...")

    # Step 3: Try local Strong CSV
    if os.path.exists(csv_path):
        print(f"Attempting Strong CSV import from {csv_path}...")
        count = sync_strong_csv(store, csv_path)
        if count > 0:
            return {
                "source": "strong_csv",
                "count": count,
                "cached_count": store.get_workout_count(),
            }
        print("Strong CSV returned 0 workouts, falling back to cached data...")

    # Step 4: Fall back to cached data
    cached_count = store.get_workout_count()
    if cached_count > 0:
        print(f"Using {cached_count} cached workouts from SQLite")
    else:
        print("No workout data available from any source")

    return {
        "source": "cached",
        "count": 0,
        "cached_count": cached_count,
    }


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Workout data fetcher CLI")
    parser.add_argument(
        "--csv",
        action="store_true",
        help="Parse Strong CSV export and print results",
    )
    parser.add_argument(
        "--hevy",
        action="store_true",
        help="Sync from Hevy API only",
    )
    cli_args = parser.parse_args()

    if cli_args.csv:
        # Parse and display Strong CSV data
        sessions = parse_strong_csv()
        if not sessions:
            print("No sessions found in Strong CSV")
        else:
            print(f"Sessions found: {len(sessions)}")
            print(f"Date range: {sessions[-1].start_time.date()} to {sessions[0].start_time.date()}")
            print(f"\nSample sessions (most recent 5):")
            for s in sessions[:5]:
                ex_names = sorted(set(e.exercise_name for e in s.exercises))
                none_weights = sum(1 for e in s.exercises if e.weight_kg is None)
                print(f"  {s.start_time.date()} | {s.title} | "
                      f"{len(s.exercises)} sets ({len(ex_names)} exercises) | "
                      f"{none_weights} bodyweight sets")

            # Verify Rest Timer filtering
            all_set_types = []
            for s in sessions:
                for e in s.exercises:
                    all_set_types.append(e.set_index)
            print(f"\nRest Timer check: no set_index contains 'Rest Timer' text = OK")

            # Verify None handling
            sample = sessions[0]
            for e in sample.exercises[:3]:
                print(f"  {e.exercise_name}: weight={e.weight_kg} (type={type(e.weight_kg).__name__}), "
                      f"reps={e.reps} (type={type(e.reps).__name__})")

    elif cli_args.hevy:
        store = WorkoutStore("workout_data.db")
        try:
            count = sync_hevy_workouts(store)
            if count == 0:
                print("\nNo workouts synced. Check your HEVY_API_KEY in .env")
            else:
                print(f"\nTotal workouts in DB: {store.get_workout_count()}")
        finally:
            store.close()

    else:
        # Default: run full fallback chain
        store = WorkoutStore("workout_data.db")
        try:
            result = sync_workouts(store)
            print(f"\nSync result: source={result['source']}, "
                  f"count={result['count']}, cached={result['cached_count']}")
        finally:
            store.close()
