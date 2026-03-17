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

CREATE TABLE IF NOT EXISTS biometrics (
    date TEXT PRIMARY KEY,
    hrv_rmssd REAL,
    resting_hr INTEGER,
    sleep_quality_score INTEGER,
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS nutrition_daily (
    date TEXT PRIMARY KEY,
    calories INTEGER,
    protein_g REAL,
    carbs_g REAL,
    fat_g REAL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS cardio_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    ramp_week INTEGER NOT NULL DEFAULT 1,
    ramp_week_start_date TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cardio_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    activity_name TEXT NOT NULL,
    duration_minutes INTEGER,
    average_hr INTEGER,
    logged_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(date, activity_name, duration_minutes)
);

CREATE INDEX IF NOT EXISTS idx_workouts_start_time ON workouts(start_time DESC);
CREATE INDEX IF NOT EXISTS idx_exercise_sets_exercise ON exercise_sets(exercise_name);
CREATE INDEX IF NOT EXISTS idx_exercise_sets_workout ON exercise_sets(workout_id);
CREATE INDEX IF NOT EXISTS idx_biometrics_date ON biometrics(date DESC);
CREATE INDEX IF NOT EXISTS idx_nutrition_daily_date ON nutrition_daily(date DESC);
CREATE INDEX IF NOT EXISTS idx_cardio_sessions_date ON cardio_sessions(date DESC);

CREATE TABLE IF NOT EXISTS brief_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    message_id TEXT NOT NULL UNIQUE,
    sent_at TEXT NOT NULL,
    brief_text TEXT,
    brief_type TEXT DEFAULT 'morning'
);

