---
phase: 07-ai-brief-generation
verified: 2026-03-08T23:07:14Z
status: passed
score: 4/4 must-haves verified
---

# Phase 7: AI Brief Generation Verification Report

**Phase Goal:** All data flows into a structured Claude prompt that produces a 4-section morning brief grounded in the user's actual numbers
**Verified:** 2026-03-08T23:07:14Z
**Status:** PASSED
**Re-verification:** No — initial verification

## Goal Achievement

### Observable Truths

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | Prompt includes all biometric data, last 3 sessions, PRs, body comp trends, readiness verdict, and today's plan | VERIFIED | `build_user_prompt()` confirmed to include HRV, sleep, weight with freshness, LAST 3 SESSIONS, EXERCISE TRENDS, BODY COMPOSITION TRENDS, TODAY'S PLAN; 15 `unavailable` labels for missing fields (no N/A) |
| 2 | Claude response contains exactly 4 sections: Readiness, Today's Session, Body Recomp Pulse, One Coaching Note | VERIFIED | `build_system_prompt()` contains explicit `RESPONSE FORMAT` block with all 4 exact headers + "Do NOT rename, reorder, or omit"; `validate_brief()` enforces all 4 sections and triggers retry/fallback if missing |
| 3 | Claude's exercise recommendations reference only exercises in the user's program (no invented exercises) | VERIFIED | System prompt contains "ONLY reference exercises listed in TODAY'S PLAN. Do NOT suggest substitutions or additional exercises."; `detect_hallucinated_exercises()` uses substring matching against `valid_exercises` list; hallucinations trigger retry with corrected prompt |
| 4 | Claude's weight/rep targets match the progressive overload numbers computed by the engine (not hallucinated) | VERIFIED | User prompt appends hard constraint: "IMPORTANT: The weights and reps above are computed by the progression engine. Use these EXACT numbers in your recommendations."; `apply_weight_overrides()` corrects any deviation >5lb after Claude responds; overrides always applied even on valid briefs |

**Score:** 4/4 truths verified

---

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `config.py` | CLAUDE_MODEL, CLAUDE_TEMPERATURE, CLAUDE_MAX_TOKENS constants | VERIFIED | All 3 constants present (lines 120-122), defaults to `claude-sonnet-4-20250514`, 0.3, 1000; importable |
| `config.example.yaml` | `claude:` section template | VERIFIED | `claude:` section exists at line 16 |
| `engine.py` | `build_system_prompt()` with 4-section format | VERIFIED | Lines 785-860; RESPONSE FORMAT block with exact 4 headers, no `daily_targets`, exercise-only constraint |
| `engine.py` | `build_user_prompt()` with freshness labels, PR filter, engine constraints | VERIFIED | Lines 1104-1220; `_freshness_label()` (line 1092) and `_val(missing='unavailable')` (line 1085) wired; PR filter (lines 1153-1164); IMPORTANT constraint (lines 1144-1149) |
| `engine.py` | `call_claude()` returning `(text, stop_reason)` tuple using config values | VERIFIED | Lines 1227-1243; uses `config.CLAUDE_MODEL`, `config.CLAUDE_TEMPERATURE`, `config.CLAUDE_MAX_TOKENS` |
| `engine.py` | `BriefValidation`, `BriefResult` dataclasses | VERIFIED | Lines 1252-1270; frozen dataclasses with all required fields |
| `engine.py` | `_parse_sections()`, `_REQUIRED_SECTIONS`, `_SECTION_PATTERNS` | VERIFIED | Lines 1274-1317; regex patterns for all 4 sections |
| `engine.py` | `detect_hallucinated_exercises()` | VERIFIED | Lines 1320-1358; bold/list-item extraction + substring matching + header word filtering |
| `engine.py` | `apply_weight_overrides()` | VERIFIED | Lines 1361-1404; 5lb tolerance, bodyweight exercise skip, returns corrected text + overrides dict |
| `engine.py` | `validate_brief()` | VERIFIED | Lines 1407-1447; section check + truncation check + hallucination check + weight override check; `is_valid = not missing and not truncated and not hallucinated` |
| `engine.py` | `build_fallback_brief()` | VERIFIED | Lines 1450-1472; produces all 4 sections from engine data, no stall detection logic |
| `engine.py` | `generate_brief()` | VERIFIED | Lines 1475-1542; attempt 1 → validate → retry with stricter prompt → fallback; source tracking `claude`/`claude_retry`/`fallback` |
| `engine.py` | `format_session_plan()` (public, no underscore) | VERIFIED | Line 934; public API, importable from engine |
| `main.py` | `--brief` pipeline using `generate_brief()` | VERIFIED | Lines 63-287; imports `generate_brief` and `format_session_plan`; no `call_claude` usage; `valid_exercises`, `session_plan_text`, `body_comp_summary` all built correctly; `body_comp_measured_date=yesterday` unconditionally |

### Key Link Verification

