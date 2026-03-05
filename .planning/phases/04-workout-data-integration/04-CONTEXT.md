# Phase 4: Workout Data Integration - Context

**Gathered:** 2026-03-05
**Status:** Ready for planning

<domain>
## Phase Boundary

Ingest workout history from Hevy API (primary) with Strong CSV as fallback, store in SQLite for history queries. Pipeline needs last 3 sessions, per-exercise PRs, and weekly volume for the morning brief. Creating coaching logic from this data is Phase 6.

</domain>

<decisions>
## Implementation Decisions

### Data source priority
- Hevy is the primary and active workout tracker — user has Hevy API key
- Hevy API is the primary data source
- Strong CSV is fallback only — delivered via local file path (not Google Drive), keeps it simple
- Fallback chain: Hevy API → Strong CSV → cached SQLite data
- If Hevy fails on a run, try Strong CSV, then fall back to whatever's already in SQLite

### Workout data model
- Workouts are named in Hevy (e.g., "Session A", "Session B") — session type can be identified by name
- Straight sets only — no supersets, drop sets, or special set types to handle
- PR definition: heaviest weight at any rep count for that exercise (simple max weight)
- Store all sets including warm-ups — filter at query time if needed for working sets only

### History depth & sync
- Import all available history on first run — full PR history and long-term trends
- Daily sync: incremental, only fetch workouts newer than last synced date
- Detect edits: re-fetch recent window and update SQLite if data changed
- Duplicate handling: never mix sources — if Hevy works, ignore CSV entirely

### SQLite storage scope
- Schema designed for what the brief needs: last 3 sessions + all-time PRs, extensible for later analytics
- Exercise names stored as-is from source — no cross-source normalization needed since Hevy is primary
- Muscle group mapping: Claude's discretion based on what Phase 6 coaching engine needs
- Database location: project root (workout_data.db), consistent with token_store.json

### Claude's Discretion
- Exact SQLite schema design (tables, indexes, queries)
- Whether to add muscle group mapping now or defer
- Strong CSV parsing details (column mapping, edge cases)
- Hevy API pagination and rate limit handling

</decisions>

<specifics>
## Specific Ideas

- User actively uses Hevy with named sessions (Session A, B, C) — session identification is straightforward
- Straight sets only simplifies the data model significantly — no need for superset grouping or drop set logic
- All-time PR = max weight ever lifted, regardless of reps — simple and useful for "you lifted X last time, try X+5"

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 04-workout-data-integration*
*Context gathered: 2026-03-05*
