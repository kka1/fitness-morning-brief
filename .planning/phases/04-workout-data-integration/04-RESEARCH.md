# Phase 4: Workout Data Integration - Research

**Researched:** 2026-03-05
**Domain:** Hevy API integration, Strong CSV parsing, SQLite storage for workout data
**Confidence:** MEDIUM (Hevy API docs not fully accessible via Swagger, but data model verified via Python wrapper)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- Hevy is the primary and active workout tracker — user has Hevy API key
- Hevy API is the primary data source
- Strong CSV is fallback only — delivered via local file path (not Google Drive), keeps it simple
- Fallback chain: Hevy API -> Strong CSV -> cached SQLite data
- If Hevy fails on a run, try Strong CSV, then fall back to whatever's already in SQLite
- Workouts are named in Hevy (e.g., "Session A", "Session B") — session type can be identified by name
- Straight sets only — no supersets, drop sets, or special set types to handle
- PR definition: heaviest weight at any rep count for that exercise (simple max weight)
- Store all sets including warm-ups — filter at query time if needed for working sets only
- Import all available history on first run — full PR history and long-term trends
- Daily sync: incremental, only fetch workouts newer than last synced date
- Detect edits: re-fetch recent window and update SQLite if data changed
- Duplicate handling: never mix sources — if Hevy works, ignore CSV entirely
- Exercise names stored as-is from source — no cross-source normalization needed since Hevy is primary
- Database location: project root (workout_data.db), consistent with token_store.json

### Claude's Discretion
- Exact SQLite schema design (tables, indexes, queries)
- Whether to add muscle group mapping now or defer
- Strong CSV parsing details (column mapping, edge cases)
- Hevy API pagination and rate limit handling

### Deferred Ideas (OUT OF SCOPE)
None — discussion stayed within phase scope
</user_constraints>

## Summary

This phase integrates workout history from the Hevy API (primary) with Strong CSV as a local file fallback, storing everything in SQLite for history queries. The pipeline needs to provide: last 3 sessions with full set data, all-time per-exercise PRs (max weight), and weekly volume totals.

The Hevy API is a REST API at `api.hevyapp.com` authenticated via an `api-key` header. It returns structured JSON with Workout > Exercise > Set hierarchy. The workout data model maps cleanly to what the morning brief needs. The Strong CSV (already present in the project as `strong_export.csv`) uses semicolon delimiters with a "Rest Timer" row pattern that must be filtered out during parsing.

SQLite is the right storage choice — Python's built-in `sqlite3` module requires no additional dependencies. The schema should be designed around the query patterns: last N sessions, per-exercise PRs, and weekly volume aggregation.

**Primary recommendation:** Build a `WorkoutStore` class wrapping SQLite with methods matching the morning brief's query needs (`get_last_sessions(n)`, `get_exercise_prs()`, `get_weekly_volume()`), with a `WorkoutFetcher` that handles the Hevy API -> Strong CSV -> cached SQLite fallback chain.

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `sqlite3` | stdlib | Workout data persistence | Built into Python, zero dependencies, perfect for single-user local data |
| `requests` | >=2.31 | Hevy API HTTP calls | Already in project requirements.txt |
| `csv` | stdlib | Strong CSV parsing | Built-in, handles semicolon delimiters natively |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `dataclasses` | stdlib | WorkoutSession, ExerciseSet data contracts | Already used in project (BiometricData, BodyComposition pattern) |
| `datetime` | stdlib | Date parsing, sync window calculation | Already used throughout project |
| `pathlib` | stdlib | Database file path handling | Already used in config.py |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| sqlite3 | SQLAlchemy | Overkill for single-table queries; adds dependency |
| sqlite3 | TinyDB | Simpler but no SQL queries for aggregations like weekly volume |
| raw requests | hevy-api Python wrapper | Immature ("may abandon project"), adds dependency for 2 endpoints |

**Installation:** No new packages needed. All dependencies already in `requirements.txt`.

## Architecture Patterns

### Recommended Project Structure
```
fitness-brief/
├── workout_store.py     # SQLite schema, data access layer, query methods
├── workout_fetchers.py  # Hevy API client, Strong CSV parser, fallback chain
├── workout_data.db      # SQLite database (git-ignored)
├── data_fetchers.py     # Existing: Fitbit + Withings fetchers
├── config.py            # Existing: add HEVY_API_KEY (already there)
└── strong_export.csv    # Existing: Strong CSV fallback file
```

