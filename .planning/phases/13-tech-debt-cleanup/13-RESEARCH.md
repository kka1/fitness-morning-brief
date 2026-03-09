# Phase 13: Tech Debt Cleanup - Research

**Researched:** 2026-03-09
**Domain:** Python refactoring, test architecture, logging standardization
**Confidence:** HIGH

## Summary

This phase wires orphaned coaching functions into the live pipeline, rewrites E2E tests as black-box subprocess tests, and standardizes logging. All code already exists -- the work is integration and replacement, not new feature development.

The key insight: `determine_today_plan()` and `compute_overload_targets()` already exist in engine.py with full implementations (stall detection, auto-deload, rest day logic, recovery suggestions). They just need to replace the simpler functions currently used in main.py. The E2E test (`test_e2e.py`) currently reimplements the entire pipeline with mock patches instead of testing `main.py` as a subprocess. Withings error paths in `data_fetchers.py` use `print()` despite the file already having a `logger` instance.

**Primary recommendation:** Wire `determine_today_plan()` to replace both `determine_next_session()` and the manual last_weights logic in main.py, then rewrite test_e2e.py to invoke `python main.py --brief --dry-run` as a subprocess and validate its output artifacts.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- Full replacement: `compute_overload_targets()` replaces `_per_exercise_advice()` entirely -- remove the old function
- Full replacement: `determine_today_plan()` replaces `determine_next_session()` entirely -- remove the old function
- Stall/deload info embedded in the Claude prompt data (not post-processing) so Claude naturally incorporates deload reasoning into coaching notes
- When auto-deload triggers, the morning brief should explain why (e.g., "auto-deload after 3 sessions at same weight")
- Skip workout fetch (Hevy/Strong sync) on rest days -- still fetch biometrics and Withings
- Different email subject line for rest days (e.g., rest/recovery themed instead of standard training brief)
- Recovery-focused tone: emphasize sleep quality, HRV trend, active recovery suggestions
- Specific recovery suggestions: Claude suggests 1-2 concrete recovery activities based on yesterday's training and current readiness
- Body Recomp Pulse section always shown, including rest days
- Red HRV on training day: flag only -- pass to Claude for decision (may recommend rest or deload session), don't auto-override
- Rest-day macro adjustments: Claude decides based on rest day context in prompt (no hardcoded rules)
- WARNING for recoverable Withings errors (stale data fallback), ERROR for fatal failures

### Claude's Discretion
- Logger namespace pattern (shared 'fitness_brief' vs per-module like 'fitness_brief.withings')
- Whether to audit all files for print() or scope to Withings only
- Whether user-facing CLI output (--fetch, --dry-run) stays as print() or moves to logging
- E2E test rewrite approach (not discussed -- Claude has full flexibility on test architecture)

### Deferred Ideas (OUT OF SCOPE)
None -- discussion stayed within phase scope
</user_constraints>

## Standard Stack

No new libraries needed. This phase uses only what's already in the project.

### Core (already present)
| Library | Purpose | How Used in This Phase |
|---------|---------|----------------------|
| `subprocess` | stdlib | E2E test runs main.py as child process |
| `logging` | stdlib | Replace print() in Withings error paths |
| `unittest` / `pytest` | stdlib / existing | E2E test structure (optional framework) |
| `json` | stdlib | Parse dry-run output artifacts |
| `tempfile` | stdlib | Isolated test directories for E2E |

### No New Dependencies
This is purely internal refactoring. Zero new pip installs.

## Architecture Patterns

### Pattern 1: Wiring determine_today_plan() into main.py

**Current state (main.py lines 328-378):**
```
determine_next_session() called with last_session_key
Manual last_weights dict built per-exercise
format_session_plan() uses _per_exercise_advice() internally
```

**Target state:**
```
determine_today_plan() called with:
  - last_session_title (from store.get_last_session_info()["title"])
  - last_session_date (from store.get_last_session_info()["start_date"])
  - config.SESSIONS
  - readiness.status.value
  - exercise_history (from store.get_exercise_attempt_history() per exercise)
  - exercise_last_sets (from store.get_last_exercise_sets() per exercise)
Returns: SessionPlan dataclass with everything pre-computed
```

