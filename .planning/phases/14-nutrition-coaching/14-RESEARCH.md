# Phase 14: Nutrition Coaching - Research

**Researched:** 2026-03-13
**Domain:** Fitbit food API integration, macro target computation, email HTML rendering
**Confidence:** HIGH

## Summary

Phase 14 adds daily macro coaching to the morning brief by pulling yesterday's nutrition data from the Fitbit food API (synced via Cronometer), computing dynamic macro targets with carb cycling, and rendering a nutrition section with progress bars in the email. The existing codebase already has a "Daily Targets" card in the email template and system prompt section headers for it, but it currently contains only generic Claude-generated text with no real nutrition data.

The Fitbit food log API (`GET /1/user/-/foods/log/date/{date}.json`) returns a `summary` object with daily totals for calories, protein, carbs, and fat. The `nutrition` OAuth scope is required and is NOT currently in the Fitbit setup script -- re-authorization is needed (NUTR-02). The python-fitbit library provides `foods_log(date=...)` which wraps this endpoint directly.

**Primary recommendation:** Add a `fetch_nutrition()` function in `data_fetchers.py` using the existing Fitbit client, compute macro targets and adjustments in a new nutrition engine module, inject nutrition data into the prompt and email template, and update the Fitbit setup script to include the `nutrition` scope.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- Baseline targets auto-calculated from body weight (e.g., 1g protein/lb, carbs/fat derived from remaining calories)
- Training vs rest day split via carb cycling: higher carbs on training days, lower on rest days; protein stays constant; fat fills remaining calories
- Day-to-day adjustments use moderate compensation: if yesterday was 80g over on carbs, reduce today's target by ~40g (roughly 50% of overage)
- Protein floor: 100g minimum, never drops regardless of adjustments
- Fat floor: minimum fat target (e.g., 50g) to protect hormonal health
- No other hard floors or ceilings beyond protein and fat minimums
- Yesterday's intake displayed as a table with visual progress bars (similar to existing zone gauges using table-based marker positioning)
- Today's adjusted targets also shown -- so the user sees both yesterday's performance and what to aim for today
- Total calories displayed as a summary line alongside the P/C/F gram breakdown
- Nutrition section placed after Readiness, before Today's Session (Readiness -> Nutrition -> Today's Session -> Body Recomp Pulse -> Coaching Note)
- Style: actionable nudges -- specific and practical (e.g., "You were 35g short on protein -- add a shake or 150g chicken to today's meals")
- Nutrition gets its own coaching paragraph below the macro table, separate from the existing "One Coaching Note" (which stays for training insights)
- Claude ties nutrition advice to today's training context (e.g., "Training day -- prioritize carbs pre-workout" or "Rest day -- lower carb target today")
- When macros are on track (within ~10%), brief acknowledgment: "Macros on point yesterday -- keep it up."
- When no nutrition data: show today's targets only with no yesterday table. No nudge or commentary about missing data -- silent skip.
- Partial day logging (suspiciously low calories, e.g., <800): treat as missing. Don't base adjustments on incomplete data.
- When nutrition data is missing, today's targets use flat defaults (no carb cycling). Carb cycling only applies when yesterday's data is available to inform adjustments.

### Claude's Discretion
- Exact body-weight multipliers for baseline macro calculation
- Threshold for "suspiciously low" partial logging
- Specific food suggestions in actionable nudges
- Progress bar styling and color coding
- Calorie summary line placement (above or below macro table)

### Deferred Ideas (OUT OF SCOPE)
None -- discussion stayed within phase scope
</user_constraints>

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| python-fitbit | 0.3.1 | Fitbit API client | Already in use for all Fitbit data fetching |
| anthropic | current | Claude API | Already in use for brief generation |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| No new libraries needed | -- | -- | All functionality builds on existing stack |

**No new dependencies required.** The Fitbit food log API is accessible via the existing `python-fitbit` client using `client.foods_log(date=date_str)` or via `client.make_request(url)` (the pattern already used for HRV, sleep, etc.).

## Architecture Patterns

### Where Nutrition Code Lives

```
Existing files to modify:
├── data_fetchers.py      # Add fetch_nutrition() function
├── engine.py             # Add NutritionData dataclass, compute_macro_targets(),
│                         # nutrition prompt section, update system prompt
├── mailer.py             # Add nutrition card with progress bars, reorder sections
├── main.py               # Wire nutrition fetch into pipeline, pass to prompt builder
├── config.py             # Add nutrition config loading
├── config.example.yaml   # Add nutrition config section
├── fitbit_setup.py       # Add "nutrition" to SCOPES string

New files (none needed -- all fits in existing modules)
```