### Pattern 1: Frozen Dataclass Data Contracts
**What:** Use frozen dataclasses for workout data, matching existing BiometricData and BodyComposition patterns.
**When to use:** All data flowing between fetcher, store, and engine layers.
**Example:**
```python
from dataclasses import dataclass, fields
from datetime import datetime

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
    set_type: str = "normal"  # normal, warmup, etc.

    @property
    def weight_lbs(self) -> float | None:
        if self.weight_kg is not None:
            return round(self.weight_kg * 2.20462, 1)
        return None

@dataclass(frozen=True)
class WorkoutSession:
    """A complete workout session."""
    id: str                          # Hevy workout ID or CSV-derived hash
    title: str                       # "Full Body 1", "Session A", etc.
    start_time: datetime
    end_time: datetime | None = None
    duration_seconds: int | None = None
    exercises: tuple[ExerciseSet, ...] = ()
    source: str = "hevy"             # "hevy" or "strong_csv"

    @property
    def has_any_data(self) -> bool:
        return len(self.exercises) > 0

    def to_dict(self) -> dict:
        return {
            f.name: (getattr(self, f.name).isoformat()
                     if isinstance(getattr(self, f.name), datetime)
                     else getattr(self, f.name))
            for f in fields(self)
            if f.name != "exercises"
        }
```

### Pattern 2: Fallback Chain with Source Tracking
**What:** Try Hevy first, fall back to CSV, then to cached SQLite. Never mix sources in a single sync run.
**When to use:** The main `fetch_workouts()` entry point.
**Example:**
```python
def fetch_and_sync_workouts(store: WorkoutStore) -> str:
    """Fetch workouts with fallback chain. Returns source used."""
    # Try Hevy API first
    if config.HEVY_API_KEY:
        try:
            sessions = fetch_from_hevy(store.get_last_sync_time("hevy"))
            store.upsert_sessions(sessions, source="hevy")
            return "hevy"
        except Exception as e:
            print(f"Hevy API error: {e}")

    # Fall back to Strong CSV
    csv_path = Path(config.STRONG_CSV_PATH)
    if csv_path.exists():
        try:
            sessions = parse_strong_csv(csv_path)
            store.upsert_sessions(sessions, source="strong_csv")
            return "strong_csv"
        except Exception as e:
            print(f"Strong CSV error: {e}")

    # Fall back to whatever is already in SQLite
    if store.has_any_data():
        return "cached"

    raise RuntimeError("No workout data available from any source")
```

### Pattern 3: Graceful Degradation (Matching Existing Project Style)
**What:** Return empty/default data on failure rather than crashing. Print errors but continue.
**When to use:** All external data fetching. Matches `fetch_withings_body_composition()` pattern.
**Example:**
```python
# From existing data_fetchers.py — follow this pattern:
except Exception as e:
    print(f"Withings fetch error: {e}")
    return BodyComposition(date=datetime.now())
```

### Anti-Patterns to Avoid
- **Mixing Hevy and CSV data in the same sync run:** User decision says "never mix sources." If Hevy works, ignore CSV entirely.
- **Storing derived data (PRs, volume) in SQLite:** Compute PRs and volume from raw set data at query time. Only store raw sets.
- **Building an ORM layer:** The queries are simple enough for raw SQL. Keep it direct.
- **Converting units at storage time:** Store weights in kg (Hevy's native format, Strong CSV's native format). Convert to lbs at display time using properties like the existing `weight_lbs` pattern.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| CSV parsing with semicolons | String splitting | `csv.reader(f, delimiter=';')` | Handles quoted fields, edge cases |
| SQLite connection management | Manual open/close | Context manager `with sqlite3.connect(db) as conn:` | Auto-commit/rollback |
| Date parsing from Hevy ISO format | Manual string slicing | `datetime.fromisoformat()` | Handles timezone offsets |
| Weight unit conversion | Inline math everywhere | Property on dataclass (`.weight_lbs`) | Single source of truth, matches existing pattern |
| Upsert logic | DELETE + INSERT | `INSERT OR REPLACE` with unique constraints | Atomic, handles edit detection |

**Key insight:** The project already has established patterns (frozen dataclasses, graceful degradation, property-based unit conversion). Follow them exactly rather than inventing new patterns.