**Key integration points:**
1. `SessionPlan.is_rest_day` controls whether workout fetch is skipped
2. `SessionPlan.targets` replaces the manual `last_weights` dict
3. `SessionPlan.reasoning` gets embedded in the Claude prompt
4. `SessionPlan.rest_day_suggestion` provides recovery activity context
5. Stall/deload info from `ExerciseTarget.stalled`, `.auto_deloaded`, `.reasoning` goes into prompt

**Data flow change in main.py --brief path:**
```
BEFORE:
  sync_workouts()  -- always
  fetch_biometrics()
  fetch_withings()
  compute_readiness()
  determine_next_session()  -- simple rotation
  manual last_weights loop
  format_session_plan()  -- uses _per_exercise_advice()
  build_prompts()
  generate_brief()
  send_email()

AFTER:
  compute_readiness()  -- moved up (needed for determine_today_plan)
  fetch_biometrics()
  fetch_withings()
  determine_today_plan()  -- returns SessionPlan
  IF workout day: sync_workouts()
  IF rest day: skip workout sync
  format_session_plan_v2()  -- uses SessionPlan.targets
  build_prompts()  -- include stall/deload reasoning
  generate_brief()
  send_email()  -- different subject for rest days
```

**CRITICAL ordering issue:** `determine_today_plan()` needs `last_session_date` from the workout store, but if we skip workout sync on rest days, we need the store to already have data from previous runs. The store is SQLite-persisted, so previous run data is available. But we still need to call `store.get_last_session_info()` before deciding to skip sync.

**Recommended order:**
1. Fetch biometrics + Withings (always)
2. Compute readiness (always)
3. Open workout store (always -- reads from persistent SQLite)
4. Get last_session_info from store (always)
5. Call determine_today_plan() (always)
6. If workout day: sync_workouts() to get latest data
7. Build prompts with SessionPlan data
8. Generate and send

### Pattern 2: Rest Day Behavior

**Email subject differentiation:**
```python
if session_plan.is_rest_day:
    subject = f"Recovery Day Brief -- {today_label}"
else:
    subject = f"Your Morning Training Brief -- {today_label}"
```

**Prompt modifications for rest days:**
- Include `SessionPlan.rest_day_suggestion` in user prompt
- Include `SessionPlan.tomorrow_session_name` and `SessionPlan.tomorrow_targets` as preview
- System prompt already has readiness-aware coaching; add rest-day context

**Body Recomp Pulse:** Always shown (user decision). No code change needed -- it's already always rendered if Withings data exists.

### Pattern 3: Embedding Stall/Deload in Claude Prompt

For each exercise in the session, include in the user prompt:
```
- Bench Press: target 140lb x 5-8 (last: 135lb x 8, INCREASE +5lb)
- Squat: target 175lb x 5-8 (STALLED 3 sessions at 185lb -- AUTO-DELOAD to 167lb, rebuild)
- RDL: target 135lb x 8-10 (repeat -- failed to hit 8 reps last session, 2/3 toward deload)
```

The `ExerciseTarget.reasoning` field already formats this text. Wire it directly into the prompt.

### Pattern 4: E2E Test as Subprocess (Black-Box)

**Current problem:** test_e2e.py copies the entire main.py logic and re-implements it with mock.patch. When main.py changes, the test doesn't catch regressions because it tests its own copy.

**Target approach:**
```python
import subprocess

def run_pipeline(extra_args=None, env_overrides=None):
    """Run main.py --brief --dry-run as subprocess, return exit code + outputs."""
    cmd = [sys.executable, "main.py", "--brief", "--dry-run"]
    if extra_args:
        cmd.extend(extra_args)

    env = os.environ.copy()
    if env_overrides:
        env.update(env_overrides)

    result = subprocess.run(
        cmd, capture_output=True, text=True, timeout=120, env=env
    )
    return result

def test_happy_path():
    result = run_pipeline()
    assert result.returncode == 0
    # Check dry-run HTML output was saved
    # Parse logs for expected step completions
    # Validate saved HTML file exists and has expected sections
```

**Validation strategy:**
1. Check exit code (0 = success)
2. Parse stdout/stderr for expected log messages
3. Check dry-run output file exists at `logs/dry_run/brief_YYYY-MM-DD.html`
4. Validate HTML file contains expected sections (readiness, session, recomp, coaching)
5. For degradation tests: set env vars to trigger failures (e.g., bad API keys)

**No mock patches needed** -- the subprocess runs the real main.py code. Degradation can be tested by:
- Temporarily renaming token files
- Setting invalid API keys in env
- Or: adding a `--mock-source-failure` flag to main.py itself for testability

