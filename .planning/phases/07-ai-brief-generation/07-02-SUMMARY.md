---
phase: 07-ai-brief-generation
plan: 02
subsystem: api
tags: [claude, validation, fallback, hallucination-detection, weight-override]

requires:
  - phase: 07-ai-brief-generation
    provides: "call_claude() returning (text, stop_reason), format_session_plan(), build_user_prompt with session_exercises param"
  - phase: 06-readiness-coaching
    provides: "ReadinessResult, compute_overload_targets, determine_today_plan"
provides:
  - "BriefValidation and BriefResult dataclasses for structured validation"
  - "validate_brief() with 4-section check, truncation detection, hallucination detection"
  - "apply_weight_overrides() replacing Claude's weights with engine targets (5lb tolerance)"
  - "detect_hallucinated_exercises() finding exercises not in user's program"
  - "build_fallback_brief() template from engine data when Claude fails"
  - "generate_brief() wrapper with attempt-validate-retry-fallback flow"
  - "main.py --brief pipeline using generate_brief() with full validation"
affects: [08-email-delivery]

tech-stack:
  added: []
  patterns:
    - "Validate-retry-fallback pattern for LLM responses"
    - "Engine target override pattern (trust computed data over LLM output)"
    - "Hallucination detection via substring matching against valid exercise list"

key-files:
  created: []
  modified:
    - engine.py
    - main.py

key-decisions:
  - "Fixed 5lb tolerance for weight override (covers standard 2.5-5lb progression increments)"
  - "Hallucination detection uses substring matching consistent with existing _match_session_key() pattern"
  - "Fallback coaching note is simple 'follow prescribed targets' -- no stall detection (already in session_plan_text)"
  - "body_comp_measured_date uses yesterday unconditionally (pipeline always fetches Withings for previous day)"
  - "Weight overrides are always applied even on valid briefs (overrides noted but don't block validation)"

patterns-established:
  - "generate_brief() as the single entry point for Claude brief generation (replaces raw call_claude in callers)"
  - "BriefResult.source tracking ('claude', 'claude_retry', 'fallback') for observability"

duration: 3min
completed: 2026-03-08
---

# Phase 7 Plan 2: AI Brief Generation - Response Validation Summary

**4-section validation with hallucination detection, engine weight overrides (5lb tolerance), and template fallback when Claude fails twice**

## Performance

- **Duration:** ~3 min
- **Started:** 2026-03-08T23:00:42Z
- **Completed:** 2026-03-08T23:04:00Z
- **Tasks:** 2
- **Files modified:** 2

## Accomplishments
- Built complete response validation layer: section check, truncation detection, hallucinated exercise detection, weight override
- Implemented validate-retry-fallback flow: attempt Claude, validate, retry with stricter prompt, fall back to template
- Wired generate_brief() into main.py replacing direct call_claude(), with full observability (source, override count)
- Passed session_exercises to build_user_prompt for PR filtering and body_comp_measured_date=yesterday unconditionally

## Task Commits

Each task was committed atomically:

1. **Task 1: Build validation, override, and fallback functions in engine.py** - `a7c0211` (feat)
2. **Task 2: Wire generate_brief() into main.py --brief pipeline** - `f015124` (feat)

## Files Created/Modified
- `engine.py` - Added BriefValidation/BriefResult dataclasses, _parse_sections(), detect_hallucinated_exercises(), apply_weight_overrides(), validate_brief(), build_fallback_brief(), generate_brief()
- `main.py` - Replaced call_claude with generate_brief, added valid_exercises/body_comp_summary/session_plan_text, updated build_user_prompt params

## Decisions Made
- Fixed 5lb tolerance for weight overrides -- simple, covers standard progression increments without needing progression_lbs key
- Fallback brief uses a simple coaching note rather than attempting stall detection -- stall info is already embedded in session_plan_text from format_session_plan()
- Weight overrides always applied (even on valid briefs) because engine-computed targets are more reliable than Claude's numbers
- Uses yesterday unconditionally for body_comp_measured_date since the pipeline always fetches Withings data for the previous day

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered
None

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- Phase 7 (AI Brief Generation) is now complete
- generate_brief() provides validated, grounded briefs ready for email formatting in Phase 8
- BriefResult.source enables monitoring of Claude reliability over time
- Fallback ensures users always get a useful brief even when Claude misbehaves

## Self-Check: PASSED

---
*Phase: 07-ai-brief-generation*
*Completed: 2026-03-08*
