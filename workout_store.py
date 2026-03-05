"""SQLite-backed workout data store with frozen dataclass contracts.

Provides WorkoutStore for persisting and querying workout history,
plus ExerciseSet and WorkoutSession frozen dataclasses as typed data contracts.
Used by Hevy API fetcher (04-02), Strong CSV parser (04-03), and coaching engine (Phase 6).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field, fields
from datetime import datetime, timezone


# ---------------------------------------------------------------------------
# Data contracts
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ExerciseSet:
    """Single set within a workout exercise."""

    exercise_name: str
    set_index: int
    weight_kg: float | None = None
    reps: int | None = None
    duration_seconds: int | None = None
    distance_meters: float | None = None
    rpe: float | None = None
    set_type: str = "normal"

    @property
    def weight_lbs(self) -> float | None:
        """Convert weight from kg to lbs."""
        if self.weight_kg is not None:
            return round(self.weight_kg * 2.20462, 1)
        return None

    def to_dict(self) -> dict:
        """Serialize all fields to a JSON-compatible dict."""
        result = {f.name: getattr(self, f.name) for f in fields(self)}
        result["weight_lbs"] = self.weight_lbs
        return result


@dataclass(frozen=True)
class WorkoutSession:
    """A complete workout session."""

    id: str
    title: str
    start_time: datetime
    end_time: datetime | None = None
    duration_seconds: int | None = None
    exercises: tuple[ExerciseSet, ...] = ()
    source: str = "hevy"

    @property
    def has_any_data(self) -> bool:
        """True if session contains any exercise sets."""
        return len(self.exercises) > 0

    def to_dict(self) -> dict:
        """Serialize all fields to a JSON-compatible dict (exercises excluded)."""
        result = {}
        for f in fields(self):
            val = getattr(self, f.name)
            if f.name == "exercises":
                result[f.name] = [s.to_dict() for s in val]
            elif isinstance(val, datetime):
                result[f.name] = val.isoformat()
            else:
                result[f.name] = val
        return result


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

SCHEMA_SQL = """\
CREATE TABLE IF NOT EXISTS workouts (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT,
    duration_seconds INTEGER,
    source TEXT NOT NULL DEFAULT 'hevy',
    synced_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS exercise_sets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workout_id TEXT NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
    exercise_name TEXT NOT NULL,
    set_index INTEGER NOT NULL,
    set_type TEXT NOT NULL DEFAULT 'normal',
    weight_kg REAL,
    reps INTEGER,
    duration_seconds INTEGER,
    distance_meters REAL,
    rpe REAL,
    UNIQUE(workout_id, exercise_name, set_index)
);