### Pattern 5: Logging Standardization

**Recommendation: Per-module loggers under shared namespace.**
```python
# data_fetchers.py
logger = logging.getLogger("fitness_brief.data")  # already uses "fitness_brief"

# engine.py
logger = logging.getLogger("fitness_brief.engine")  # already uses "fitness_brief"
```

Actually, the codebase already uses `logging.getLogger("fitness_brief")` consistently in both engine.py and data_fetchers.py. Keep this pattern -- per-module child loggers add complexity without value in a small project. The single namespace works fine.

**Withings print() to logger conversions:**
```python
# Line 409: print(f"Withings fetch error: {e}")
# REPLACE WITH:
logger.warning("Withings fetch error (falling back to empty): %s", e)

# Line 508: print(f"Withings history fetch error: {e}")
# REPLACE WITH:
logger.warning("Withings history fetch error: %s", e)
```

Both are recoverable (return empty data), so WARNING level per user decision.

**CLI print() statements (lines 518-532, 955-985):** These are in `if __name__ == "__main__"` test blocks at the bottom of data_fetchers.py. These are user-facing CLI output for manual testing (`python data_fetchers.py`). **Recommendation: Leave as print().** They are CLI diagnostic tools, not production pipeline code. The logging module is for the automated pipeline; print() is appropriate for interactive CLI output.

**Broader audit beyond Withings:** Scanning all files, the print() statements break down as:
- `main.py` (52 occurrences): Mix of CLI output (--fetch, --dry-run, --sync-workouts) and pipeline output. CLI flags should stay as print(). The `print("=" * 60)` brief output in --brief mode should stay (user-facing terminal output).
- `data_fetchers.py` (48): Two Withings error prints need fixing. Rest are in `__main__` test blocks.
- `test_e2e.py` (54): Test output -- will be rewritten anyway.
- Other files: `__main__` test blocks and setup scripts -- appropriate as print().

**Recommendation: Fix only the 2 Withings error print() statements.** Everything else is either CLI output or will be rewritten (test_e2e.py).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Session planning | New session logic | `determine_today_plan()` already in engine.py | It already handles rotation, rest days, stall detection, deload |
| Progressive overload | Manual weight calculation | `compute_overload_targets()` already in engine.py | Already handles stall detection, auto-deload, bodyweight exercises |
| E2E test mocking | Complex mock.patch setup | `subprocess.run()` on main.py | Black-box testing catches integration bugs that mocks miss |

## Common Pitfalls

### Pitfall 1: Chicken-and-egg with workout sync and rest day detection
**What goes wrong:** determine_today_plan() needs last_session_date from the store, but you might skip workout sync on rest days. If store has no data (first run), you can't determine if it's a rest day.
**Why it happens:** The decision "skip sync on rest days" creates a dependency cycle.
**How to avoid:** Always read from the persistent SQLite store before deciding. The store retains data across runs. Only skip the *sync* step (network call), not the store *read*.
**Warning signs:** First-ever run with empty store -- handle as "workout day, start at session 1" (determine_today_plan already handles this with `last_session_date is None`).

### Pitfall 2: Breaking format_session_plan() signature
**What goes wrong:** format_session_plan() currently takes `next_session` dict and `last_weights` dict. When switching to SessionPlan, the signature needs to change but the function is called in multiple places.
**Why it happens:** format_session_plan() is used in both main.py and test_e2e.py.
**How to avoid:** Create a new function (e.g., `format_session_plan_from_targets()`) that takes SessionPlan, or update the existing function with backward-compatible defaults. Since test_e2e.py is being rewritten anyway, a clean break is fine.

### Pitfall 3: determine_today_plan() uses date.today() internally
**What goes wrong:** The function calls `date.today()` on line 548, making it hard to test with specific dates.
**Why it happens:** The function was written to be called in production, not in tests.
**How to avoid:** For this phase, this is acceptable since E2E tests run against real dates. If unit testing is needed later, inject `today` as a parameter.

### Pitfall 4: Removing _per_exercise_advice() breaks format_session_plan()
**What goes wrong:** `format_session_plan()` (line 1048) calls `_per_exercise_advice()` for each exercise. Removing `_per_exercise_advice()` without updating `format_session_plan()` breaks the pipeline.
**Why it happens:** These functions are coupled.
**How to avoid:** Update `format_session_plan()` to use `ExerciseTarget.reasoning` from the SessionPlan instead of calling `_per_exercise_advice()`. Both functions get replaced together.