### Pattern 1: Nutrition Data Fetching (data_fetchers.py)

**What:** New `fetch_nutrition()` function following the exact same pattern as `fetch_hrv()`, `fetch_sleep()`, etc.

**API Endpoint:** `GET /1/user/-/foods/log/date/{date}.json`
**OAuth Scope Required:** `nutrition`
**Response key fields:** `summary.calories`, `summary.protein`, `summary.carbs`, `summary.fat`

```python
# Follows the existing pattern exactly (see fetch_hrv, fetch_sleep)
@dataclass(frozen=True)
class NutritionData:
    """Daily nutrition intake from Fitbit food log."""
    date: date
    calories: float | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None
    is_missing: bool = True  # True if no data logged

    @property
    def is_partial(self) -> bool:
        """Detect suspiciously low logging (treat as missing)."""
        if self.calories is not None and self.calories < 800:
            return True
        return False

    @property
    def has_valid_data(self) -> bool:
        """True if data exists and is not suspiciously partial."""
        return not self.is_missing and not self.is_partial


def fetch_nutrition(client: fitbit.Fitbit, target_date: date | None = None) -> NutritionData:
    """Fetch daily nutrition summary from Fitbit food log API."""
    target = target_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    try:
        url = f"https://api.fitbit.com/1/user/-/foods/log/date/{date_str}.json"
        resp = client.make_request(url)
        summary = resp.get("summary", {})
        calories = summary.get("calories")
        if calories is None or calories == 0:
            return NutritionData(date=target, is_missing=True)
        return NutritionData(
            date=target,
            calories=calories,
            protein_g=summary.get("protein"),
            carbs_g=summary.get("carbs"),
            fat_g=summary.get("fat"),
            is_missing=False,
        )
    except Exception as e:
        logger.warning("Nutrition fetch error: %s", e)
        return NutritionData(date=target)
```

### Pattern 2: Macro Target Computation (engine.py)

**What:** Compute daily macro targets based on body weight, training day status, and yesterday's intake.