## Common Pitfalls

### Pitfall 1: Hevy API Page Size Maximum of 10
**What goes wrong:** Requesting `pageSize=100` silently returns only 10 items, making it seem like there are fewer workouts than expected.
**Why it happens:** Hevy API caps `pageSize` at 10 (default 5).
**How to avoid:** Always paginate with `pageSize=10` and loop through all `page_count` pages for full history import.
**Warning signs:** "Only 10 workouts imported" when user has 100+.

### Pitfall 2: Strong CSV Uses Semicolons, Not Commas
**What goes wrong:** `csv.reader()` with default delimiter splits incorrectly, producing mangled data.
**Why it happens:** The actual `strong_export.csv` in this project uses `;` as delimiter (verified by reading the file). This is a Hevy CSV export format (user likely exported from Hevy, not Strong).
**How to avoid:** Use `csv.reader(f, delimiter=';')` explicitly.
**Warning signs:** First column contains the entire row as one string.

### Pitfall 3: "Rest Timer" Rows in CSV
**What goes wrong:** Including rest timer rows inflates set counts and produces sets with no weight/reps.
**Why it happens:** The CSV has a "Rest Timer" value in the "Set Order" column for every exercise between sets. The actual export has 893 set rows and 842 rest timer rows.
**How to avoid:** Filter: `if row['Set Order'] == 'Rest Timer': continue`
**Warning signs:** Set count is roughly double what expected; many sets with empty weight and reps.

### Pitfall 4: Weight in kg (CSV) vs lbs (config.yaml)
**What goes wrong:** Displaying CSV weights directly shows kg values but user expects lbs. Or comparing CSV weights to config.yaml PR weights (stored in lbs) fails.
**Why it happens:** Strong/Hevy CSV exports weight in kg. The project's config.yaml stores baselines and PRs in lbs.
**How to avoid:** Store in kg in SQLite (source of truth). Convert to lbs only at query/display time. Update PR comparison logic to convert consistently.
**Warning signs:** PRs seem impossibly low or exercise targets don't match.

### Pitfall 5: Incremental Sync Missing Edited Workouts
**What goes wrong:** User edits an old workout in Hevy (corrects a weight), but incremental sync only fetches new workouts and misses the edit.
**Why it happens:** Syncing only by "newer than last date" misses edits to old records.
**How to avoid:** Re-fetch a recent window (e.g., last 7 days of workouts) on every sync and use `INSERT OR REPLACE` to update changed data. Only skip pages of truly old workouts.
**Warning signs:** Weight corrections in Hevy not reflected in morning brief.

### Pitfall 6: Exercise Name Mismatch Between Hevy and Config
**What goes wrong:** config.yaml says "Romanian Deadlift (Barbell)" but Hevy stores it as "Barbell Romanian Deadlift" — PR lookups and session matching fail silently.
**Why it happens:** Exercise names differ between what user typed in config.yaml and what Hevy uses as its template names.
**How to avoid:** Store exercise names as-is from Hevy (per user decision). But log warnings when config.yaml exercise names don't match any stored exercises. Consider a name-mapping config if needed.
**Warning signs:** "No PRs recorded" despite having workout history.

## Code Examples

### Hevy API: Fetching Workouts with Pagination
```python
# Source: Hevy API docs (api.hevyapp.com/docs/) + remuzel/hevy-api Python wrapper
import requests
from datetime import datetime

HEVY_BASE_URL = "https://api.hevyapp.com"

def fetch_hevy_workouts(api_key: str, since: datetime | None = None) -> list[dict]:
    """Fetch all workouts from Hevy API, paginating through all pages.

    Args:
        api_key: Hevy API key (from .env)
        since: Only return workouts after this datetime (for incremental sync)

    Returns:
        List of workout dicts with exercises and sets
    """
    headers = {"api-key": api_key}
    all_workouts = []
    page = 1

    while True:
        resp = requests.get(
            f"{HEVY_BASE_URL}/v1/workouts",
            headers=headers,
            params={"page": page, "pageSize": 10},  # 10 is max
        )
        resp.raise_for_status()
        data = resp.json()

        workouts = data.get("workouts", [])
        if not workouts:
            break

        for w in workouts:
            workout_time = datetime.fromisoformat(w["start_time"])
            if since and workout_time <= since:
                # Reached already-synced workouts, stop
                return all_workouts
            all_workouts.append(w)

        # Check if we've reached the last page
        page_count = data.get("page_count", 1)
        if page >= page_count:
            break
        page += 1

    return all_workouts
```