### Pitfall 5: E2E test needs real API credentials
**What goes wrong:** Subprocess-based E2E tests can't use mock.patch to simulate failures.
**Why it happens:** Subprocess runs in a separate process -- Python mocking doesn't cross process boundaries.
**How to avoid:** Two approaches:
1. Use `--dry-run` mode which still exercises most of the pipeline
2. Add environment variable flags for test mode (e.g., `MOCK_FITBIT_FAILURE=1`) -- but this adds production code for testing
3. **Recommended:** Test the happy path with real credentials via `--brief --dry-run`. Accept that degradation testing requires either real failures or a test harness flag in main.py.

## Code Examples

### Wiring determine_today_plan() in main.py (Step 5 replacement)

```python
# REPLACE the current Step 5 block (lines 316-378) with:

current_step = "determine session plan"
with log_step(logger, "Determine session plan"):
    store = WorkoutStore()  # reopen after biometrics stored

    last_info = store.get_last_session_info()

    # Build exercise history for stall detection
    exercise_history = {}
    exercise_last_sets = {}
    if last_info:
        # We need history for ALL exercises across all sessions
        for session_key in config.SESSIONS:
            for ex in config.SESSIONS[session_key]["exercises"]:
                name = ex["name"]
                exercise_history[name] = store.get_exercise_attempt_history(name, n_attempts=3)
                sets = store.get_last_exercise_sets(name, n_sessions=1)
                if sets and sets[0]["sets"]:
                    exercise_last_sets[name] = [
                        {"weight_kg": s.weight_kg, "reps": s.reps}
                        for s in sets[0]["sets"]
                    ]

    session_plan = determine_today_plan(
        last_session_title=last_info["title"] if last_info else None,
        last_session_date=last_info["start_date"] if last_info else None,
        sessions=config.SESSIONS,
        readiness_status=readiness.status.value,
        exercise_history=exercise_history,
        exercise_last_sets=exercise_last_sets,
    )

    if session_plan.is_rest_day:
        logger.info("Rest day: %s", session_plan.reasoning)
        # Skip workout sync on rest days
        next_session = None
        days_since_last = (date.today() - last_info["start_date"]).days if last_info else None
    else:
        logger.info("Workout day: Session %s (%s)", session_plan.session_key, session_plan.session_name)
        # Sync workouts for latest data
        # ... existing sync code ...

    store.close()
```

### Embedding stall/deload in prompt

```python
# In build_user_prompt() or the session plan formatter:

def format_targets_for_prompt(session_plan: SessionPlan) -> str:
    """Format ExerciseTarget data for Claude prompt."""
    if session_plan.is_rest_day:
        lines = [f"Rest day: {session_plan.reasoning}"]
        lines.append(f"Recovery suggestion: {session_plan.rest_day_suggestion}")
        if session_plan.tomorrow_session_name:
            lines.append(f"\nTomorrow's preview: {session_plan.tomorrow_session_name}")
            for t in session_plan.tomorrow_targets:
                lines.append(f"  - {t.reasoning}")
        return "\n".join(lines)

    lines = [f"Session {session_plan.session_key}: {session_plan.session_name}"]
    for target in session_plan.targets:
        prefix = ""
        if target.auto_deloaded:
            prefix = "[AUTO-DELOAD] "
        elif target.stalled:
            prefix = "[STALLED] "
        elif target.stall_count > 0:
            prefix = f"[{target.stall_count}/3 toward deload] "
        lines.append(f"  - {prefix}{target.reasoning}")

    if session_plan.is_deload_suggested:
        lines.append("\nDeload option (red readiness):")
        for t in session_plan.deload_targets:
            lines.append(f"  - {t.reasoning}")

    return "\n".join(lines)
```

### Withings logging fix

```python
# data_fetchers.py line 409:
# BEFORE: print(f"Withings fetch error: {e}")
# AFTER:
logger.warning("Withings fetch error (returning empty): %s", e)

# data_fetchers.py line 508:
# BEFORE: print(f"Withings history fetch error: {e}")
# AFTER:
logger.warning("Withings history fetch error: %s", e)
```

### E2E test as subprocess