**Key formulas (Claude's discretion on exact multipliers, recommend these):**
- Protein: 1.0 g/lb body weight (constant across training/rest days)
- Training day total calories: body_weight_lbs * 15 (approximate TDEE for active female)
- Rest day total calories: body_weight_lbs * 12-13
- Carb cycling: Training day carbs = 45% of remaining calories after protein; Rest day carbs = 30% of remaining
- Fat: fills remaining calories (minimum 50g floor)

```python
@dataclass(frozen=True)
class MacroTargets:
    """Computed daily macro targets."""
    calories: int
    protein_g: int
    carbs_g: int
    fat_g: int
    is_training_day: bool
    adjustments_applied: bool = False  # True if yesterday's intake influenced these
    adjustment_notes: list[str] = field(default_factory=list)

def compute_macro_targets(
    weight_lbs: float,
    is_training_day: bool,
    yesterday_nutrition: NutritionData | None = None,
    protein_floor_g: int = 100,
    fat_floor_g: int = 50,
) -> MacroTargets:
    """Compute today's macro targets with optional compensation adjustments."""
    # ... computation logic
```

### Pattern 3: Nutrition Section in Email (mailer.py)

**What:** Table-based progress bars following the existing `_zone_gauge()` pattern, using table cells for Gmail compatibility.

**Section order change:** Readiness -> **Nutrition** -> Today's Session -> Body Recomp -> Coaching Note

The existing `_zone_gauge()` in mailer.py uses table-based marker positioning that works in Gmail. The nutrition progress bars should use a simpler variant: a horizontal bar showing percentage fill against target.

```python
def _macro_progress_bar(actual: float, target: float, color: str) -> str:
    """Render a horizontal progress bar showing actual vs target.

    Uses table-based approach (Gmail-safe, no CSS position:absolute).
    """
    pct = min(100, (actual / target) * 100) if target > 0 else 0
    fill_width = max(1, int(pct))
    remaining = 100 - fill_width
    # Similar table structure to _zone_gauge but simpler (single bar)
    ...
```

### Pattern 4: Prompt Integration (engine.py)

**What:** Add NUTRITION section to the user prompt, add nutrition coaching instructions to system prompt.

The user prompt already has a structured format. Add a `NUTRITION` section between BIOMETRICS and LAST 3 SESSIONS:

```
YESTERDAY'S NUTRITION
- Calories: 1,650 (target: 1,800)
- Protein: 95g (target: 117g) -- 22g SHORT
- Carbs: 180g (target: 165g) -- 15g over
- Fat: 55g (target: 58g) -- on track

TODAY'S ADJUSTED TARGETS (training day)
- Calories: 1,793
- Protein: 117g (floor: 100g)
- Carbs: 158g (reduced 7g from yesterday's overage)
- Fat: 58g
```

### Anti-Patterns to Avoid
- **Hardcoding user-specific macro targets in system prompt:** The current system prompt has hardcoded "120-130g protein" and "1,800-1,900 cal". Replace with dynamic values from the macro computation engine.
- **Computing macro targets in Claude:** Claude should receive pre-computed targets. The engine computes, Claude explains and nudges.
- **Double-counting nutrition coaching:** Nutrition gets its own section/coaching paragraph. The existing "One Coaching Note" stays for training insights only.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Fitbit API calls | Raw HTTP requests | `client.make_request(url)` pattern from existing code | Token refresh handled automatically |
| Gmail-safe progress bars | CSS-based rendering | Table-based approach matching `_zone_gauge()` | Gmail strips CSS position/float |
| Macro target formulas | Complex nutrition models | Simple body-weight multipliers with floors | User decided on simplicity; Claude provides coaching nuance |

## Common Pitfalls

### Pitfall 1: Fitbit Nutrition Scope Missing
**What goes wrong:** API returns 403/401 because current OAuth tokens don't include `nutrition` scope.
**Why it happens:** `fitbit_setup.py` currently has `SCOPES = "heartrate sleep activity oxygen_saturation respiratory_rate temperature cardio_fitness electrocardiogram"` -- no `nutrition`.
**How to avoid:** Add `nutrition` to the SCOPES string and re-run `fitbit_setup.py`. User must re-authorize.
**Warning signs:** 403 error on food log endpoint.

### Pitfall 2: Cronometer Sync Timing
**What goes wrong:** Yesterday's food data is incomplete because Cronometer syncs to Fitbit with a delay.
**Why it happens:** Cronometer -> Fitbit sync is not instant. If user logs dinner late, it may not sync before the 7 AM pipeline run.
**How to avoid:** The "partial logging" detection (<800 cal threshold) handles this. Treat as missing data.
**Warning signs:** Consistently low calorie readings for yesterday.

### Pitfall 3: Nutrition Data Response Shape
**What goes wrong:** Code crashes on missing fields in the Fitbit response.
**Why it happens:** The `summary` key may be missing if no food was logged at all.
**How to avoid:** Follow the existing SEC-05 validation pattern: check `isinstance(resp, dict)`, check for `summary` key existence, default to None.

### Pitfall 4: Hardcoded Nutrition Values in System Prompt
**What goes wrong:** The system prompt currently has hardcoded nutrition values ("`120-130g/day protein`", "`1,800-1,900 cal`") that conflict with dynamic targets.
**Why it happens:** These were added before nutrition data was available.
**How to avoid:** Replace hardcoded values with dynamic values from the macro computation, or remove specific numbers from the system prompt and let the user prompt's NUTRITION section provide the real data.

### Pitfall 5: Email Section Reordering
**What goes wrong:** The nutrition card appears in the wrong position, or the existing Daily Targets card duplicates nutrition info.
**Why it happens:** The current email has a "Daily Targets" card (from Claude's text) AND we're adding a data-driven nutrition card.
**How to avoid:** Replace the existing "Daily Targets" card with the new nutrition card. The nutrition card should contain: (1) yesterday's intake table with progress bars, (2) today's targets table, (3) Claude's nutrition coaching paragraph. This consolidates the existing Daily Targets section.

### Pitfall 6: Max Tokens Pressure
**What goes wrong:** Adding a nutrition section to the prompt and expecting a nutrition coaching paragraph in the response pushes past the 1000 max_tokens limit.
**Why it happens:** Current brief already uses most of the token budget.
**How to avoid:** Consider increasing `max_tokens` in config (e.g., to 1200-1500). Alternatively, render the nutrition data tables directly in the email HTML (engine-computed, not Claude-generated) and only ask Claude for the coaching paragraph.

## Code Examples

### Fitbit Food Log API Response Shape
```json
{
  "foods": [
    {
      "isFavorite": false,
      "logDate": "2026-03-12",
      "logId": 123456,
      "loggedFood": {
        "name": "Chicken Breast",
        "amount": 6.0,
        "calories": 280
      },
      "nutritionalValues": {
        "calories": 280,
        "carbs": 0,
        "fat": 6,
        "fiber": 0,
        "protein": 53,
        "sodium": 120
      }
    }
  ],
  "summary": {
    "calories": 1650,
    "carbs": 180,
    "fat": 55,
    "fiber": 22,
    "protein": 95,
    "sodium": 1800,
    "water": 2000
  },
  "goals": {
    "calories": 1800
  }
}
```

### Current Fitbit Setup Scopes (needs update)
```python
# fitbit_setup.py line 17 — CURRENT (missing nutrition):
SCOPES = "heartrate sleep activity oxygen_saturation respiratory_rate temperature cardio_fitness electrocardiogram"

# UPDATED (add nutrition):
SCOPES = "heartrate sleep activity oxygen_saturation respiratory_rate temperature cardio_fitness electrocardiogram nutrition"
```

### Existing _zone_gauge Pattern for Reference (mailer.py)
The `_zone_gauge()` function at line 58 of mailer.py shows the Gmail-safe table-based approach. The nutrition progress bars should use a simplified version: a single-color fill bar rather than a multi-zone gauge. Key technique: use `<td>` width percentages for fill vs empty.

### Config.yaml Nutrition Section (new)
```yaml
# Nutrition coaching
nutrition:
  protein_g_per_lb: 1.0          # grams protein per pound body weight
  training_day_cal_per_lb: 15    # calories per pound on training days
  rest_day_cal_per_lb: 12.5      # calories per pound on rest days
  protein_floor_g: 100           # minimum daily protein (grams)
  fat_floor_g: 50                # minimum daily fat (grams)
  compensation_rate: 0.5         # fraction of yesterday's over/under to compensate
  partial_logging_threshold: 800 # calories below this = treat as missing
  training_day_carb_pct: 0.45   # % of remaining cals from carbs on training day
  rest_day_carb_pct: 0.30       # % of remaining cals from carbs on rest day
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Hardcoded nutrition in system prompt | Dynamic targets from body weight + adjustment engine | This phase | Personalized, adaptive coaching |
| "Daily Targets" card from Claude text | Data-driven nutrition card with progress bars | This phase | Consistent, accurate display |
| No nutrition data in pipeline | Fitbit food API integration | This phase | Real macro tracking |

## Open Questions

1. **Weekly rolling average storage (NUTR-06)**
   - What we know: Need 7-day rolling averages for each macro
   - What's unclear: Should we store nutrition history in SQLite (like biometrics in `workout_store.py`) or compute from 7 daily API calls?
   - Recommendation: Store in SQLite via WorkoutStore -- add a `nutrition_daily` table. Fetching 7 days of API data each morning would be wasteful. Store each day's intake when fetched, compute rolling avg from stored data.

2. **Max tokens budget**
   - What we know: Current max_tokens is 1000. Adding nutrition prompt data and expecting a nutrition coaching paragraph will increase response length.
   - What's unclear: Exact token budget needed.
   - Recommendation: Render the macro tables (yesterday + today's targets) in engine-computed HTML in mailer.py (not Claude-generated text). Only ask Claude for a 2-3 sentence nutrition coaching paragraph. This keeps the Claude response size manageable.

3. **Compensation across multiple days**
   - What we know: User decided 50% compensation for single-day overage.
   - What's unclear: If user is 80g over on carbs for 3 consecutive days, does compensation accumulate or cap?
   - Recommendation: Apply compensation only to yesterday (single-day lookback). Don't accumulate. This is simpler and the user context says "moderate compensation" not "strict accounting."

## Sources

### Primary (HIGH confidence)
- Fitbit Web API nutrition docs: https://dev.fitbit.com/build/reference/web-api/nutrition/get-food-log/
- python-fitbit library source: https://python-fitbit.readthedocs.io/en/latest/_modules/fitbit/api.html
- Existing codebase: `data_fetchers.py`, `engine.py`, `mailer.py`, `main.py`, `config.py`, `fitbit_setup.py`

### Secondary (MEDIUM confidence)
- Fitbit OAuth scopes: https://dev.fitbit.com/build/reference/web-api/developer-guide/authorization/

### Tertiary (LOW confidence)
- None -- all findings verified against official docs and existing codebase

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- no new dependencies, all verified against existing codebase
- Architecture: HIGH -- follows exact patterns already established in the codebase
- Fitbit API: HIGH -- verified against official Fitbit developer docs
- Macro formulas: MEDIUM -- body-weight multipliers are standard sports nutrition, but exact values are Claude's discretion per user decision
- Pitfalls: HIGH -- identified from actual codebase inspection (missing scope, hardcoded values, section ordering)

**Research date:** 2026-03-13
**Valid until:** 2026-04-13 (stable -- Fitbit API and existing patterns are well-established)