### Hevy API: Workout Response Structure
```python
# Source: remuzel/hevy-api models (verified from GitHub source)
# A workout response from GET /v1/workouts looks like:
example_workout = {
    "id": "abc123",
    "title": "Full Body 1",           # Workout name (matches config.yaml session names)
    "description": "",
    "start_time": "2026-03-04T16:00:00Z",
    "end_time": "2026-03-04T17:15:00Z",
    "updated_at": "2026-03-04T17:15:00Z",
    "created_at": "2026-03-04T17:15:00Z",
    "exercises": [
        {
            "index": 0,
            "title": "Romanian Deadlift (Barbell)",
            "exercise_template_id": "tmpl_456",
            "superset_id": None,        # Not used — straight sets only
            "notes": "",
            "sets": [
                {
                    "index": 0,
                    "type": "normal",    # or "warmup"
                    "weight_kg": 70.31,  # Always in kg
                    "reps": 10,
                    "rpe": None,
                    "distance_meters": None,
                    "duration_seconds": None,
                },
            ],
        },
    ],
}
```

### Strong CSV Parsing
```python
# Source: Verified from actual strong_export.csv in project root
import csv
from datetime import datetime
from pathlib import Path

def parse_strong_csv(csv_path: Path) -> list[dict]:
    """Parse Strong/Hevy CSV export into structured workout data.

    CSV format (semicolon-delimited, all fields quoted):
    "Workout #";"Date";"Workout Name";"Duration (sec)";"Exercise Name";
    "Set Order";"Weight (kg)";"Reps";"RPE";"Distance (meters)";
    "Seconds";"Notes";"Workout Notes"

    Key quirks:
    - Delimiter is semicolon (;), not comma
    - "Rest Timer" rows in Set Order column must be filtered
    - Weight is in kg
    - Multiple rows per workout (one per set)
    - Workout # groups sets into sessions
    """
    workouts = {}  # workout_num -> {meta + exercises}

    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter=";")
        for row in reader:
            # Skip rest timer rows
            if row.get("Set Order", "").strip() == "Rest Timer":
                continue

            workout_num = row["Workout #"].strip('"')
            if workout_num not in workouts:
                workouts[workout_num] = {
                    "id": f"csv_{workout_num}",
                    "title": row["Workout Name"].strip('"'),
                    "start_time": row["Date"].strip('"'),
                    "duration_seconds": int(row["Duration (sec)"].strip('"') or 0),
                    "sets": [],
                }

            weight_str = row.get("Weight (kg)", "").strip('"')
            reps_str = row.get("Reps", "").strip('"')

            workouts[workout_num]["sets"].append({
                "exercise_name": row["Exercise Name"].strip('"'),
                "set_index": int(row["Set Order"].strip('"')) if row["Set Order"].strip('"').isdigit() else 0,
                "weight_kg": float(weight_str) if weight_str else None,
                "reps": int(reps_str) if reps_str else None,
                "rpe": float(row.get("RPE", "").strip('"')) if row.get("RPE", "").strip('"') else None,
            })

    return list(workouts.values())
```