```python
"""Black-box E2E test: runs main.py as a subprocess."""

import subprocess
import sys
from pathlib import Path

def run_brief_dry_run(timeout=120):
    """Run the pipeline in dry-run mode and return results."""
    result = subprocess.run(
        [sys.executable, "main.py", "--brief", "--dry-run"],
        capture_output=True, text=True, timeout=timeout,
    )
    return result

def test_happy_path():
    result = run_brief_dry_run()
    assert result.returncode == 0, f"Pipeline failed: {result.stderr}"

    # Check expected log messages in stdout
    assert "[  OK ] Fetch" in result.stdout or "OK" in result.stdout
    assert "[  OK ] Generate brief" in result.stdout or "Source:" in result.stdout

    # Check dry-run HTML output was saved
    from datetime import date
    html_path = Path("logs/dry_run") / f"brief_{date.today().isoformat()}.html"
    assert html_path.exists(), f"Dry-run HTML not saved at {html_path}"

    html = html_path.read_text()
    assert "<html" in html.lower()
    assert "readiness" in html.lower()

def test_pipeline_timeout():
    """Verify pipeline doesn't hang (120s subprocess timeout)."""
    try:
        result = run_brief_dry_run(timeout=120)
    except subprocess.TimeoutExpired:
        raise AssertionError("Pipeline exceeded 120s timeout")
```

## State of the Art

| Old Approach (current) | New Approach (this phase) | Impact |
|------------------------|--------------------------|--------|
| `determine_next_session()` -- simple rotation | `determine_today_plan()` -- rotation + rest day + stall detection | Pipeline proactively recommends rest days |
| `_per_exercise_advice()` -- basic weight/rep advice | `compute_overload_targets()` -- stall detection + auto-deload | Pipeline detects plateaus and auto-deloads |
| `test_e2e.py` -- reimplements pipeline with mocks | Subprocess-based black-box testing | Tests catch real integration bugs |
| `print()` for Withings errors | `logger.warning()` / `logger.error()` | Errors appear in log files, not just console |

**Deprecated after this phase:**
- `determine_next_session()` -- remove entirely
- `_per_exercise_advice()` -- remove entirely
- Current `test_e2e.py` implementation -- complete rewrite

## Open Questions

1. **E2E degradation testing without mocks**
   - What we know: Subprocess tests can't use mock.patch
   - What's unclear: Best way to simulate API failures in black-box tests
   - Recommendation: For this phase, test happy path via subprocess. Degradation testing could use env var flags (e.g., `TEST_FAIL_FITBIT=1`) checked in data_fetchers, but this adds test infrastructure to production code. Alternative: keep a simplified in-process degradation test alongside the subprocess happy-path test.

2. **format_session_plan() update scope**
   - What we know: It needs to consume SessionPlan instead of raw dicts
   - What's unclear: Whether to update in-place or create a new function
   - Recommendation: Update in-place since test_e2e.py (the other caller) is being rewritten. Add SessionPlan as first parameter, deprecate the old signature.

3. **Rest day detection timing vs workout sync**
   - What we know: SQLite store persists across runs, so last_session_date is available without syncing
   - What's unclear: Edge case where user just started (empty store) and first run happens to be a rest day
   - Recommendation: Empty store = workout day (start at session 1). This is already handled by `determine_today_plan()` when `last_session_date is None`.

## Sources

### Primary (HIGH confidence)
- Direct code analysis of engine.py (determine_today_plan, compute_overload_targets, SessionPlan, ExerciseTarget)
- Direct code analysis of main.py (current pipeline flow, determine_next_session usage)
- Direct code analysis of test_e2e.py (current test approach, mock patterns)
- Direct code analysis of data_fetchers.py (print statements, logger availability)
- v1-MILESTONE-AUDIT.md (tech debt items list)

### Secondary (MEDIUM confidence)
- Python subprocess documentation for E2E test pattern

## Metadata

**Confidence breakdown:**
- Coaching function wiring: HIGH -- all code exists, signatures documented, dataclasses defined
- Rest day behavior: HIGH -- SessionPlan already has is_rest_day, rest_day_suggestion, tomorrow preview
- Logging fix: HIGH -- 2 lines to change, logger already exists in file
- E2E test rewrite: MEDIUM -- approach is sound but degradation testing strategy has tradeoffs
- Integration ordering: HIGH -- analyzed all data dependencies in main.py

**Research date:** 2026-03-09
**Valid until:** No external dependencies -- valid indefinitely (internal refactoring)
