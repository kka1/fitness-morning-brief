---
phase: quick-002
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - engine.py
autonomous: true

must_haves:
  truths:
    - "User who completed all sets at top of rep range across 3 'stalled' sessions gets INCREASE recommendation, not deload"
    - "User who shows significant rep drop-off across sets in last session (failure) AND is stalled gets deload"
    - "User with consistent reps across all sets (no failure) never gets auto-deloaded"
  artifacts:
    - path: "engine.py"
      provides: "Smarter progressive overload logic in compute_overload_targets()"
      contains: "hit_failure"
  key_links:
    - from: "engine.py:compute_overload_targets"
      to: "ExerciseTarget dataclass"
      via: "same fields, no schema change"
      pattern: "ExerciseTarget\\("
---

<objective>
Fix the progressive overload logic in `compute_overload_targets()` to be smarter about when to deload vs when to suggest weight increases.

Purpose: The current logic triggers auto-deload after 3 sessions of flat weight+reps, but this is too aggressive. It misses that a user hitting top-of-range reps consistently (e.g., all 8s in a 5-8 range) is READY TO INCREASE, not stalled. It also doesn't detect actual failure (reps dropping across sets within a session). The fix ensures deloads only happen when the user is genuinely struggling.

Output: Updated `compute_overload_targets()` function with failure detection and smarter stall logic.
</objective>

<execution_context>
@/Users/komalagarwal/.claude/get-shit-done/workflows/execute-plan.md
@/Users/komalagarwal/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@engine.py (lines 854-874 for ExerciseTarget dataclass, lines 1072-1257 for compute_overload_targets)
@main.py (lines 314-341 for how exercise_last_sets and exercise_history are built)
@workout_store.py (lines 636-700 for get_last_exercise_sets, lines 701-706 for get_exercise_attempt_history)
</context>

<tasks>

<task type="auto">
  <name>Task 1: Add failure detection and fix stall/deload logic in compute_overload_targets()</name>
  <files>engine.py</files>
  <action>
Modify `compute_overload_targets()` (lines 1072-1257) with these changes. Do NOT change the ExerciseTarget dataclass or its field names (backward compat with mailer.py).

**1. Add failure detection helper (before compute_overload_targets or inside it):**

Create a helper `_detect_failure(sets_raw: list[dict], max_reps: int | None) -> bool` that analyzes the last session's sets for a given exercise:
- Extract reps from all working sets (filter out warmup sets if `set_type` field exists and equals "warmup"; treat missing set_type as working set)
- If fewer than 2 working sets, return False (can't detect failure from 1 set)
- Calculate: did reps drop significantly from first working set to last? A "significant drop" = last set reps <= first set reps - 2 (e.g., 8,8,6 = failure; 8,8,7 = not failure; 8,7,5 = failure)
- Also check: if ANY set dropped below the min of the rep range, that's failure
- Return True if failure detected, False otherwise

**2. Add rep-range-top detection across history:**

Create a helper `_hit_top_in_stall_window(history: list[dict], max_reps: int | None) -> bool`:
- Look at the last 3 sessions in `history` (the stall window)
- If ANY session had `best_reps >= max_reps`, return True (user was strong enough to hit top of range at least once during the "stall")
- This means the user should try increasing weight, not deloading

**3. Rewrite the stall detection block (lines 1139-1173):**

Keep the same structure but add nuance:
- Still detect when weight AND reps are flat/declining across 3 sessions (same logic as now)
- BUT after detecting a stall, apply two overrides:
  a. If `_hit_top_in_stall_window(history, max_reps)` is True -> NOT a real stall, user should INCREASE. Set `stalled = False`, `stall_count = 0`.
  b. If `_detect_failure(last_sets_raw, max_reps)` is False -> NOT a real stall (user completed sets cleanly). Set `stalled = False`, keep `stall_count` as informational but cap at 2 (won't trigger deload).

- A TRUE stall (triggers deload) requires ALL THREE:
  1. Weight AND reps flat/declining for 3 sessions (existing check)
  2. User did NOT hit top of rep range in any of those 3 sessions
  3. User DID show failure in the most recent session (reps dropping across sets)

**4. Update the target computation block (lines 1175-1220):**

The `elif stalled:` block (auto-deload) stays the same but will now only trigger for genuine stalls.

Add a new case BEFORE the `elif stalled:` block: if the stall detection found `_hit_top_in_stall_window` was True (user hit top of range during stall window), treat it like `hit_top_of_range` -- suggest INCREASE. You can set a local flag like `stall_override_increase = True` during stall detection and check it here.

Update reasoning strings:
- For stall-override-increase: `"{name}: INCREASE -- hit top of range ({max_reps} reps) during stall window -> move to {target_lbs}lb x {min_reps}"`
- For stall with no failure: `"{name}: Repeat {last_weight_lbs}lb -- flat 3 sessions but no failure detected, keep pushing ({stall_count}/3)"`
- Keep existing deload reasoning for genuine stalls (failure + flat + never hit top)

**5. Update the inline smoke tests (around line 2240+):**

Find the existing stall test in `if __name__ == "__main__":` block (around line 2260-2280 where `stall_history` is built). Add two additional test scenarios:

a. "Stall with top-of-range reps" test: Create history where weight is flat but best_reps equals max_reps in at least one session. Also provide last_sets_raw with consistent reps (no failure). Verify: `auto_deloaded` is False, reasoning contains "INCREASE".

b. "Stall with failure" test: Create history where weight AND reps are flat, AND last_sets_raw shows reps dropping (e.g., [8, 7, 5]). Verify: `auto_deloaded` is True, reasoning contains "deload".

c. "Stall with no failure" test: Create history where weight AND reps are flat, but last_sets_raw shows consistent reps (e.g., [6, 6, 6]) and none hit top of range. Verify: `auto_deloaded` is False (user should keep trying, not deload).
  </action>
  <verify>
Run `python engine.py` -- all existing smoke tests pass plus the 3 new stall scenarios print correct results:
- Stall + top-of-range -> INCREASE (not deload)
- Stall + failure -> deload (genuine stall)
- Stall + no failure + not at top -> repeat (not deload, keep trying)

Run `python main.py --dry-run` if available, or import engine and call compute_overload_targets manually to confirm no import errors.
  </verify>
  <done>
The progressive overload logic correctly distinguishes between:
1. A user who is "stalled" but actually strong enough to increase (hit top of range) -> recommends INCREASE
2. A user who is genuinely stalled AND failing (reps dropping across sets) -> recommends deload
3. A user who is flat but not failing -> recommends repeat (keep trying before deloading)

No changes to ExerciseTarget dataclass fields. All existing smoke tests still pass. Backward compatible with mailer.py and all callers.
  </done>
</task>

</tasks>

<verification>
1. `python engine.py` runs all smoke tests successfully (exit code 0)
2. The 3 new stall test scenarios produce correct recommendations
3. No changes to ExerciseTarget dataclass signature
4. grep for "auto_deloaded = True" only happens in the genuine-stall branch (failure + flat + no top-of-range)
</verification>

<success_criteria>
- Cable Crunch scenario (user hitting 8 reps consistently at same weight for 3 sessions in a 5-8 range) would get "INCREASE" not "deload"
- Romanian Deadlift scenario (user completing clean sets without rep dropoff) would NOT get "deload"
- Genuine stall (user failing with dropping reps AND no progress) still gets deload as before
- Zero breaking changes to downstream consumers (mailer.py, main.py)
</success_criteria>

<output>
After completion, create `.planning/quick/002-smarter-progressive-overload-logic/002-SUMMARY.md`
</output>
