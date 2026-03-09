# Phase 9: Graceful Degradation & End-to-End - Context

**Gathered:** 2026-03-09
**Status:** Ready for planning

<domain>
## Phase Boundary

Pipeline sends a useful brief even when one or more data sources (Fitbit, Withings, workout) are partially or fully unavailable. Full pipeline works end-to-end from data fetch to email delivery. No new data sources or features — this is hardening what exists.

</domain>

<decisions>
## Implementation Decisions

### Degraded brief content
- Show last-known values with stale-data label and timestamp when a source is down (e.g., "HRV: 58ms — last available 2 days ago")
- When biometrics unavailable, readiness defaults to yellow ("train as planned") with note explaining HRV data is missing
- When workout data unavailable, recommend rest day — can't calculate progressive overload without history
- Always send partial data to Claude for AI brief generation — Claude can acknowledge gaps and still give useful coaching

### Failure notification style
- Inline notes per affected section (e.g., under Readiness: "Note: HRV data unavailable, defaulting to yellow")
- Include brief technical hint when relevant (e.g., "Fitbit data unavailable (auth token expired)") so user knows if re-authorization is needed
- Subject line stays the same regardless — content inside handles degradation messaging
- If ALL three data sources fail, send error-only email ("All data sources failed today, check logs") — at least user knows the pipeline ran

### Retry & fallback behavior
- 3 retries with exponential backoff (2s, 5s, 10s) per source, then move on with available data
- Data sources fetched sequentially (simpler debugging, clearer logs)
- No overall pipeline timeout needed — individual retries bound the total time
- Auth token refresh failure: log it, skip that source, note in email that re-authorization may be needed

### Claude's Discretion
- Exact retry delay values and backoff curve
- How to phrase stale-data labels and degradation notices
- Whether to add any visual styling to degradation notices in HTML email
- Template for the all-sources-failed error email

</decisions>

<specifics>
## Specific Ideas

- Degradation should feel informative, not alarming — the brief is still useful even without all data
- The pipeline should never crash and fail to send; worst case is an error notification email
- Existing Phase 8 error alert mechanism (send_brief_fallback) should be leveraged for total failure scenarios

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

## E2E Test Approach

### Test strategy
- Real API calls for the happy-path E2E test — actually hit Fitbit, Withings, workout sources, Claude, and send a real email
- E2E test supports both modes: --live sends real email, default is dry-run to file for inspection

### Validation checks
- All 4 sections present (Readiness, Today's Session, Body Recomp Pulse, One Coaching Note)
- No hallucinated exercises (exercises match config.yaml program)
- Weight targets match progressive overload engine output
- Degradation labels correct when a source is unavailable

### Degradation testing
- Test each degradation scenario (Fitbit down, Withings down, workout down) individually using simulated failures
- Verify each produces a correct degraded brief with appropriate notices

---

*Phase: 09-graceful-degradation-end-to-end*
*Context gathered: 2026-03-09*