| From | To | Via | Status | Details |
|------|-----|-----|--------|---------|
| `config.py` | `engine.py call_claude()` | `config.CLAUDE_MODEL`, `config.CLAUDE_TEMPERATURE`, `config.CLAUDE_MAX_TOKENS` | WIRED | All 3 config constants used in `client.messages.create()` call |
| `engine.py build_user_prompt()` | `_freshness_label()` | body comp fields weight/fat/muscle | WIRED | Lines 1168-1171; all 3 body comp fields use freshness labeling |
| `engine.py build_user_prompt()` | PR filter | `session_exercises` param, lines 1153-1164 | WIRED | PRs filtered to today's exercises on green days; Deadlift excluded when not in session |
| `engine.py generate_brief()` | `call_claude()` → `validate_brief()` → retry → `build_fallback_brief()` | Full attempt-validate-retry-fallback flow | WIRED | Lines 1491-1542; all 4 stages connected; stricter prompt built from validation errors |
| `engine.py validate_brief()` | `apply_weight_overrides()` | Called on every validation pass | WIRED | Overrides noted in `weight_overrides` field, applied to text in `generate_brief()` |
| `main.py` | `engine.generate_brief()` | Line 249; replaces direct `call_claude()` | WIRED | `generate_brief` imported (line 80); called with all 7 required args; no `call_claude` in main.py |
| `main.py` | `build_user_prompt()` | `session_exercises=valid_exercises`, `body_comp_measured_date=yesterday` | WIRED | Lines 243-245; both new params passed |
| `main.py` | `format_session_plan()` | Line 228; builds `session_plan_text` for fallback | WIRED | Public function (no underscore) imported and called |

### Requirements Coverage

All phase 7 success criteria from plan frontmatter satisfied:

| Criterion | Status |
|-----------|--------|
| Claude API settings configurable via config.yaml with sensible defaults | SATISFIED |
| `call_claude()` returns `(text, stop_reason)` tuple using config values | SATISFIED |
| System prompt mandates exact 4-section format | SATISFIED |
| `daily_targets` variable deleted — no `## Daily Targets` instruction anywhere | SATISFIED |
| Stale/missing data explicitly labeled in user prompt | SATISFIED |
| Engine targets framed as hard constraints in prompt | SATISFIED |
| PRs filtered to today's session exercises only | SATISFIED |
| `_format_session_plan` renamed to `format_session_plan` (public API) | SATISFIED |
| `validate_brief()` detects missing sections, hallucinations, truncation | SATISFIED |
| `apply_weight_overrides()` corrects weights with fixed 5lb tolerance | SATISFIED |
| `generate_brief()` implements attempt→validate→retry→fallback flow | SATISFIED |
| Fallback brief has 4 sections, no stall detection logic | SATISFIED |
| `main.py --brief` uses `generate_brief()`, prints brief source | SATISFIED |
| No direct `call_claude()` usage remains in `main.py` | SATISFIED |
| `main.py` passes `session_exercises` for PR filtering | SATISFIED |
| `main.py` uses `yesterday` unconditionally for `body_comp_measured_date` | SATISFIED |

### Anti-Patterns Found

None. No TODO, FIXME, placeholder, or stub patterns found in `engine.py` or `main.py`. No empty handlers or return-null implementations in the new code.

### Human Verification Required

#### 1. End-to-End Brief Quality

**Test:** Run `python main.py --brief` with live API credentials
**Expected:** Brief contains exactly the 4 section headers `## Readiness`, `## Today's Session`, `## Body Recomp Pulse`, `## One Coaching Note`; exercise names match those in config.yaml; weight targets match progressive overload logic
**Why human:** Requires live API keys; output quality and whether Claude actually respects the constraints cannot be fully assessed statically

#### 2. Weight Override Accuracy on Real Brief

**Test:** Run `python main.py --brief` and observe the "Weight overrides applied: N" line
**Expected:** If overrides are applied, the corrected values should be the engine-computed targets from `last_weights`, not random numbers
**Why human:** Actual Claude response text varies; override accuracy depends on whether Claude's line for an exercise is correctly matched by substring logic

#### 3. Fallback Brief Trigger (Degraded Path)

**Test:** Temporarily break the API key to force fallback, then run `--brief`
**Expected:** Pipeline produces a fallback brief with all 4 sections, "Brief source: fallback" printed, no crash
**Why human:** Cannot test fallback path without intentionally breaking the API

---

## Gaps Summary

No gaps. All 4 must-have truths are verified:

1. **Prompt completeness** — `build_user_prompt()` includes HRV, RHR, sleep (all fields), weight with freshness labels, body fat, muscle mass, body comp trends, last 3 sessions, exercise trends, PRs (filtered to today's session), today's plan with progressive overload targets, and engine constraint text.

2. **4-section enforcement** — The system prompt mandates the exact 4 headers with "Do NOT rename, reorder, or omit any section." The `validate_brief()` layer enforces this programmatically and triggers retry/fallback if Claude deviates.

3. **Exercise hallucination prevention** — The system prompt explicitly restricts Claude to today's plan exercises. `detect_hallucinated_exercises()` detects any deviation and triggers a corrective retry with the valid exercise list.

4. **Engine target grounding** — User prompt frames engine-computed weights/reps as hard constraints with "Use these EXACT numbers." `apply_weight_overrides()` post-processes the brief to correct any weight that deviates by more than 5lb from the engine's targets.

---

_Verified: 2026-03-08T23:07:14Z_
_Verifier: Claude (gsd-verifier)_
