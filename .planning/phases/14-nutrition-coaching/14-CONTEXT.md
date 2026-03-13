# Phase 14: Nutrition Coaching - Context

**Gathered:** 2026-03-13
**Status:** Ready for planning

<domain>
## Phase Boundary

Daily macro coaching in the morning brief. Pull yesterday's protein, carbs, and fat intake from Fitbit food API (Cronometer sync), compare against dynamically adjusted targets, enforce protein and fat floors, and gracefully handle missing nutrition data. No meal planning, no food logging integration, no recipe suggestions.

</domain>

<decisions>
## Implementation Decisions

### Macro Targets & Adjustments
- Baseline targets auto-calculated from body weight (e.g., 1g protein/lb, carbs/fat derived from remaining calories)
- Training vs rest day split via carb cycling: higher carbs on training days, lower on rest days; protein stays constant; fat fills remaining calories
- Day-to-day adjustments use moderate compensation: if yesterday was 80g over on carbs, reduce today's target by ~40g (roughly 50% of overage)
- Protein floor: 100g minimum, never drops regardless of adjustments
- Fat floor: minimum fat target (e.g., 50g) to protect hormonal health
- No other hard floors or ceilings beyond protein and fat minimums

### Brief Presentation
- Yesterday's intake displayed as a table with visual progress bars (similar to existing zone gauges using table-based marker positioning)
- Today's adjusted targets also shown — so the user sees both yesterday's performance and what to aim for today
- Total calories displayed as a summary line alongside the P/C/F gram breakdown
- Nutrition section placed after Readiness, before Today's Session (Readiness → Nutrition → Today's Session → Body Recomp Pulse → Coaching Note)

### Coaching Tone & Depth
- Style: actionable nudges — specific and practical (e.g., "You were 35g short on protein — add a shake or 150g chicken to today's meals")
- Nutrition gets its own coaching paragraph below the macro table, separate from the existing "One Coaching Note" (which stays for training insights)
- Claude ties nutrition advice to today's training context (e.g., "Training day — prioritize carbs pre-workout" or "Rest day — lower carb target today")
- When macros are on track (within ~10%), brief acknowledgment: "Macros on point yesterday — keep it up." Quick positive, don't over-explain.

### Missing Data Handling
- When no nutrition data: show today's targets only with no yesterday table. No nudge or commentary about missing data — silent skip.
- Partial day logging (suspiciously low calories, e.g., <800): treat as missing. Don't base adjustments on incomplete data.
- When nutrition data is missing, today's targets use flat defaults (no carb cycling). Carb cycling only applies when yesterday's data is available to inform adjustments.

### Claude's Discretion
- Exact body-weight multipliers for baseline macro calculation
- Threshold for "suspiciously low" partial logging
- Specific food suggestions in actionable nudges
- Progress bar styling and color coding
- Calorie summary line placement (above or below macro table)

</decisions>

<specifics>
## Specific Ideas

- Progress bars should follow the same table-based approach as existing zone gauges (Gmail strips CSS position:absolute)
- Carb cycling is the key differentiator between training and rest days — not just a calorie bump
- The nutrition section should feel like a natural extension of the brief, not a bolt-on
- Moderate compensation smooths out day-to-day swings rather than strict "you owe me" accounting

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 14-nutrition-coaching*
*Context gathered: 2026-03-13*