### SQLite Schema
```python
# Recommended schema — stores raw set data, computes PRs/volume at query time

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS workouts (
    id TEXT PRIMARY KEY,           -- Hevy workout ID or "csv_{num}"
    title TEXT NOT NULL,           -- "Full Body 1", "Session A", etc.
    start_time TEXT NOT NULL,      -- ISO 8601 datetime
    end_time TEXT,                 -- ISO 8601 datetime (nullable)
    duration_seconds INTEGER,
    source TEXT NOT NULL DEFAULT 'hevy',  -- 'hevy' or 'strong_csv'
    synced_at TEXT NOT NULL        -- When this record was last synced
);

CREATE TABLE IF NOT EXISTS exercise_sets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workout_id TEXT NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
    exercise_name TEXT NOT NULL,
    set_index INTEGER NOT NULL,
    set_type TEXT NOT NULL DEFAULT 'normal',  -- 'normal', 'warmup', etc.
    weight_kg REAL,
    reps INTEGER,
    duration_seconds INTEGER,
    distance_meters REAL,
    rpe REAL,
    UNIQUE(workout_id, exercise_name, set_index)
);

-- Index for common queries
CREATE INDEX IF NOT EXISTS idx_workouts_start_time ON workouts(start_time DESC);
CREATE INDEX IF NOT EXISTS idx_exercise_sets_exercise ON exercise_sets(exercise_name);
CREATE INDEX IF NOT EXISTS idx_exercise_sets_workout ON exercise_sets(workout_id);
"""

# Key queries the morning brief needs:

# Last 3 sessions
LAST_N_SESSIONS_SQL = """
SELECT w.id, w.title, w.start_time, w.end_time, w.duration_seconds,
       es.exercise_name, es.set_index, es.set_type, es.weight_kg, es.reps, es.rpe
FROM workouts w
JOIN exercise_sets es ON es.workout_id = w.id
WHERE w.id IN (
    SELECT id FROM workouts ORDER BY start_time DESC LIMIT ?
)
ORDER BY w.start_time DESC, es.exercise_name, es.set_index;
"""

# All-time PRs (max weight per exercise)
PRS_SQL = """
SELECT exercise_name, MAX(weight_kg) as max_weight_kg,
       reps  -- reps at the max weight
FROM exercise_sets
WHERE weight_kg IS NOT NULL AND weight_kg > 0
GROUP BY exercise_name
ORDER BY exercise_name;
"""

# Weekly volume (total sets * reps * weight for last 7 days)
WEEKLY_VOLUME_SQL = """
SELECT es.exercise_name,
       SUM(es.weight_kg * es.reps) as volume_kg,
       COUNT(*) as total_sets
FROM exercise_sets es
JOIN workouts w ON w.id = es.workout_id
WHERE w.start_time >= date('now', '-7 days')
  AND es.weight_kg IS NOT NULL
  AND es.reps IS NOT NULL
GROUP BY es.exercise_name;
"""

# Upsert for edit detection
UPSERT_WORKOUT_SQL = """
INSERT OR REPLACE INTO workouts (id, title, start_time, end_time, duration_seconds, source, synced_at)
VALUES (?, ?, ?, ?, ?, ?, datetime('now'));
"""
```

