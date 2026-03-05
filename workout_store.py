"""SQLite-backed workout data store with frozen dataclass contracts.

Provides WorkoutStore for persisting and querying workout history,
plus ExerciseSet and WorkoutSession frozen dataclasses as typed data contracts.
Used by Hevy API fetcher (04-02), Strong CSV parser (04-03), and coaching engine (Phase 6).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field, fields
from datetime import datetime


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
