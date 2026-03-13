# Phase 15: Zone 2 Cardio & Sauna - Context

**Gathered:** 2026-03-13
**Status:** Ready for planning

<domain>
## Phase Boundary

Recovery-gated zone 2 cardio recommendations on non-lifting days with heart rate targets (Karvonen formula), duration scaled to readiness, modality options from configured list, weekly session tracking with 4-week ramp-up, and optional sauna suggestions. Cardio appears inside the existing workout/session section of the brief — not as a separate card.

</domain>

<decisions>
## Implementation Decisions

### Cardio recommendation display
- HR target shown as range only (e.g., "Keep HR between 124-138 bpm") — no percentage or formula context
- Cardio section lives inside the existing "Today's Session" section — on rest days, this becomes the cardio recommendation instead of a lifting prescription
- Modalities listed as primary recommendation + alternatives (e.g., "Recommended: Treadmill (30 min) — or: walking pad, outdoor run")
- No mention of cardio on training days — lifting days focus purely on lifting

### Modality selection logic
- Claude picks modalities contextually based on readiness, recent history, and whatever reasoning is relevant
- Modality intensity maps to readiness: lower-intensity options (walking pad + vest, easy outdoor walk) on yellow days, higher-intensity (stairmaster, outdoor run) on green days
- High-intensity modalities (stairmaster, outdoor run) excluded on yellow readiness — only available on green days
- All configured modalities: treadmill, walking pad + weighted vest, outdoor run, elliptical, stairmaster

### Ramp-up & weekly tracking
- Completed cardio sessions detected from Fitbit logged workouts (not Strong/Hevy — Fitbit captures cardio activities)
- Week boundary: Monday to Sunday (calendar week, counter resets every Monday)
- 4-week ramp schedule: week 1-2 → 1 session/week, week 3-4 → 2 sessions/week, then up to 3/week
- If user misses the target sessions in a ramp-up week, repeat that week (conservative — don't advance until target is met)
- Post-ramp: readiness-gated weekly cap — e.g., 2/week if readiness has been mostly yellow, 3/week if mostly green

### Sauna recommendation
- Suggested on any rest day, regardless of whether cardio is also recommended
- Simple one-line nudge: "Consider a sauna session today for recovery" — no duration/temperature specifics
- Appears at the end of the cardio/session section as a recovery note
- No frequency tracking or caps — just a suggestion when applicable

### Claude's Discretion
- Exact Karvonen formula implementation details
- How to determine "mostly yellow" vs "mostly green" for post-ramp cap
- Duration scaling specifics within the 45-min ceiling
- Cardio workout type detection from Fitbit activity logs

</decisions>

<specifics>
## Specific Ideas

- Modality presentation: "Recommended: [primary] — or: [alt1], [alt2]" format (not bullet list)
- Readiness gates cardio differently than lifting — yellow still allows cardio, just with safer modality choices
- Ramp-up is completion-gated, not time-gated — user must hit the weekly target to advance

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 15-zone2-cardio-sauna*
*Context gathered: 2026-03-13*
