---
phase: quick-001
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - main.py
  - engine.py
  - mailer.py
  - config.example.yaml
  - setup_launchd.py
autonomous: true

must_haves:
  truths:
    - "Daily email contains no nutrition/macro content (no Nutrition Coaching section, no macro targets, no yesterday intake)"
    - "Pipeline no longer fetches nutrition data from Fitbit food API"
    - "Email sends at 10 AM CST instead of 7 AM CST"
    - "Reply watcher polling window is 10 AM - 1 PM instead of 8 AM - 12 PM"
  artifacts:
    - path: "main.py"
      provides: "Pipeline without nutrition fetch/compute steps"
    - path: "engine.py"
      provides: "System prompt without nutrition rules, user prompt without NUTRITION section"
    - path: "mailer.py"
      provides: "HTML email without nutrition card"
    - path: "config.example.yaml"
      provides: "Updated send_time and removed nutrition config"
  key_links:
    - from: "main.py"
      to: "engine.py"
      via: "build_user_prompt call without nutrition params"
    - from: "main.py"
      to: "mailer.py"
      via: "format_brief_html call without nutrition params"
---

<objective>
Remove all nutrition/macro content from the daily email pipeline and update scheduling times.

Purpose: User no longer wants nutrition coaching in daily briefs. Also shifting send time to 10 AM CST and reply window to 10 AM - 1 PM.
Output: Clean pipeline with no nutrition references in prompts or emails, updated schedule config.
</objective>

<execution_context>
@/Users/komalagarwal/.claude/get-shit-done/workflows/execute-plan.md
@/Users/komalagarwal/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@main.py
@engine.py
@mailer.py
@config.example.yaml
@config.py
@setup_launchd.py
</context>

<tasks>

<task type="auto">
  <name>Task 1: Remove nutrition from pipeline, prompts, and email template</name>
  <files>main.py, engine.py, mailer.py</files>
  <action>
**main.py** -- Remove nutrition data fetching and processing:
1. Remove Step 2b entirely (lines 271-297): the `fetch_nutrition` block that fetches yesterday's macros from Fitbit
2. Remove Step 5b entirely (lines 430-472): the `compute_macro_targets` and `compute_nutrition_averages` block
3. Remove `nutrition_data`, `macro_targets`, `nutrition_averages`, and `yesterday_was_training` from the `build_user_prompt()` call (lines 636-639). Pass None or remove these kwargs entirely.
4. Remove `nutrition_data`, `macro_targets`, `nutrition_averages` from both `format_brief_html()` calls (dry-run at line 672-675 and email at line 692-699).
5. Remove unused imports: `NutritionData`, `fetch_nutrition`, `MacroTargets`, `compute_macro_targets`, `compute_nutrition_averages` from the import blocks.
6. Remove the `yesterday_was_training` variable and the WorkoutStore lookup for it (lines 439-446).
7. Remove the `max_tokens` warning about nutrition truncation (lines 552-557).

**engine.py** -- Remove nutrition from prompts:
1. In `build_system_prompt()`: Remove the NUTRITION coaching philosophy lines (lines 1301-1308 -- the 4 lines starting with "- NUTRITION:" through "- Do NOT duplicate nutrition advice").
2. In `build_system_prompt()`: Remove "## Nutrition Coaching" from the RESPONSE FORMAT section (lines 1375-1378). Keep Readiness, Today's Session, Body Recomp Pulse, One Coaching Note.
3. In `build_user_prompt()`: Remove the `nutrition_data`, `macro_targets`, `nutrition_averages`, `yesterday_was_training` parameters from the function signature.
4. In `build_user_prompt()`: Remove the entire NUTRITION section builder (lines 1829-1882) and remove `{nutrition_section}` from the f-string template (line 1899).
5. Keep `compute_macro_targets`, `compute_nutrition_averages`, `MacroTargets`, and `NutritionData` classes in engine.py -- they are unused by the pipeline now but do not need deletion (avoid unnecessary churn).

