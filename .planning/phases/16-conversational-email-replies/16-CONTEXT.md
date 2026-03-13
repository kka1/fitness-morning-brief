# Phase 16: Conversational Email Replies - Context

**Gathered:** 2026-03-13
**Status:** Ready for planning

<domain>
## Phase Boundary

User can reply to their morning brief email to get an adjusted brief. "Resend" triggers a fresh data pull, free-text replies are interpreted by Claude, and the system never enters an infinite email loop. Multi-day modes (vacation, sick) persist across briefs until explicitly ended or auto-expired. Reply detection runs via IMAP polling with existing Gmail App Password.

</domain>

<decisions>
## Implementation Decisions

### Reply Interpretation
- All four adjustment types supported: time constraints, exercise swaps, intensity changes, and general coaching questions
- Quick keyword commands beyond "resend": add shortcuts like "rest day", "deload", "skip" for common overrides — everything else goes through Claude interpretation
- Claude receives the original brief text as context when interpreting replies, so it understands references like "swap the first exercise" or "why that weight?"
- Sick/vacation modes supported: replies like "I'm sick" or "on vacation until Friday" trigger multi-day adjusted briefs
- Vacation mode: briefs still sent daily with bodyweight-only, sub-30-min workouts suitable for hotel rooms (no equipment needed)
- Sick mode: rest/recovery-focused briefs
- Multi-day modes persist until user replies "back" (early exit) or auto-expire after the stated end date
- If no end date given, Claude should ask when they'll be back (or default to a reasonable max)

### Adjusted Brief Delivery
- Adjusted briefs contain only the changed sections, not a full regenerated brief
- Distinct subject line with prefix (e.g., "🔄 Adjusted: Your Morning Training Brief")
- Include a brief note explaining what was changed and why (e.g., "Adjusted per your request: session shortened to 30 min, volume reduced accordingly")
- "Resend" triggers a full fresh data pull (new API calls for biometrics, nutrition, etc.) — useful when user logs food after original brief
- Adjusted briefs sent as new standalone emails, not threaded replies

### Error & Edge Cases
- Nonsensical/ambiguous replies: send a short clarification email ("I didn't understand that. Could you rephrase?") — one attempt, then give up
- Multiple replies before processing: process all sequentially, each producing its own adjusted brief
- Daily cap: 1-2 adjusted briefs per day to control API costs
- Late replies (outside polling window): ignored — next morning's regular brief handles everything fresh

### Polling & Timing
- 10-minute polling intervals (not 5 as originally spec'd)
- Polling window: 8 AM - 12 PM, configurable via config.yaml (reply_window_start, reply_window_end)
- No acknowledgment email — user waits for the adjusted brief directly
- Minimal logging: only log errors and processed replies, not every poll check
- Reply watcher runs as separate launchd job

### Claude's Discretion
- For general coaching questions: Claude decides whether to send a conversational answer, an answer + full brief, or just the relevant sections
- Reasonable default max duration for multi-day modes when no end date is given

</decisions>

<specifics>
## Specific Ideas

- Vacation briefs should feel like a "travel workout" — bodyweight exercises, no equipment, under 30 minutes, doable in a hotel room
- Sick briefs should lean toward pure rest/recovery, not just lighter training
- The "back" command should feel natural — "I'm back", "back", "back to normal" should all work

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 16-conversational-email-replies*
*Context gathered: 2026-03-13*
