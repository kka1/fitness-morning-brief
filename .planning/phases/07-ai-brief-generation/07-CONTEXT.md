# Phase 7: AI Brief Generation - Context

**Gathered:** 2026-03-07
**Status:** Ready for planning

<domain>
## Phase Boundary

Build the structured Claude prompt from all pipeline data sources (biometrics, body comp, workouts, readiness, coaching engine) and call the Claude API to produce a 4-section morning brief. Validate the response is grounded in the user's actual data. Email delivery and scheduling are Phase 8.

</domain>

<decisions>
## Implementation Decisions

### Prompt assembly
- Include last 3 sessions (as specified in CLAUDE.md) — not more
- PRs scoped to exercises in today's session only — keeps prompt relevant and focused
- Engine-computed overload targets included as hard constraints — tell Claude "use these exact numbers", Claude explains/contextualizes but doesn't override
- Body composition: summary only — 7-day averages, trend direction, and alert flags; let Claude interpret

### Response validation
- Strict 4-section check — parse response for exactly: Readiness, Today's Session, Body Recomp Pulse, One Coaching Note; reject and retry if missing
- Hallucinated exercises: retry with stronger instruction — detect exercises not in user's program, retry API call with extra constraint
- Weight/rep target discrepancy: trust the engine, override Claude — replace Claude's numbers with engine-computed targets in the final output
- 1 retry then fallback — try once more with stricter prompt; if still bad, send a template-based brief using engine data only (no AI commentary)

### Claude API configuration
- Model: configurable in config.yaml — default to claude-sonnet-4-20250514 but let user switch without code changes
- Temperature: 0.3 (low) — deterministic, consistent briefs day to day
- Max tokens: 1000 (as specified in CLAUDE.md) — forces concise, direct briefs
- System prompt: built dynamically from config.yaml — fills in age, gender, height, experience, goal; shareable across users

### Data freshness handling
- Missing biometric data: explicit "unavailable" label in prompt — Claude knows to skip it and adjust advice
- Stale Withings data: include age of data — "Weight: 82.1kg (measured 3 days ago)" so Claude can caveat body comp advice
- Cold start (first 14 days): include raw numbers + "building baseline" — Claude can still give general advice with the caveat
- No workout history (new user): include empty sections with "no history" — maintain full prompt structure, Claude gives beginner-appropriate advice

### Claude's Discretion
- Exact prompt formatting and section ordering within the template
- How to phrase the system prompt instructions beyond the core fields
- Fallback template design when AI response fails validation

</decisions>

<specifics>
## Specific Ideas

- Engine targets are the source of truth for weight/rep recommendations — Claude adds coaching voice but can't change the numbers
- Fallback brief (when Claude fails) should still be useful: engine data formatted as a simple template without AI commentary
- CLAUDE.md has the prompt structure already defined — implementation should follow that template closely

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 07-ai-brief-generation*
*Context gathered: 2026-03-07*