**mailer.py** -- Remove nutrition card from HTML email:
1. In `format_brief_html()`: Remove the `nutrition_data`, `macro_targets`, `nutrition_averages` parameters from the function signature.
2. Remove the `nutrition_coaching_text` extraction from sections (line 733) and the `_build_nutrition_card()` call (lines 734-738).
3. Remove the nutrition card HTML insertion from the email body (find where the nutrition_card variable is inserted into the final HTML and remove it).
4. Keep `_build_nutrition_card()` and `_macro_progress_bar()` helper functions in mailer.py -- avoid unnecessary deletion.

IMPORTANT: After removing nutrition params, ensure all call sites match. The `generate_brief` call in main.py does NOT use nutrition params directly, so it should be unaffected.
  </action>
  <verify>
Run `python main.py --brief --dry-run` and confirm:
- No "Fetch nutrition" step in logs
- No "Compute macro targets" step in logs
- No "NUTRITION" section in the printed prompt/brief
- The HTML preview file in logs/dry_run/ contains no "Nutrition" card
- No Python errors or import failures
  </verify>
  <done>
Pipeline runs end-to-end without fetching, computing, or displaying any nutrition/macro content. Claude prompt has no NUTRITION section. HTML email has no nutrition card. No "Nutrition Coaching" section requested from Claude.
  </done>
</task>

<task type="auto">
  <name>Task 2: Update send time to 10 AM CST and reply window to 10 AM - 1 PM</name>
  <files>config.example.yaml, setup_launchd.py</files>
  <action>
**config.example.yaml**:
1. Change `send_time: "08:30"` to `send_time: "10:00"` under the email section (line 118).
2. Remove the entire `nutrition:` config block (lines 121-131) since it is no longer used by the pipeline.
3. Update the comment on `schedule_time_utc` (line 23) from `# 7 AM CST = 13:00 UTC` to `# 10 AM CST = 16:00 UTC` and change the value to `"16:00"`.

**User's config.yaml** (git-ignored, but user needs to update):
- Do NOT modify config.yaml directly (it is git-ignored and personal).
- The user will need to update their own config.yaml send_time to "10:00" and re-run `python setup_launchd.py install`.

**setup_launchd.py**:
- No code changes needed. It already reads send_time from config.yaml and converts to UTC. The user just needs to re-run `python setup_launchd.py install` after updating their config.yaml.

**Reply watcher window**:
- Search for any file that defines the 8 AM - 12 PM polling window. Check config.py and config.example.yaml for reply-related settings.
- If the reply watcher window is hardcoded somewhere, update it from 8:00-12:00 to 10:00-13:00.
- If no reply watcher code exists yet (Phase 16 may not be implemented), note this in the summary and skip.

After changes, print a clear message to the user:
"UPDATE REQUIRED: Edit your config.yaml to set send_time: '10:00' and re-run: python setup_launchd.py install"
  </action>
  <verify>
1. `grep -n "send_time" config.example.yaml` shows "10:00"
2. `grep -n "nutrition" config.example.yaml` returns no matches (nutrition block removed)
3. `grep -n "schedule_time_utc" config.example.yaml` shows "16:00"
4. `python setup_launchd.py status` runs without error
  </verify>
  <done>
config.example.yaml reflects 10 AM CST send time with no nutrition config. User is instructed to update their personal config.yaml and re-install the launchd job. Reply watcher window updated if code exists, or noted as not-yet-implemented.
  </done>
</task>

</tasks>

<verification>
1. `python main.py --brief --dry-run` completes without errors and shows no nutrition content
2. The generated HTML preview has no nutrition card or macro data
3. `config.example.yaml` has send_time "10:00" and no nutrition section
4. All imports in main.py resolve without errors
5. Claude's system prompt (visible in --brief output) has no "Nutrition Coaching" section header
</verification>

<success_criteria>
- Daily email brief contains zero nutrition/macro content
- Pipeline skips nutrition fetch and computation entirely
- config.example.yaml updated to 10 AM CST
- Reply window documented/updated for 10 AM - 1 PM
- `python main.py --brief --dry-run` runs clean
</success_criteria>

<output>
After completion, create `.planning/quick/001-remove-nutrition-from-emails-send-time-t/001-SUMMARY.md`
</output>
