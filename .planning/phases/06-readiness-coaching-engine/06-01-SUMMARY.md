---
phase: "06"
plan: "01"
subsystem: "readiness-engine"
tags: ["hrv", "readiness", "sleep-modifier", "cold-start", "dataclass"]

dependency_graph:
  requires: ["01-foundation", "02-google-fit"]
  provides: ["ReadinessStatus enum", "ReadinessResult frozen dataclass", "upgraded compute_readiness()", "SLEEP_THRESHOLDS config"]
  affects: ["06-02 (prompt builder)", "06-03 (coaching engine)"]

tech_stack:
  added: []
  patterns: ["frozen dataclass with reasoning chain", "sleep modifier downgrade pattern", "cold start detection"]

key_files:
  created: []
  modified: ["engine.py", "config.py", "config.example.yaml"]

decisions:
  - id: "06-01-001"
    description: "14-day rolling average replaces 7-day for HRV baseline (fixes bug)"
  - id: "06-01-002"
    description: "Sleep modifier can only downgrade readiness (green->yellow, yellow->red), never upgrade"
  - id: "06-01-003"
    description: "build_user_prompt updated to accept ReadinessResult dataclass (backward-compatible with dict)"

metrics:
  duration: "~4min"
  completed: "2026-03-05"
---

# Phase 06 Plan 01: Readiness Scoring Engine Summary

**One-liner:** HRV readiness scorer with 14-day baseline, sleep quality downgrade modifier, cold start handling, and frozen dataclass with full reasoning chain.

## What Was Done

### Task 1: Add ReadinessStatus enum, ReadinessResult dataclass, and SLEEP_THRESHOLDS config
- Added `ReadinessStatus(str, Enum)` with GREEN/YELLOW/RED values following existing TrendDirection pattern
- Added `ReadinessResult` frozen dataclass with 12 fields: status, hrv_today, hrv_baseline, hrv_ratio, base_status, sleep_modifier_applied, sleep_hours, sleep_efficiency, cold_start, cold_start_days, baseline_days_needed, reasoning
- Added `SLEEP_THRESHOLDS` to config.py with defaults (min_hours: 6.0, min_efficiency_pct: 75)
- Added `sleep_thresholds` section to config.example.yaml

### Task 2: Upgrade compute_readiness() with full scoring logic
- **Signature change:** Now accepts `sleep_hours` and `sleep_efficiency` optional params, returns `ReadinessResult` (not dict)
- **14-day baseline:** Uses `mean(hrv_history[-14:])` instead of the previous 7-day window (bug fix)
- **Three branches:**
  1. No HRV data -> yellow with "No HRV data available" reasoning
  2. Cold start (<14 days) -> yellow with "Building your baseline (day N/14)" reasoning
  3. Full scoring -> HRV ratio verdict + optional sleep downgrade
- **Sleep modifier:** Poor sleep (<6h or <75% efficiency) downgrades one level; red stays red
- **Reasoning chain:** Human-readable string with specific numbers (e.g., "HRV 62ms is 15% above your 14-day average of 54ms -- push hard today")
- Added comprehensive smoke tests in `__main__` block (6 scenarios + frozen check)

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed build_user_prompt() compatibility with ReadinessResult**
- **Found during:** Task 2
- **Issue:** `build_user_prompt()` used `readiness["status"]` and `readiness["hrv_today"]` dict access, which breaks with the new ReadinessResult dataclass
- **Fix:** Updated to detect ReadinessResult vs dict and use attribute access for dataclass, dict access for legacy. Also removed dead code (`bio.hrv_rmssd` placeholder assignment) and updated "7-day avg" label to "14-day avg" in prompt template
- **Files modified:** engine.py
- **Commit:** b5beb09

## Decisions Made

1. **14-day baseline replaces 7-day** -- The old code used `hrv_history[-7:]` for rolling average despite `HRV_BASELINE_DAYS=14`. Fixed to use the full 14-day window as intended.
2. **Sleep modifier is downgrade-only** -- Poor sleep can worsen your readiness verdict but good sleep cannot upgrade a low HRV score. This prevents masking genuine fatigue.
3. **build_user_prompt backward compatibility** -- Updated to accept both ReadinessResult and legacy dict to avoid breaking any existing callers during the transition.

## Task Commits

| Task | Commit | Description |
|------|--------|-------------|
| 1 | 6cf46d0 | feat(06-01): add ReadinessStatus enum, ReadinessResult dataclass, and SLEEP_THRESHOLDS config |
| 2 | b5beb09 | feat(06-01): upgrade compute_readiness with 14-day baseline, sleep modifier, and reasoning chain |

## Verification Results

1. `from engine import ReadinessStatus, ReadinessResult` -- OK
2. `config.SLEEP_THRESHOLDS` prints `{'min_hours': 6.0, 'min_efficiency_pct': 75}` -- OK
3. `python engine.py` runs 6 smoke tests + frozen check -- all passed
4. Body composition code (TrendDirection, AlertFlag, analyze_body_composition) verified untouched
5. ReadinessResult is frozen (immutable) -- verified via AttributeError on mutation attempt

## Next Phase Readiness

- ReadinessResult dataclass is ready for prompt builder integration (06-02)
- The reasoning field gives Claude AI a complete chain to surface in the morning brief
- No blockers for subsequent plans

## Self-Check: PASSED
