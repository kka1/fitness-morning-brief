# Phase 13: Tech Debt Cleanup - Context

**Gathered:** 2026-03-09
**Status:** Ready for planning

<domain>
## Phase Boundary

Wire orphaned coaching functions into the live pipeline, fix E2E test architecture, and standardize logging. No new features — this cleans up existing code that was built but never connected.

</domain>

<decisions>
## Implementation Decisions

### Coaching function wiring
- Full replacement: `compute_overload_targets()` replaces `_per_exercise_advice()` entirely — remove the old function
- Full replacement: `determine_today_plan()` replaces `determine_next_session()` entirely — remove the old function
- Stall/deload info embedded in the Claude prompt data (not post-processing) so Claude naturally incorporates deload reasoning into coaching notes
- When auto-deload triggers, the morning brief should explain why (e.g., "auto-deload after 3 sessions at same weight")

### Rest day behavior
- Skip workout fetch (Hevy/Strong sync) on rest days — still fetch biometrics and Withings
- Different email subject line for rest days (e.g., rest/recovery themed instead of standard training brief)
- Recovery-focused tone: emphasize sleep quality, HRV trend, active recovery suggestions
- Specific recovery suggestions: Claude suggests 1-2 concrete recovery activities based on yesterday's training and current readiness
- Body Recomp Pulse section always shown, including rest days
- Red HRV on training day: flag only — pass to Claude for decision (may recommend rest or deload session), don't auto-override
- Rest-day macro adjustments: Claude decides based on rest day context in prompt (no hardcoded rules)

### Logging standardization
- WARNING for recoverable Withings errors (stale data fallback), ERROR for fatal failures
- Claude's discretion: whether to audit beyond Withings for stray print() statements
- Claude's discretion: logger namespace convention (single vs per-module)
- Claude's discretion: user-facing CLI print() vs internal logging distinction

### Claude's Discretion
- Logger namespace pattern (shared 'fitness_brief' vs per-module like 'fitness_brief.withings')
- Whether to audit all files for print() or scope to Withings only
- Whether user-facing CLI output (--fetch, --dry-run) stays as print() or moves to logging
- E2E test rewrite approach (not discussed — Claude has full flexibility on test architecture)

</decisions>

<specifics>
## Specific Ideas

- Rest day email subject should feel different from training day — recovery/rest themed
- Deload explanation should be data-driven: mention the specific exercise and how many sessions it stalled
- Recovery suggestions should reference what was trained yesterday (e.g., "upper body mobility" after push day)

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 13-tech-debt-cleanup*
*Context gathered: 2026-03-09*
