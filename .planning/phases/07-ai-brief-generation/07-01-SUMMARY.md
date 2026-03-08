---
phase: 07-ai-brief-generation
plan: 01
subsystem: api
tags: [claude, anthropic, prompt-engineering, config]

# Dependency graph
requires:
  - phase: 06-readiness-coaching
    provides: "ReadinessResult, SessionPlan, ExerciseTarget, compute_overload_targets"
provides:
  - "Configurable Claude API settings (CLAUDE_MODEL, CLAUDE_TEMPERATURE, CLAUDE_MAX_TOKENS)"
  - "Enhanced call_claude() returning (text, stop_reason) tuple"
  - "System prompt with exact 4-section format constraint"
  - "User prompt with freshness labels, PR filtering, engine target hard constraints"
  - "Public format_session_plan() API"
affects: [07-02, 08-email-delivery]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Config-driven API parameters with sensible defaults"
    - "Freshness labeling for stale data in prompts"
    - "Hard constraint framing for engine-computed targets"

key-files:
  created: []
  modified:
    - config.py
    - config.example.yaml
    - engine.py

key-decisions:
  - "Claude config section is fully optional with defaults -- existing config.yaml files work without modification"
  - "call_claude() returns (text, stop_reason) tuple -- changes return type, callers updated in Plan 02"
  - "Removed ## Daily Targets section entirely from system prompt -- locked to 4 sections only"
  - "Missing data labeled 'unavailable' instead of 'N/A' so Claude can skip gracefully"
  - "PRs filtered to today's session exercises to keep prompt focused and within token budget"

patterns-established:
  - "_freshness_label() pattern for aging data in prompts"
  - "Engine target hard constraints in prompt to prevent Claude from overriding computed values"

# Metrics
duration: 2min
completed: 2026-03-08
---

# Phase 7 Plan 1: AI Brief Generation - Prompt Enhancement Summary

**Config-driven Claude API with 4-section format constraints, freshness labels for stale Withings data, and engine target hard constraints preventing hallucinated exercise prescriptions**

## Performance

- **Duration:** ~2 min
- **Started:** 2026-03-08T22:53:15Z
- **Completed:** 2026-03-08T22:55:41Z
- **Tasks:** 2
- **Files modified:** 3

## Accomplishments
- Claude API settings (model, temperature, max_tokens) configurable via config.yaml with sensible defaults
- System prompt mandates exact 4 section headers: Readiness, Today's Session, Body Recomp Pulse, One Coaching Note
- Stale Withings data labeled with measurement age (e.g., "measured 3 days ago")
- Engine-computed weights/reps framed as hard constraints Claude must follow
- PRs filtered to only exercises in today's planned session

## Task Commits

Each task was committed atomically:

1. **Task 1: Add Claude config section to config.yaml and config.py** - `07f3aa5` (feat)
2. **Task 2: Enhance call_claude, build_system_prompt, build_user_prompt, rename format_session_plan** - `7a52447` (feat)

## Files Created/Modified
- `config.py` - Added CLAUDE_MODEL, CLAUDE_TEMPERATURE, CLAUDE_MAX_TOKENS constants with defaults
- `config.example.yaml` - Added claude: section template with model, temperature, max_tokens
- `engine.py` - Enhanced call_claude (tuple return), build_system_prompt (4-section format, no daily targets), build_user_prompt (freshness labels, PR filtering, body comp trends, engine constraints), renamed format_session_plan (public)

## Decisions Made
- Claude config section is optional with defaults -- no breaking change for existing users
- Removed daily_targets variable entirely from build_system_prompt() -- locked to exactly 4 sections
- call_claude() return type changed from str to tuple[str, str] -- Plan 02 will update main.py caller

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered
None

## User Setup Required
None - no external service configuration required. Existing config.yaml files continue to work without modification.

## Next Phase Readiness
- Plan 02 can now build on the enhanced call_claude() return type and format_session_plan() public API
- main.py needs updating to handle (text, stop_reason) tuple from call_claude() -- that is Plan 02's scope
- All 4 section headers are mandated in the system prompt, ready for Plan 02's validation layer

---
*Phase: 07-ai-brief-generation*
*Completed: 2026-03-08*

## Self-Check: PASSED
