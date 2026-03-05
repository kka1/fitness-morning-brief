# Phase 5: Body Composition Analysis - Context

**Gathered:** 2026-03-05
**Status:** Ready for planning

<domain>
## Phase Boundary

Compute rolling averages, weekly rate of change, and trend flags from stored Withings body composition data (weight, body fat %, muscle mass). This phase produces analysis outputs that feed into the Claude prompt builder. It does NOT add new data sources or coaching logic (those are Phase 6+).

</domain>

<decisions>
## Implementation Decisions

### Trend flagging thresholds
- Flag both rapid weight loss AND rapid weight gain at symmetric 1% body weight per week threshold
- Flags include a human-readable explanation, e.g., "RAPID_LOSS: -1.2% BW this week (threshold: 1%)"
- Format: flag enum/label + explanation string (not just a boolean)

### Rate of change window
- 7-day rolling average as the primary window
- Weekly rate of change compares current 7-day average to previous 7-day average

### Trend direction labels
- Separate trend label for each metric (weight, body fat %, muscle mass)

### Claude's Discretion
- **Body fat % flagging**: Whether body fat % rate of change gets its own threshold flag, or just trend labels
- **Muscle mass flagging**: Whether muscle mass drops get their own alert threshold
- **Calculation method**: Week-over-week average comparison vs linear regression slope — pick what's simplest and most explainable
- **Data gap handling**: Whether to use available-data-only or carry-forward for missing weigh-in days
- **Minimum data threshold**: How many readings in 7 days before showing "limited data" note (roadmap says use available data with note)
- **Longer-term window**: Whether to add a 30-day trend alongside 7-day
- **Trend granularity**: 3 labels (losing/stable/gaining) vs 5 labels (rapid loss/losing/stable/gaining/rapid gain)
- **Stability band**: What % change per week counts as "stable" vs a real trend
- **Streak duration**: Whether trend labels include how long the trend has been going
- **Recomp pattern detection**: Whether to pre-compute pattern labels (recomping, lean gaining, cutting) or let Claude interpret from raw trends
- **Goal comparison**: Whether to compare current body comp against user-defined targets in config.yaml
- **Output content**: Whether analysis output bundles raw values with computed trends, or just computed values
- **Pipeline placement**: Where analyze_body_composition() lives (engine.py is the natural fit)

</decisions>

<specifics>
## Specific Ideas

No specific requirements — open to standard approaches. User gave broad discretion on implementation details for this computation-heavy phase.

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope.

</deferred>

---

*Phase: 05-body-composition-analysis*
*Context gathered: 2026-03-05*