CREATE TABLE IF NOT EXISTS user_modes (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    mode TEXT,
    started_at TEXT,
    expires_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reply_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    reply_message_id TEXT,
    intent TEXT NOT NULL,
    processed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_brief_messages_date ON brief_messages(date DESC);
CREATE INDEX IF NOT EXISTS idx_reply_log_date ON reply_log(date DESC);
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

    def store_biometrics(
        self,
        date_str: str,
        hrv_rmssd: float | None,
        resting_hr: int | None,
        sleep_quality_score: int | None,
    ) -> None:
        """Store a day's biometric readings (INSERT OR REPLACE by date)."""
        with self.conn:
            self.conn.execute(
                """INSERT OR REPLACE INTO biometrics
                   (date, hrv_rmssd, resting_hr, sleep_quality_score, recorded_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    date_str,
                    hrv_rmssd,
                    resting_hr,
                    sleep_quality_score,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

    def get_last_biometrics(self) -> dict | None:
        """Get the most recent stored biometric reading (any date).

        Returns dict with keys: date, hrv_rmssd, resting_hr, sleep_quality_score
        or None if no biometrics stored.
        """
        self.conn.row_factory = sqlite3.Row
        row = self.conn.execute(
            """SELECT date, hrv_rmssd, resting_hr, sleep_quality_score
               FROM biometrics
               WHERE hrv_rmssd IS NOT NULL OR resting_hr IS NOT NULL
               ORDER BY date DESC
               LIMIT 1"""
        ).fetchone()
        self.conn.row_factory = None

        if not row:
            return None

        return {
            "date": row["date"],
            "hrv_rmssd": row["hrv_rmssd"],
            "resting_hr": row["resting_hr"],
            "sleep_quality_score": row["sleep_quality_score"],
        }

    def get_hrv_history(self, days: int = 14) -> list[float]:
        """Get HRV values for the last N days, ordered oldest-first.

        Only returns days where hrv_rmssd is not NULL.
        This is the format compute_readiness() expects.
        """
        rows = self.conn.execute(
            """SELECT hrv_rmssd FROM biometrics
               WHERE hrv_rmssd IS NOT NULL
               ORDER BY date DESC
               LIMIT ?""",
            (days,),
        ).fetchall()
        # Reverse to oldest-first
        return [row[0] for row in reversed(rows)]

    # -------------------------------------------------------------------
    # Nutrition storage (Phase 14)
    # -------------------------------------------------------------------

    def store_nutrition(
        self,
        date_str: str,
        calories: int | None,
        protein_g: float | None,
        carbs_g: float | None,
        fat_g: float | None,
    ) -> None:
        """Store a day's nutrition intake (INSERT OR REPLACE by date)."""
        with self.conn:
            self.conn.execute(
                """INSERT OR REPLACE INTO nutrition_daily
                   (date, calories, protein_g, carbs_g, fat_g)
                   VALUES (?, ?, ?, ?, ?)""",
                (date_str, calories, protein_g, carbs_g, fat_g),
            )

    def get_nutrition_history(
        self, days: int = 7, target_date: "date | None" = None
    ) -> list[dict]:
        """Get nutrition history for the last N days, sorted by date ascending.

        Only returns rows where calories is not null.
        Each dict has keys: date, calories, protein_g, carbs_g, fat_g.
        """
        from datetime import date as date_type, timedelta

        target = target_date or date_type.today()
        start_date = target - timedelta(days=days - 1)

        self.conn.row_factory = sqlite3.Row
        rows = self.conn.execute(
            """SELECT date, calories, protein_g, carbs_g, fat_g
               FROM nutrition_daily
               WHERE calories IS NOT NULL
                 AND date >= ?
                 AND date <= ?
               ORDER BY date ASC""",
            (start_date.isoformat(), target.isoformat()),
        ).fetchall()
        self.conn.row_factory = None

        return [
            {
                "date": row["date"],
                "calories": row["calories"],
                "protein_g": row["protein_g"],
                "carbs_g": row["carbs_g"],
                "fat_g": row["fat_g"],
            }
            for row in rows
        ]

    # -------------------------------------------------------------------
    # Cardio tracking (Phase 15)
    # -------------------------------------------------------------------

    def store_cardio_session(
        self,
        date_str: str,
        activity_name: str,
        duration_minutes: int | None,
        average_hr: int | None,
    ) -> None:
        """Store a completed cardio session (INSERT OR IGNORE -- idempotent)."""
        with self.conn:
            self.conn.execute(
                """INSERT OR IGNORE INTO cardio_sessions
                   (date, activity_name, duration_minutes, average_hr)
                   VALUES (?, ?, ?, ?)""",
                (date_str, activity_name, duration_minutes, average_hr),
            )

    def get_cardio_sessions_this_week(
        self, reference_date: "date | None" = None
    ) -> tuple[int, list[dict]]:
        """Get completed cardio sessions for the Monday-Sunday week containing reference_date.

        Args:
            reference_date: Date within the target week (default: today).

        Returns:
            Tuple of (count, list of session dicts).
            Each dict has keys: date, activity_name, duration_minutes, average_hr.
        """
        from datetime import date as date_type, timedelta

        target = reference_date or date_type.today()
        # Monday = 0 in weekday()
        monday = target - timedelta(days=target.weekday())
        sunday = monday + timedelta(days=6)

        self.conn.row_factory = sqlite3.Row
        rows = self.conn.execute(
            """SELECT date, activity_name, duration_minutes, average_hr
               FROM cardio_sessions
               WHERE date >= ? AND date <= ?
               ORDER BY date ASC""",
            (monday.isoformat(), sunday.isoformat()),
        ).fetchall()
        self.conn.row_factory = None

        sessions = [
            {
                "date": row["date"],
                "activity_name": row["activity_name"],
                "duration_minutes": row["duration_minutes"],
                "average_hr": row["average_hr"],
            }
            for row in rows
        ]
        return len(sessions), sessions

    def get_ramp_state(self) -> dict | None:
        """Get the current cardio ramp-up state.

        Returns dict with ramp_week (int) and ramp_week_start_date (str),
        or None if no state has been initialized yet.
        """
        self.conn.row_factory = sqlite3.Row
        row = self.conn.execute(
            "SELECT ramp_week, ramp_week_start_date, updated_at FROM cardio_state WHERE id = 1"
        ).fetchone()
        self.conn.row_factory = None

        if not row:
            return None

        return {
            "ramp_week": row["ramp_week"],
            "ramp_week_start_date": row["ramp_week_start_date"],
            "updated_at": row["updated_at"],
        }

    def update_ramp_state(self, ramp_week: int, week_start_date: str) -> None:
        """Upsert the cardio ramp-up state (singleton row, id=1)."""
        now_str = datetime.now(timezone.utc).isoformat()
        with self.conn:
            self.conn.execute(
                """INSERT INTO cardio_state (id, ramp_week, ramp_week_start_date, updated_at)
                   VALUES (1, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                       ramp_week = excluded.ramp_week,
                       ramp_week_start_date = excluded.ramp_week_start_date,
                       updated_at = excluded.updated_at""",
                (ramp_week, week_start_date, now_str),
            )

    def get_readiness_distribution(self, days: int = 7) -> dict:
        """Get readiness color distribution from recent biometrics.

        Computes green/yellow/red counts based on HRV vs rolling baseline,
        using the same thresholds as compute_readiness (green > 1.05, red < 0.85).

        Args:
            days: Number of recent days to analyze.

        Returns:
            Dict with green_count, yellow_count, red_count, total keys.
        """
        rows = self.conn.execute(
            """SELECT hrv_rmssd FROM biometrics
               WHERE hrv_rmssd IS NOT NULL
               ORDER BY date DESC
               LIMIT ?""",
            (days + 14,),  # extra days for baseline computation
        ).fetchall()

        result = {"green_count": 0, "yellow_count": 0, "red_count": 0, "total": 0}

        if len(rows) < 2:
            return result

        # All HRV values, most-recent-first
        all_hrv = [r[0] for r in rows]

        # For each of the recent N days, compare against a rolling average
        # of the REMAINING older values
        recent_count = min(days, len(all_hrv))
        for i in range(recent_count):
            # Baseline: average of values older than this one
            older = all_hrv[i + 1:]
            if not older:
                continue
            baseline = sum(older) / len(older)
            if baseline == 0:
                continue

            ratio = all_hrv[i] / baseline
            result["total"] += 1

            if ratio > 1.05:
                result["green_count"] += 1
            elif ratio < 0.85:
                result["red_count"] += 1
            else:
                result["yellow_count"] += 1

        return result

    # -------------------------------------------------------------------
    # Reply infrastructure (Phase 16)
    # -------------------------------------------------------------------

    def store_brief_message(
        self,
        date_str: str,
        message_id: str,
        brief_text: str,
        brief_type: str = "morning",
    ) -> None:
        """Store a sent brief's Message-ID and text for reply matching."""
        with self.conn:
            self.conn.execute(
                """INSERT INTO brief_messages (date, message_id, sent_at, brief_text, brief_type)
                   VALUES (?, ?, ?, ?, ?)""",
                (date_str, message_id, datetime.now(timezone.utc).isoformat(), brief_text, brief_type),
            )

    def get_today_message_ids(self, date_str: str) -> list[str]:
        """Get all Message-IDs for briefs sent on a given date."""
        rows = self.conn.execute(
            "SELECT message_id FROM brief_messages WHERE date = ? ORDER BY sent_at",
            (date_str,),
        ).fetchall()
        return [row[0] for row in rows]

    def get_brief_text_for_message(self, message_id: str) -> str | None:
        """Get the brief plain text for a given Message-ID."""
        row = self.conn.execute(
            "SELECT brief_text FROM brief_messages WHERE message_id = ?",
            (message_id,),
        ).fetchone()
        return row[0] if row else None

    def is_system_message_id(self, message_id: str) -> bool:
        """Check if a Message-ID belongs to a brief we sent."""
        row = self.conn.execute(
            "SELECT 1 FROM brief_messages WHERE message_id = ? LIMIT 1",
            (message_id,),
        ).fetchone()
        return row is not None

    def is_reply_processed(self, reply_message_id: str) -> bool:
        """Check if a reply has already been processed (dedup guard)."""
        row = self.conn.execute(
            "SELECT 1 FROM reply_log WHERE reply_message_id = ? LIMIT 1",
            (reply_message_id,),
        ).fetchone()
        return row is not None

    def log_reply(self, date_str: str, reply_message_id: str, intent: str) -> None:
        """Log a processed reply for dedup and daily cap tracking."""
        with self.conn:
            self.conn.execute(
                """INSERT INTO reply_log (date, reply_message_id, intent, processed_at)
                   VALUES (?, ?, ?, ?)""",
                (date_str, reply_message_id, intent, datetime.now(timezone.utc).isoformat()),
            )

    def get_reply_count_for_date(self, date_str: str) -> int:
        """Get the number of replies processed on a given date (for daily cap)."""
        row = self.conn.execute(
            "SELECT COUNT(*) FROM reply_log WHERE date = ?",
            (date_str,),
        ).fetchone()
        return row[0] if row else 0

    def get_user_mode(self) -> dict | None:
        """Get the current user mode (sick/vacation) or None if no active mode."""
        self.conn.row_factory = sqlite3.Row
        row = self.conn.execute(
            "SELECT mode, started_at, expires_at FROM user_modes WHERE id = 1"
        ).fetchone()
        self.conn.row_factory = None

        if not row or row["mode"] is None:
            return None

        return {
            "mode": row["mode"],
            "started_at": row["started_at"],
            "expires_at": row["expires_at"],
        }

    def set_user_mode(self, mode: str, started_at: str, expires_at: str) -> None:
        """Set or update the user mode (sick/vacation) with expiry."""
        now_str = datetime.now(timezone.utc).isoformat()
        with self.conn:
            self.conn.execute(
                """INSERT INTO user_modes (id, mode, started_at, expires_at, updated_at)
                   VALUES (1, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                       mode = excluded.mode,
                       started_at = excluded.started_at,
                       expires_at = excluded.expires_at,
                       updated_at = excluded.updated_at""",
                (mode, started_at, expires_at, now_str),
            )

    def clear_user_mode(self) -> None:
        """Clear the active user mode (return to normal operation)."""
        now_str = datetime.now(timezone.utc).isoformat()
        with self.conn:
            self.conn.execute(
                """INSERT INTO user_modes (id, mode, started_at, expires_at, updated_at)
                   VALUES (1, NULL, NULL, NULL, ?)
                   ON CONFLICT(id) DO UPDATE SET
                       mode = NULL,
                       started_at = NULL,
                       expires_at = NULL,
                       updated_at = excluded.updated_at""",
                (now_str,),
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

    def get_last_exercise_sets(self, exercise_name: str, n_sessions: int = 1) -> list[dict]:
        """Get sets for a specific exercise from the last N sessions containing it.

        Returns list of dicts ordered most-recent-first:
        [{"session_date": str (ISO), "session_title": str, "sets": [ExerciseSet, ...]}]

        Only includes sessions that actually contain the named exercise.
        """
        self.conn.row_factory = sqlite3.Row
        # Find workout_ids that contain this exercise, ordered most-recent-first
        workout_rows = self.conn.execute(
            """SELECT DISTINCT w.id, w.title, w.start_time
               FROM workouts w
               JOIN exercise_sets es ON es.workout_id = w.id
               WHERE es.exercise_name = ?
               ORDER BY w.start_time DESC
               LIMIT ?""",
            (exercise_name, n_sessions),
        ).fetchall()

        if not workout_rows:
            self.conn.row_factory = None
            return []

        workout_ids = [r["id"] for r in workout_rows]
        workout_info = {r["id"]: r for r in workout_rows}

        # Fetch all sets for these workouts for this exercise
        placeholders = ",".join("?" * len(workout_ids))
        set_rows = self.conn.execute(
            f"""SELECT workout_id, exercise_name, set_index, set_type,
                       weight_kg, reps, duration_seconds, distance_meters, rpe
                FROM exercise_sets
                WHERE workout_id IN ({placeholders})
                  AND exercise_name = ?
                ORDER BY set_index""",
            (*workout_ids, exercise_name),
        ).fetchall()
        self.conn.row_factory = None

        # Group sets by workout_id, preserve workout order
        sets_by_workout: dict[str, list[ExerciseSet]] = {wid: [] for wid in workout_ids}
        for row in set_rows:
            sets_by_workout[row["workout_id"]].append(
                ExerciseSet(
                    exercise_name=row["exercise_name"],
                    set_index=row["set_index"],
                    weight_kg=row["weight_kg"],
                    reps=row["reps"],
                    duration_seconds=row["duration_seconds"],
                    distance_meters=row["distance_meters"],
                    rpe=row["rpe"],
                    set_type=row["set_type"],
                )
            )

        return [
            {
                "session_date": workout_info[wid]["start_time"],
                "session_title": workout_info[wid]["title"],
                "sets": sets_by_workout[wid],
            }
            for wid in workout_ids
        ]

    def get_exercise_attempt_history(self, exercise_name: str, n_attempts: int = 3) -> list[dict]:
        """Get the best set per session for a specific exercise, last N sessions.

        Returns list of dicts ordered most-recent-first:
        [{"session_date": str (ISO), "best_weight_kg": float, "best_reps": int, "volume": float}]

        "Best" = highest (weight_kg * reps) product. Volume = weight_kg * reps for that set.
        """
        self.conn.row_factory = sqlite3.Row
        rows = self.conn.execute(
            """SELECT w.start_time AS session_date,
                      es.weight_kg AS best_weight_kg,
                      es.reps AS best_reps,
                      (es.weight_kg * es.reps) AS volume
               FROM exercise_sets es
               JOIN workouts w ON w.id = es.workout_id
               INNER JOIN (
                   SELECT es2.workout_id, MAX(es2.weight_kg * es2.reps) AS max_vol
                   FROM exercise_sets es2
                   WHERE es2.exercise_name = ?
                     AND es2.weight_kg IS NOT NULL
                     AND es2.reps IS NOT NULL
                   GROUP BY es2.workout_id
               ) best ON es.workout_id = best.workout_id
                      AND (es.weight_kg * es.reps) = best.max_vol
               WHERE es.exercise_name = ?
                 AND es.weight_kg IS NOT NULL
                 AND es.reps IS NOT NULL
               GROUP BY w.id
               ORDER BY w.start_time DESC
               LIMIT ?""",
            (exercise_name, exercise_name, n_attempts),
        ).fetchall()
        self.conn.row_factory = None

        return [
            {
                "session_date": row["session_date"],
                "best_weight_kg": row["best_weight_kg"],
                "best_reps": row["best_reps"],
                "volume": row["volume"],
            }
            for row in rows
        ]

    def had_workout_on(self, target_date: date) -> bool:
        """Check if a workout occurred on the given date."""
        date_str = target_date.isoformat()
        row = self.conn.execute(
            "SELECT 1 FROM workouts WHERE date(start_time) = ? LIMIT 1",
            (date_str,),
        ).fetchone()
        return row is not None

    def get_last_session_info(self) -> dict | None:
        """Get the most recent workout's title and date.

        Returns {"title": str, "start_date": date, "session_key": str | None}
        or None if no workouts exist.
        The session_key is extracted by matching title against common patterns,
        but the caller should do the definitive matching against config sessions.
        """
        self.conn.row_factory = sqlite3.Row
        row = self.conn.execute(
            "SELECT title, start_time FROM workouts ORDER BY start_time DESC LIMIT 1"
        ).fetchone()
        self.conn.row_factory = None

        if not row:
            return None

        start_date = datetime.fromisoformat(row["start_time"]).date()
        title = row["title"]

        # Simple session key extraction: look for A/B/C or 1/2/3 pattern
        session_key = None
        title_upper = title.upper()
        for suffix in ("A", "B", "C", "1", "2", "3"):
            if title_upper.endswith(f" {suffix}") or title_upper.endswith(suffix):
                session_key = suffix
                break

        return {
            "title": title,
            "start_date": start_date,
            "session_key": session_key,
        }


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

    # --- Test get_last_exercise_sets ---
    bench_sets = store.get_last_exercise_sets("Bench Press", n_sessions=2)
    print(f"\nBench Press last 2 sessions: {len(bench_sets)} sessions found")
    for s in bench_sets:
        print(f"  {s['session_title']}: {len(s['sets'])} sets")
    assert len(bench_sets) == 2, f"Expected 2 sessions with Bench Press, got {len(bench_sets)}"

    squat_sets = store.get_last_exercise_sets("Squat", n_sessions=5)
    print(f"\nSquat sessions (asked 5, have 1): {len(squat_sets)} sessions found")
    assert len(squat_sets) == 1, f"Expected 1 session with Squat, got {len(squat_sets)}"

    missing_sets = store.get_last_exercise_sets("Curl", n_sessions=1)
    assert len(missing_sets) == 0, "Expected 0 sessions for non-existent exercise"

    # --- Test get_exercise_attempt_history ---
    bench_history = store.get_exercise_attempt_history("Bench Press", n_attempts=3)
    print(f"\nBench Press attempt history: {len(bench_history)} attempts")
    for h in bench_history:
        print(f"  {h['session_date']}: {h['best_weight_kg']}kg x {h['best_reps']} (vol={h['volume']})")
    assert len(bench_history) == 2, f"Expected 2 attempts, got {len(bench_history)}"
    # Most recent first: session2 best volume = max(82.5*8, 87.5*5) = 660 (82.5kg)
    # Session1 (updated) best volume = 82.5*8 = 660
    assert bench_history[0]["best_weight_kg"] == 82.5, (
        f"Most recent session best should be 82.5kg, got {bench_history[0]['best_weight_kg']}"
    )

    # --- Test get_last_session_info ---
    info = store.get_last_session_info()
    print(f"\nLast session: {info['title']} on {info['start_date']}")
    # Note: session1 was upserted with updated title, but session2 is still more recent
    assert info["title"] == "Full Body B", f"Expected 'Full Body B', got '{info['title']}'"
    assert info["session_key"] == "B", f"Expected session_key 'B', got '{info['session_key']}'"

    # --- Test get_last_session_info on empty DB ---
    empty_store = WorkoutStore(":memory:")
    assert empty_store.get_last_session_info() is None, "Empty DB should return None"
    empty_store.close()

    store.close()
    print("\nAll methods OK")