CREATE INDEX IF NOT EXISTS idx_workouts_start_time ON workouts(start_time DESC);
CREATE INDEX IF NOT EXISTS idx_exercise_sets_exercise ON exercise_sets(exercise_name);
CREATE INDEX IF NOT EXISTS idx_exercise_sets_workout ON exercise_sets(workout_id);
"""


# ---------------------------------------------------------------------------
# WorkoutStore
# ---------------------------------------------------------------------------

class WorkoutStore:
    """SQLite-backed workout data store with query methods for the morning brief."""

    def __init__(self, db_path: str = "workout_data.db") -> None:
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._create_tables()

    def _create_tables(self) -> None:
        """Create workouts and exercise_sets tables if they don't exist."""
        self.conn.executescript(SCHEMA_SQL)

    def close(self) -> None:
        """Close the database connection."""
        self.conn.close()

    # -------------------------------------------------------------------
    # Write methods
    # -------------------------------------------------------------------

    def upsert_workout(self, session: WorkoutSession) -> None:
        """Insert or update a workout session and all its exercise sets.

        Uses INSERT OR REPLACE for the workout row. Deletes existing sets
        for the workout_id first (clean replace), then inserts all sets.
        Wrapped in a single transaction.
        """
        with self.conn:
            self.conn.execute(
                """INSERT OR REPLACE INTO workouts
                   (id, title, start_time, end_time, duration_seconds, source, synced_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    session.id,
                    session.title,
                    session.start_time.isoformat(),
                    session.end_time.isoformat() if session.end_time else None,
                    session.duration_seconds,
                    session.source,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            # Clean replace: delete existing sets then re-insert
            self.conn.execute(
                "DELETE FROM exercise_sets WHERE workout_id = ?",
                (session.id,),
            )
            for s in session.exercises:
                self.conn.execute(
                    """INSERT INTO exercise_sets
                       (workout_id, exercise_name, set_index, set_type,
                        weight_kg, reps, duration_seconds, distance_meters, rpe)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        session.id,
                        s.exercise_name,
                        s.set_index,
                        s.set_type,
                        s.weight_kg,
                        s.reps,
                        s.duration_seconds,
                        s.distance_meters,
                        s.rpe,
                    ),
                )

    # -------------------------------------------------------------------
    # Read methods
    # -------------------------------------------------------------------

    def get_last_sessions(self, n: int = 3) -> list[WorkoutSession]:
        """Get the last N workout sessions with all exercise set data.

        Returns sessions ordered most-recent-first.
        """
        self.conn.row_factory = sqlite3.Row
        rows = self.conn.execute(
            """SELECT w.id, w.title, w.start_time, w.end_time,
                      w.duration_seconds, w.source,
                      es.exercise_name, es.set_index, es.set_type,
                      es.weight_kg, es.reps, es.duration_seconds AS set_duration,
                      es.distance_meters, es.rpe
               FROM workouts w
               JOIN exercise_sets es ON es.workout_id = w.id
               WHERE w.id IN (
                   SELECT id FROM workouts ORDER BY start_time DESC LIMIT ?
               )
               ORDER BY w.start_time DESC, es.exercise_name, es.set_index""",
            (n,),
        ).fetchall()
        self.conn.row_factory = None

        # Group rows by workout id
        sessions_map: dict[str, dict] = {}
        for row in rows:
            wid = row["id"]
            if wid not in sessions_map:
                sessions_map[wid] = {
                    "id": wid,
                    "title": row["title"],
                    "start_time": row["start_time"],
                    "end_time": row["end_time"],
                    "duration_seconds": row["duration_seconds"],
                    "source": row["source"],
                    "sets": [],
                }
            sessions_map[wid]["sets"].append(
                ExerciseSet(
                    exercise_name=row["exercise_name"],
                    set_index=row["set_index"],
                    weight_kg=row["weight_kg"],
                    reps=row["reps"],
                    duration_seconds=row["set_duration"],
                    distance_meters=row["distance_meters"],
                    rpe=row["rpe"],
                    set_type=row["set_type"],
                )
            )

        # Build WorkoutSession objects, ordered most-recent-first
        sessions = []
        for data in sessions_map.values():
            sessions.append(
                WorkoutSession(
                    id=data["id"],
                    title=data["title"],
                    start_time=datetime.fromisoformat(data["start_time"]),
                    end_time=(
                        datetime.fromisoformat(data["end_time"])
                        if data["end_time"]
                        else None
                    ),
                    duration_seconds=data["duration_seconds"],
                    exercises=tuple(data["sets"]),
                    source=data["source"],
                )
            )
        return sessions

    def get_exercise_prs(self) -> dict[str, dict]:
        """Get all-time PR (max weight) for each exercise.

        Returns dict: {exercise_name: {"weight_kg": float, "reps": int, "weight_lbs": float}}
        Uses subquery to get the correct reps at max weight (avoids SQLite GROUP BY quirk).
        """
        self.conn.row_factory = sqlite3.Row
        rows = self.conn.execute(
            """SELECT es.exercise_name, es.weight_kg, es.reps
               FROM exercise_sets es
               INNER JOIN (
                   SELECT exercise_name, MAX(weight_kg) AS max_weight
                   FROM exercise_sets
                   WHERE weight_kg IS NOT NULL AND weight_kg > 0
                   GROUP BY exercise_name
               ) pr ON es.exercise_name = pr.exercise_name
                    AND es.weight_kg = pr.max_weight
               GROUP BY es.exercise_name
               ORDER BY es.exercise_name"""
        ).fetchall()
        self.conn.row_factory = None

        return {
            row["exercise_name"]: {
                "weight_kg": row["weight_kg"],
                "reps": row["reps"],
                "weight_lbs": round(row["weight_kg"] * 2.20462, 1),
            }
            for row in rows
        }

    def get_weekly_volume(self, days: int = 7) -> dict[str, dict]:
        """Get per-exercise volume for the last N days.

        Returns dict: {exercise_name: {"volume_kg": float, "total_sets": int}}
        Volume = SUM(weight_kg * reps).
        """
        self.conn.row_factory = sqlite3.Row
        rows = self.conn.execute(
            """SELECT es.exercise_name,
                      SUM(es.weight_kg * es.reps) AS volume_kg,
                      COUNT(*) AS total_sets
               FROM exercise_sets es
               JOIN workouts w ON w.id = es.workout_id
               WHERE w.start_time >= date('now', ? || ' days')
                 AND es.weight_kg IS NOT NULL
                 AND es.reps IS NOT NULL
               GROUP BY es.exercise_name""",
            (f"-{days}",),
        ).fetchall()
        self.conn.row_factory = None

        return {
            row["exercise_name"]: {
                "volume_kg": row["volume_kg"],
                "total_sets": row["total_sets"],
            }
            for row in rows
        }

    def get_last_sync_time(self) -> str | None:
        """Get the most recent synced_at timestamp, or None if no workouts stored."""
        row = self.conn.execute(
            "SELECT MAX(synced_at) FROM workouts"
        ).fetchone()
        if row and row[0]:
            return row[0]
        return None

    def get_workout_count(self) -> int:
        """Get total number of workouts stored."""
        row = self.conn.execute("SELECT COUNT(*) FROM workouts").fetchone()
        return row[0] if row else 0


