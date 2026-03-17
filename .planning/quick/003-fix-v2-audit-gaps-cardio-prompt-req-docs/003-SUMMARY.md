---
phase: quick-003
plan: 01
subsystem: coaching-pipeline, documentation
tags: [adjustment-prompt, cardio, requirements, audit-gaps]
dependency-graph:
  requires: [quick-001, phase-15, phase-16]
  provides: [clean-v2-audit, accurate-requirements]
  affects: []
tech-stack:
  added: []
  patterns: []
key-files:
  created: []
  modified:
    - reply_watcher.py
    - .planning/REQUIREMENTS.md
decisions:
  - id: quick-003-cardio-preserve
    decision: "Cardio preservation is item 10 in ADJUSTMENT_SYSTEM_PROMPT (appended, not renumbered)"
    rationale: "Keeps existing instruction numbering stable"
metrics:
  duration: "~2 minutes"
  completed: "2026-03-17"
---

# Quick Task 003: Fix v2 Audit Gaps -- Cardio Prompt + Requirement Docs

Cardio preservation instruction added to adjustment prompt; REQUIREMENTS.md updated with accurate REPLY completion status, REPLY-02 polling spec, and NUTR disabled annotations.

## Task Commits

| # | Task | Commit | Key Changes |
|---|------|--------|-------------|
| 1 | Add cardio preservation instruction to ADJUSTMENT_SYSTEM_PROMPT | d3de0c1 | reply_watcher.py -- item 10 preserves cardio section in adjusted briefs |
| 2 | Update REQUIREMENTS.md -- REPLY/NUTR status + REPLY-02 spec | ef0eeae | REPLY-01-08 marked complete, NUTR-01-07 annotated disabled, REPLY-02 spec corrected |

## What Changed

### reply_watcher.py
- Added instruction 10 to `ADJUSTMENT_SYSTEM_PROMPT`: when original brief includes a cardio recommendation (zone 2 session), Claude must preserve it in adjusted output unless the user explicitly changes or removes it

### REQUIREMENTS.md
- REPLY-01 through REPLY-08: changed from `[ ]` to `[x]` (all implemented in Phase 16)
- REPLY-02 spec: updated from "every 5 minutes, 8 AM - 12 PM" to "every 10 minutes, 10 AM - 1 PM" (reflects quick-001 changes)
- NUTR-01 through NUTR-07: appended "(disabled by user choice -- quick-001)" to each requirement
- Traceability table: NUTR rows updated to "Complete (disabled)", REPLY rows updated from "Pending" to "Complete"
- Last updated timestamp set to 2026-03-17

## Deviations from Plan

None -- plan executed exactly as written.

## Decisions Made

1. **Cardio preservation as item 10**: Appended new instruction at end of numbered list without renumbering existing items, keeping prompt structure stable.

## Verification Results

- `python -c "import reply_watcher"` -- no syntax errors
- grep confirms "cardio" + "preserve" in ADJUSTMENT_SYSTEM_PROMPT
- No unchecked `[ ]` lines for REPLY or NUTR sections
- No "Pending" entries in traceability table for v2 requirements

## Self-Check: PASSED
