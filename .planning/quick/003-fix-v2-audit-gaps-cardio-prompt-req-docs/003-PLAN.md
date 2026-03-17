---
phase: quick-003
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - reply_watcher.py
  - .planning/REQUIREMENTS.md
autonomous: true

must_haves:
  truths:
    - "ADJUSTMENT_SYSTEM_PROMPT instructs Claude to preserve cardio section on rest-day adjusted briefs"
    - "REQUIREMENTS.md REPLY-02 reflects actual polling window (10 min / 10 AM - 1 PM)"
    - "REQUIREMENTS.md NUTR-01 through NUTR-07 marked as disabled by user choice"
    - "REQUIREMENTS.md REPLY-01 through REPLY-08 marked Complete in both spec and traceability"
  artifacts:
    - path: "reply_watcher.py"
      provides: "Cardio preservation instruction in ADJUSTMENT_SYSTEM_PROMPT"
      contains: "cardio"
    - path: ".planning/REQUIREMENTS.md"
      provides: "Accurate requirement statuses"
      contains: "disabled by user choice"
  key_links: []
---

<objective>
Fix three v2 audit gaps identified in v2-MILESTONE-AUDIT.md: one integration gap (cardio preservation in adjustment prompt) and two housekeeping updates (REPLY-02 spec drift, NUTR-01-07 status annotation).

Purpose: Close all actionable items from the v2 milestone audit so the audit status can move from tech_debt to clean.
Output: Updated reply_watcher.py and REQUIREMENTS.md
</objective>

<execution_context>
@/Users/komalagarwal/.claude/get-shit-done/workflows/execute-plan.md
@/Users/komalagarwal/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/v2-MILESTONE-AUDIT.md
@reply_watcher.py (lines 397-431 — ADJUSTMENT_SYSTEM_PROMPT and ADJUSTMENT_USER_TEMPLATE)
@.planning/REQUIREMENTS.md
</context>

<tasks>

<task type="auto">
  <name>Task 1: Add cardio preservation instruction to ADJUSTMENT_SYSTEM_PROMPT</name>
  <files>reply_watcher.py</files>
  <action>
In reply_watcher.py, add a new instruction line (item 10) to ADJUSTMENT_SYSTEM_PROMPT after the current line 9 (general coaching questions). The new line should read:

10. If the original brief includes a cardio recommendation (zone 2 session), preserve the cardio section in your response unless the user's request specifically changes or removes it

Do NOT renumber existing items. Just add item 10 at the end of the numbered list, before the closing "If you cannot understand" line.
  </action>
  <verify>grep -n "cardio" reply_watcher.py | grep -i "ADJUSTMENT\|preserve" confirms the new instruction exists in the prompt string</verify>
  <done>ADJUSTMENT_SYSTEM_PROMPT contains explicit instruction to preserve cardio recommendations in adjusted briefs</done>
</task>

<task type="auto">
  <name>Task 2: Update REQUIREMENTS.md — REPLY-02 spec + NUTR status + REPLY completion</name>
  <files>.planning/REQUIREMENTS.md</files>
  <action>
Three changes to REQUIREMENTS.md:

1. REPLY-02 spec (line 90): Change from:
   `- [ ] **REPLY-02**: Poller runs via launchd every 5 minutes, 8 AM - 12 PM daily — Phase 16`
   To:
   `- [x] **REPLY-02**: Poller runs via launchd every 10 minutes, 10 AM - 1 PM daily — Phase 16`

2. REPLY-01, REPLY-03 through REPLY-08 (lines 89, 91-97): Change all `- [ ]` to `- [x]` — these are all complete per the v2 audit.

3. NUTR-01 through NUTR-07 (lines 68-74): Append " (disabled by user choice — quick-001)" to each line. For example:
   `- [x] **NUTR-01**: Pipeline pulls yesterday's macros (carbs, fat, protein) from Fitbit food API — Phase 14 (disabled by user choice — quick-001)`

4. Traceability table (lines 140-162): Update NUTR-01 through NUTR-07 status from "Complete" to "Complete (disabled)". Update REPLY-01 through REPLY-08 status from "Pending" to "Complete".

5. Update the "Last updated" line at the bottom to: `*Last updated: 2026-03-17 -- v2 audit gap fixes (REPLY marked complete, NUTR marked disabled, REPLY-02 spec updated)*`
  </action>
  <verify>grep "REPLY-02" .planning/REQUIREMENTS.md shows "10 minutes, 10 AM - 1 PM" and "[x]". grep "NUTR-01" .planning/REQUIREMENTS.md shows "disabled by user choice". grep "REPLY-01.*Pending" .planning/REQUIREMENTS.md returns no matches (all should be Complete).</verify>
  <done>REQUIREMENTS.md accurately reflects: REPLY-02 actual polling window, all REPLY requirements marked complete, all NUTR requirements annotated as disabled by user choice</done>
</task>

</tasks>

<verification>
1. `python -c "import reply_watcher"` — no syntax errors
2. grep confirms "cardio" appears in ADJUSTMENT_SYSTEM_PROMPT
3. REQUIREMENTS.md has no `- [ ]` lines for REPLY or NUTR sections (all checked)
4. REQUIREMENTS.md traceability table shows no "Pending" entries for v2
</verification>

<success_criteria>
- ADJUSTMENT_SYSTEM_PROMPT in reply_watcher.py contains cardio preservation instruction
- REQUIREMENTS.md REPLY-02 says "every 10 minutes, 10 AM - 1 PM"
- REQUIREMENTS.md NUTR-01-07 each annotated "disabled by user choice"
- REQUIREMENTS.md REPLY-01-08 all marked [x] Complete
- No import/syntax errors in reply_watcher.py
</success_criteria>

<output>
After completion, create `.planning/quick/003-fix-v2-audit-gaps-cardio-prompt-req-docs/003-SUMMARY.md`
</output>