# ---------------------------------------------------------------------------
# Smoke test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    from datetime import timedelta

    store = WorkoutStore(":memory:")

    # --- Insert 2 sample sessions ---
    now = datetime.now(timezone.utc)

    session1 = WorkoutSession(
        id="test-001",
        title="Full Body A",
        start_time=now - timedelta(days=2),
        end_time=now - timedelta(days=2) + timedelta(hours=1),
        duration_seconds=3600,
        source="hevy",
        exercises=(
            ExerciseSet(exercise_name="Bench Press", set_index=0, weight_kg=80.0, reps=8),
            ExerciseSet(exercise_name="Bench Press", set_index=1, weight_kg=80.0, reps=8),
            ExerciseSet(exercise_name="Bench Press", set_index=2, weight_kg=85.0, reps=6),
            ExerciseSet(exercise_name="Squat", set_index=0, weight_kg=100.0, reps=5),
            ExerciseSet(exercise_name="Squat", set_index=1, weight_kg=100.0, reps=5),
            ExerciseSet(exercise_name="Squat", set_index=2, weight_kg=105.0, reps=4),
        ),
    )

    session2 = WorkoutSession(
        id="test-002",
        title="Full Body B",
        start_time=now - timedelta(days=1),
        end_time=now - timedelta(days=1) + timedelta(minutes=75),
        duration_seconds=4500,
        source="hevy",
        exercises=(
            ExerciseSet(exercise_name="Deadlift", set_index=0, weight_kg=120.0, reps=5),
            ExerciseSet(exercise_name="Deadlift", set_index=1, weight_kg=130.0, reps=3),
            ExerciseSet(exercise_name="Bench Press", set_index=0, weight_kg=82.5, reps=8),
            ExerciseSet(exercise_name="Bench Press", set_index=1, weight_kg=87.5, reps=5),
        ),
    )

    store.upsert_workout(session1)
    store.upsert_workout(session2)
    print(f"Workout count: {store.get_workout_count()}")

    # --- Test get_last_sessions ---
    sessions = store.get_last_sessions(3)
    print(f"\nLast sessions ({len(sessions)}):")
    for s in sessions:
        print(f"  {s.title} ({s.start_time.date()}) - {len(s.exercises)} sets")

    # --- Test get_exercise_prs ---
    prs = store.get_exercise_prs()
    print(f"\nExercise PRs ({len(prs)}):")
    for name, pr in prs.items():
        print(f"  {name}: {pr['weight_kg']}kg ({pr['weight_lbs']}lbs) x {pr['reps']}")

    # --- Test get_weekly_volume ---
    volume = store.get_weekly_volume()
    print(f"\nWeekly volume ({len(volume)} exercises):")
    for name, vol in volume.items():
        print(f"  {name}: {vol['volume_kg']}kg over {vol['total_sets']} sets")

    # --- Test get_last_sync_time ---
    sync_time = store.get_last_sync_time()
    print(f"\nLast sync time: {sync_time}")

    # --- Test upsert (update, not duplicate) ---
    updated_session1 = WorkoutSession(
        id="test-001",
        title="Full Body A (updated)",
        start_time=session1.start_time,
        end_time=session1.end_time,
        duration_seconds=3600,
        source="hevy",
        exercises=(
            ExerciseSet(exercise_name="Bench Press", set_index=0, weight_kg=82.5, reps=8),
            ExerciseSet(exercise_name="Squat", set_index=0, weight_kg=110.0, reps=5),
        ),
    )
    store.upsert_workout(updated_session1)
    count_after = store.get_workout_count()
    print(f"\nAfter upsert: {count_after} workouts (should still be 2)")
    assert count_after == 2, f"Expected 2, got {count_after} -- upsert created duplicate!"

    # Verify updated data
    sessions_after = store.get_last_sessions(3)
    for s in sessions_after:
        if s.id == "test-001":
            assert s.title == "Full Body A (updated)", "Title not updated"
            assert len(s.exercises) == 2, f"Expected 2 sets, got {len(s.exercises)}"
            print(f"  Updated session: {s.title} - {len(s.exercises)} sets (correct)")

    store.close()
    print("\nAll methods OK")