### WorkoutStore Class Pattern
```python
import sqlite3
from pathlib import Path
from datetime import datetime

class WorkoutStore:
    """SQLite-backed workout data store with query methods for the morning brief."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._init_schema()

    def _init_schema(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript(SCHEMA_SQL)

    def upsert_sessions(self, sessions: list, source: str) -> int:
        """Insert or update workout sessions. Returns count of upserted workouts."""
        count = 0
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            for session in sessions:
                # Delete existing sets for this workout (clean replace)
                conn.execute("DELETE FROM exercise_sets WHERE workout_id = ?", (session["id"],))
                conn.execute(UPSERT_WORKOUT_SQL, (
                    session["id"], session["title"], session["start_time"],
                    session.get("end_time"), session.get("duration_seconds"), source,
                ))
                # Insert all sets
                for s in session.get("sets", session.get("exercises", [])):
                    conn.execute(
                        """INSERT INTO exercise_sets
                           (workout_id, exercise_name, set_index, set_type, weight_kg, reps, rpe)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (session["id"], s["exercise_name"], s["set_index"],
                         s.get("set_type", "normal"), s.get("weight_kg"),
                         s.get("reps"), s.get("rpe")),
                    )
                count += 1
        return count

    def get_last_sessions(self, n: int = 3) -> list[dict]:
        """Get last N workout sessions with their exercises and sets."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(LAST_N_SESSIONS_SQL, (n,)).fetchall()
        # Group rows by workout...
        return self._group_session_rows(rows)

    def get_exercise_prs(self) -> dict[str, dict]:
        """Get all-time PR (max weight) for each exercise."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(PRS_SQL).fetchall()
        return {
            row["exercise_name"]: {
                "weight_kg": row["max_weight_kg"],
                "weight_lbs": round(row["max_weight_kg"] * 2.20462, 1),
                "reps": row["reps"],
            }
            for row in rows
        }

    def get_last_sync_time(self, source: str) -> datetime | None:
        """Get the most recent start_time for workouts from a given source."""
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT MAX(start_time) FROM workouts WHERE source = ?", (source,)
            ).fetchone()
        if row and row[0]:
            return datetime.fromisoformat(row[0])
        return None

    def has_any_data(self) -> bool:
        """Check if any workout data exists in the store."""
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT COUNT(*) FROM workouts").fetchone()
        return row[0] > 0 if row else False
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Strong CSV only (no API) | Hevy API (REST, JSON) | Hevy launched API ~2024 | Direct API access, real-time sync possible |
| PRs stored in config.yaml | PRs computed from SQLite history | This phase | Single source of truth, auto-updated |
| Manual CSV export to Google Drive | Local file path (user decision) | Context discussion | Simpler, no Google Drive dependency |

**Deprecated/outdated:**
- The `prs:` section in config.yaml will become redundant once PRs are computed from workout history in SQLite. Keep it as a seed/override for now.

## Open Questions

1. **Hevy API rate limits**
   - What we know: No rate limit info found in documentation or third-party wrappers
   - What's unclear: Whether aggressive pagination (all history on first run) will hit limits
   - Recommendation: Add a small delay between pages (0.5s) on first full import. If 429 errors occur, implement exponential backoff. For daily sync (1-2 pages), this is unlikely to matter.

2. **Hevy workout event endpoint**
   - What we know: The chrisdoc/hevy-mcp server mentions `get-workout-events` for tracking edits/deletes, but this endpoint is NOT in the remuzel/hevy-api Python wrapper
   - What's unclear: Whether `GET /v1/workout_events` exists in the official API
   - Recommendation: Don't depend on it. Use the re-fetch-recent-window approach for edit detection instead (re-fetch last 7 days of workouts on each sync, `INSERT OR REPLACE`).

3. **PR query accuracy — max weight vs max weight at specific rep count**
   - What we know: User defined PR as "heaviest weight at any rep count" (simple max weight). The PRS_SQL query uses `MAX(weight_kg)` but the `reps` column in the result may not correspond to the row with max weight (SQLite quirk with GROUP BY).
   - What's unclear: Whether the user cares about reps at PR weight
   - Recommendation: Use a subquery or window function to get the reps associated with the max weight row: `SELECT exercise_name, weight_kg, reps FROM exercise_sets WHERE (exercise_name, weight_kg) IN (SELECT exercise_name, MAX(weight_kg) FROM exercise_sets GROUP BY exercise_name)`

4. **Muscle group mapping — now or later?**
   - What we know: Context says Claude's discretion. Phase 6 coaching engine may need it.
   - Recommendation: **Defer to Phase 6.** The data model stores `exercise_template_id` from Hevy which could be used to look up muscle groups via `/v1/exercise_templates/{id}`. Add an optional `muscle_group` column now but leave it NULL. Populate in Phase 6 if needed.

## Sources

### Primary (HIGH confidence)
- **Existing project code** — data_fetchers.py, config.py, engine.py, main.py (verified patterns, data contracts, config structure)
- **strong_export.csv** — Actual CSV in project root (verified semicolon delimiter, Rest Timer rows, 13 columns, 35 workouts, 893 set rows)
- **remuzel/hevy-api Python wrapper** (GitHub source) — Workout/Exercise/Set data model, all API endpoint URLs and parameters

### Secondary (MEDIUM confidence)
- **Hevy API Swagger** (api.hevyapp.com/docs/) — Confirmed endpoints exist but Swagger UI didn't render for content extraction
- **chrisdoc/hevy-mcp** (GitHub README) — Confirmed additional endpoints like workout_events, webhook subscriptions
- **WebSearch results** — Confirmed: pageSize max 10, api-key header auth, page/pageSize pagination params, Pro subscription required

### Tertiary (LOW confidence)
- **Hevy API rate limits** — No documentation found from any source. Rate limiting behavior unknown.
- **Workout events endpoint** — Mentioned in MCP server but not in Python wrapper; may or may not exist in official API.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - Using only stdlib (sqlite3, csv) + existing requests dependency
- Architecture: HIGH - Following established project patterns (frozen dataclasses, graceful degradation)
- Hevy API integration: MEDIUM - Data model verified but rate limits and some endpoints unverified
- Strong CSV parsing: HIGH - Verified against actual file in project
- SQLite schema: HIGH - Standard relational design for known query patterns
- Pitfalls: HIGH - Identified from actual data analysis (Rest Timer rows, semicolons, kg/lbs)

**Research date:** 2026-03-05
**Valid until:** 2026-04-05 (Hevy API is relatively new and may change)
