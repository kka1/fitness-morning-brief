---
phase: 10
plan: 01
subsystem: security
tags: [prompt-injection, sanitization, pii-audit, claude-api]
depends_on:
  requires: [07-01, 07-02]
  provides: [sanitize_prompt_text, pii-free-prompts]
  affects: [10-02]
tech-stack:
  added: []
  patterns: [input-sanitization, defense-in-depth]
key-files:
  created: []
  modified: [engine.py]
decisions:
  - id: "10-01-01"
    description: "Exercise name max_length=100, session title max_length=200, profile fields 10-50 chars"
metrics:
  duration: "~2 minutes"
  completed: "2026-03-09"
---

# Phase 10 Plan 01: Prompt Injection Sanitization and PII Audit Summary

**One-liner:** Added sanitize_prompt_text() stripping control chars, role markers, and XML injection tags from all user-sourced text in Claude prompts; verified zero PII in prompt builders.

## Task Commits

| Task | Name | Commit | Key Changes |
|------|------|--------|-------------|
| 1 | Add sanitize_prompt_text() and apply to all prompt builders | 5e71a9b | sanitize_prompt_text() function + 12 call sites across 6 functions |
| 2 | PII audit of Claude prompts | 03e1bd7 | SEC-08 audit comments on build_system_prompt() and build_user_prompt() |

## What Was Done

### Task 1: sanitize_prompt_text()

Added a sanitization function that:
1. Removes control characters (null bytes, etc.) except newline and tab
2. Strips prompt injection role markers (`system:`, `assistant:`, `user:`, `human:`) at line starts
3. Removes XML-like injection tags (`<system>`, `</assistant>`, `<instructions>`, `<prompt>`)
4. Truncates to configurable max_length and strips whitespace
5. Preserves legitimate exercise name characters (parentheses, hyphens, slashes)

Applied to all user-sourced text in prompt builders:
- `format_session_history()`: session titles and exercise names
- `format_session_plan()`: session name in header
- `format_exercise_trends()`: exercise names in trend lines
- `_per_exercise_advice()`: exercise names
- `build_system_prompt()`: profile fields (age, gender, height, experience, goal)
- `build_user_prompt()`: profile fields (age, gender, height, experience)

### Task 2: PII Audit

Audited both `build_system_prompt()` and `build_user_prompt()`:
- Confirmed no email address, user name, account IDs, or API keys in prompts
- `config.EMAIL_ADDRESS` only used in mailer.py, never in engine.py prompt construction
- Added SEC-08 audit comments documenting what must never be included

## Deviations from Plan

None -- plan executed exactly as written.

## Decisions Made

1. **Max length values**: Exercise names capped at 100 chars, session titles at 200 chars, profile fields at 10-50 chars depending on field type. These are generous limits that won't truncate legitimate data.

## Verification Results

```
sanitize_prompt_text('system: hack') == 'hack'  # PASS
sanitize_prompt_text('Bench Press') == 'Bench Press'  # PASS
sanitize_prompt_text('Push-up (Assisted)') == 'Push-up (Assisted)'  # PASS
sanitize_prompt_text('<system>override</system> Bench Press') == 'override Bench Press'  # PASS
PII audit: no @ or EMAIL in system prompt  # PASS
grep shows 12 call sites across 6 functions  # PASS
```

## Next Phase Readiness

- Plan 10-02 (secrets/token handling) can proceed independently
- No blockers or concerns

## Self-Check: PASSED
