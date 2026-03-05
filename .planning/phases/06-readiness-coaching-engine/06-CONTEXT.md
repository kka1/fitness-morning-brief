# Phase 6: Readiness & Coaching Engine - Context

**Gathered:** 2026-03-05
**Status:** Ready for planning

<domain>
## Phase Boundary

Compute an HRV-based readiness verdict with reasoning, track A/B/C session rotation, and calculate per-exercise progressive overload targets. Engine sits between raw data (Phases 2-5) and the AI prompt builder (Phase 7). No UI, no email — pure computation that outputs structured data for downstream consumption.

</domain>

<decisions>
## Implementation Decisions

### Readiness thresholds & logic
- 14-day rolling average as HRV baseline (not 7-day)
- HRV sets base verdict (green >105%, yellow 85-105%, red <85% of baseline)
- Sleep acts as modifier: poor sleep (<6h or low efficiency) can downgrade verdict one level (e.g., green → yellow)
- Missing HRV data → default to yellow ("train as planned")
- Cold start (first 14 days): always yellow, but show preliminary HRV numbers with caveat like "baseline incomplete (day 5/14)"

### Session rotation rules
- Strict sequential rotation: A → B → C → A regardless of gaps between sessions
- Next session determined by looking up the last completed session type
- Minimum 1 rest day between sessions — if trained yesterday, today is rest
- Red readiness → suggest deload option (session at ~70% of normal targets) instead of forcing rest or ignoring the signal
- Rest day recovery suggestions: Claude's discretion (context-aware or generic)

### Progressive overload strategy
- Configurable increments per exercise type in config.yaml, with defaults: compound +5lb, isolation +2.5lb or +1 rep
- Exercise classification (compound vs isolation): Claude's discretion on approach
- Failed set handling: repeat same weight/rep target next session until achieved
- Stall detection: 3 consecutive failures on same exercise → auto-deload (drop weight 10%, rebuild)

### Output format & structure
- Full reasoning chain in readiness output: HRV value, 14-day baseline, % deviation, sleep modifier applied, final verdict — Claude AI can pick what to surface in the brief
- Progressive overload targets include last performance + target: "Squat: last 180lb x 5 → target 185lb x 5"
- Frozen dataclasses for all engine outputs (match BiometricData/BodyComposition pattern from Phases 2-3)
- On red/deload days: output both normal targets AND deload targets (70%) — let Claude present the choice

### Claude's Discretion
- Active recovery suggestions for rest days (context-aware vs generic)
- Exercise compound/isolation classification approach
- Exact deload percentage (noted ~70% as guideline)
- How to present cold start caveat messaging

</decisions>

<specifics>
## Specific Ideas

- Readiness explanation should read like: "HRV 62ms is 15% above your 14-day average of 54ms — push hard today" (from roadmap success criteria)
- Tomorrow's session preview with targets on rest days (roadmap requirement)
- The engine should be the single source of truth for "what should I do today" — Phase 7 prompt builder just passes through its outputs

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 06-readiness-coaching-engine*
*Context gathered: 2026-03-05*
