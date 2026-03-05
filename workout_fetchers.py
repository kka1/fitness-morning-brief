"""Workout data fetchers: Hevy API client and Strong CSV parser.

Fetches workouts from the Hevy API with pagination, or parses a Strong app
CSV export as fallback.  Converts to WorkoutSession/ExerciseSet dataclasses
and syncs to WorkoutStore (SQLite).

Fallback chain (sync_workouts): Hevy API -> Strong CSV -> cached SQLite.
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
                timeout=30,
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
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    store = WorkoutStore("workout_data.db")
    try:
        count = sync_hevy_workouts(store)
        if count == 0:
            print("\nNo workouts synced. Check your HEVY_API_KEY in .env")
        else:
            total = store.get_workout_count()
            print(f"\nTotal workouts in DB: {total}")

            sessions = store.get_last_sessions(3)
            if sessions:
                print(f"\nLast {len(sessions)} sessions:")
                for s in sessions:
                    ex_names = sorted(set(e.exercise_name for e in s.exercises))
                    print(f"  {s.start_time.date()} | {s.title} | {len(s.exercises)} sets "
                          f"({len(ex_names)} exercises)")

            prs = store.get_exercise_prs()
            if prs:
                print(f"\nExercise PRs ({len(prs)}):")
                for name, pr in sorted(prs.items()):
                    print(f"  {name}: {pr['weight_kg']}kg ({pr['weight_lbs']}lbs) x {pr['reps']} reps")
    finally:
        store.close()
