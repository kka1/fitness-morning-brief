"""End-to-end pipeline test with happy path and degradation scenarios.

CLI interface:
    python test_e2e.py                    # Run E2E in dry-run mode (default)
    python test_e2e.py --live             # Run E2E with real email send
    python test_e2e.py --degrade fitbit   # Simulate Fitbit failure
    python test_e2e.py --degrade withings # Simulate Withings failure
    python test_e2e.py --degrade workouts # Simulate workout sync failure
    python test_e2e.py --degrade all      # Simulate all sources failing
"""

import argparse
import os
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

# ---------------------------------------------------------------------------
# Output directory
# ---------------------------------------------------------------------------

OUTPUT_DIR = Path("logs/e2e_test")


def _ensure_output_dir() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def _save_output(label: str, text: str | None, html: str | None) -> None:
    """Save test output artifacts to logs/e2e_test/ with timestamps."""
    _ensure_output_dir()
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    if text:
        (OUTPUT_DIR / f"{label}_{ts}.txt").write_text(text, encoding="utf-8")
    if html:
        (OUTPUT_DIR / f"{label}_{ts}.html").write_text(html, encoding="utf-8")


# ---------------------------------------------------------------------------
# Check helpers
# ---------------------------------------------------------------------------

class CheckResult:
    """Single validation check outcome."""

    def __init__(self, name: str, passed: bool, detail: str = "", warning: bool = False):
        self.name = name
        self.passed = passed
        self.detail = detail
        self.warning = warning  # warning-level checks don't cause overall FAIL

    def __str__(self) -> str:
        if self.warning and not self.passed:
            tag = "WARN"
        else:
            tag = "PASS" if self.passed else "FAIL"
        msg = f"  [{tag}] {self.name}"
        if self.detail:
            msg += f" -- {self.detail}"
        return msg


def _print_results(results: list[CheckResult], label: str) -> bool:
    """Print check results and return True if all non-warning checks passed."""
    print(f"\n{'=' * 60}")
    print(f"  {label}")
    print(f"{'=' * 60}")
    for r in results:
        print(str(r))

    hard_failures = [r for r in results if not r.passed and not r.warning]
    warnings = [r for r in results if not r.passed and r.warning]
    total = len(results)
    passed = sum(1 for r in results if r.passed)

    print(f"\n  {passed}/{total} checks passed", end="")
    if warnings:
        print(f", {len(warnings)} warning(s)", end="")
    print()

    if hard_failures:
        print(f"\n  E2E Test: FAIL ({len(hard_failures)} issue(s))")
        return False
    else:
        print(f"\n  E2E Test: PASS")
        return True


# ---------------------------------------------------------------------------
# Credential check
# ---------------------------------------------------------------------------

def _check_credentials() -> list[str]:
    """Check which credentials are available. Returns list of missing ones."""
    # Import config to trigger .env loading
    try:
        import config
    except SystemExit:
        return ["config loading failed -- .env or config.yaml missing"]
    except Exception as e:
        return [str(e)]

    missing = []
    if not getattr(config, "FITBIT_CLIENT_ID", ""):
        missing.append("FITBIT_CLIENT_ID")
    if not getattr(config, "WITHINGS_CLIENT_ID", ""):
        missing.append("WITHINGS_CLIENT_ID")
    if not getattr(config, "ANTHROPIC_API_KEY", ""):
        missing.append("ANTHROPIC_API_KEY")
    return missing


# ---------------------------------------------------------------------------
# Happy-path E2E test
# ---------------------------------------------------------------------------

def run_e2e(live: bool = False) -> bool:
    """Run the full pipeline end-to-end and validate the output.

    Args:
        live: If True, send a real email. If False, save output to files only.

    Returns:
        True if all checks pass, False otherwise.
    """
    results: list[CheckResult] = []

    # Check credentials first
    missing = _check_credentials()
    if missing:
        print(f"\n  Skipping E2E test -- missing credentials: {', '.join(missing)}")
        print("  Set up .env and config.yaml to run the full pipeline test.")
        return False

    import config
    import data_fetchers
    import workout_fetchers as wf_module
    from data_fetchers import (
        BiometricData,
        BodyComposition,
        FetchResult,
        SourceStatus,
        _classify_error,
        fetch_withings_history,
        retry_fetch,
    )
    from engine import (
        analyze_body_composition,
        compute_readiness,
        determine_next_session,
        format_exercise_trends,
        format_session_history,
        format_session_plan,
        build_system_prompt,
        build_user_prompt,
        generate_brief,
    )
    from mailer import format_brief_html, send_brief_smtp, save_brief_fallback
    from workout_store import WorkoutStore

    today = date.today()
    yesterday = today - timedelta(days=1)
    brief_text = None
    html_output = None
    valid_exercises = []
    last_weights = {}

    try:
        # --- Step 1: Sync workouts ---
        print("\n  [1/8] Syncing workouts...")
        store = WorkoutStore()
        result, retries, err = retry_fetch(lambda: wf_module.sync_workouts(store), "Workouts")
        if err:
            workout_result = FetchResult(SourceStatus.FAILED, None, _classify_error(err), None, retries)
            print(f"    Workouts: FAILED ({err})")
        else:
            workout_result = FetchResult(SourceStatus.OK, result, retries_attempted=retries)
            print(f"    Workouts: OK ({result['cached_count']} total, {result['count']} new)")
        store.close()

        # --- Step 2: Fetch Fitbit biometrics ---
        print("  [2/8] Fetching Fitbit biometrics...")
        bio = data_fetchers.fetch_all_biometrics(today)
        if bio.has_any_data:
            fitbit_result = FetchResult(SourceStatus.OK, bio)
            print(f"    Fitbit: OK (HRV={bio.hrv_rmssd}, RHR={bio.resting_hr})")
        else:
            # Try last-known fallback
            store = WorkoutStore()
            last_bio = store.get_last_biometrics()
            store.close()
            if last_bio and (last_bio["hrv_rmssd"] is not None or last_bio["resting_hr"] is not None):
                from datetime import date as date_type
                last_date = date_type.fromisoformat(last_bio["date"])
                days_ago = (today - last_date).days
                stale_bio = BiometricData(
                    date=last_date,
                    hrv_rmssd=last_bio["hrv_rmssd"],
                    resting_hr=last_bio["resting_hr"],
                    sleep_quality_score=last_bio["sleep_quality_score"],
                )
                fitbit_result = FetchResult(
                    SourceStatus.STALE, stale_bio,
                    f"using last available reading from {days_ago} days ago",
                    datetime.combine(last_date, datetime.min.time()), 0,
                )
                bio = stale_bio
                print(f"    Fitbit: STALE (using {days_ago}-day-old data)")
            else:
                fitbit_result = FetchResult(SourceStatus.FAILED, bio, "no data returned")
                print("    Fitbit: FAILED (no data)")

        # --- Step 3: Fetch Withings ---
        print("  [3/8] Fetching Withings body composition...")
        wdata, retries, err = retry_fetch(
            lambda: data_fetchers.fetch_withings_body_composition(yesterday), "Withings"
        )
        if err or wdata is None:
            body_comp_latest = BodyComposition(date=datetime.now())
            body_comp_history = []
            withings_result = FetchResult(SourceStatus.FAILED, None, _classify_error(err) if err else "unknown", None, retries)
            print(f"    Withings: FAILED ({err})")
        else:
            body_comp_latest = wdata
            if body_comp_latest.has_any_data:
                body_comp_history = fetch_withings_history(days=14, target_date=yesterday)
                withings_result = FetchResult(
                    SourceStatus.STALE if body_comp_latest.is_stale else SourceStatus.OK,
                    body_comp_latest,
                )
                print(f"    Withings: OK (weight={body_comp_latest.weight_kg}kg)")
            else:
                body_comp_history = []
                withings_result = FetchResult(SourceStatus.FAILED, None, "no data returned")
                print("    Withings: FAILED (no data)")

        body_comp_analysis = analyze_body_composition(
            body_comp_history,
            threshold_pct=config.MAX_WEEKLY_WEIGHT_LOSS_PCT,
        )

        # --- All-sources-failed check ---
        all_failed = (
            fitbit_result.status == SourceStatus.FAILED
            and withings_result.status == SourceStatus.FAILED
            and workout_result.status == SourceStatus.FAILED
        )
        if all_failed:
            results.append(CheckResult("All sources check", False, "All sources failed -- cannot generate brief"))
            return _print_results(results, "E2E Happy Path (all sources failed)")

        source_status = {
            "fitbit": fitbit_result,
            "withings": withings_result,
            "workouts": workout_result,
        }

        # --- Step 4: Compute readiness ---
        print("  [4/8] Computing readiness...")
        store = WorkoutStore()
        store.store_biometrics(
            date_str=str(today),
            hrv_rmssd=bio.hrv_rmssd,
            resting_hr=bio.resting_hr,
            sleep_quality_score=getattr(bio, "sleep_quality_score", None),
        )
        hrv_history = store.get_hrv_history(config.HRV_BASELINE_DAYS)
        readiness = compute_readiness(
            bio.hrv_rmssd, hrv_history,
            sleep_hours=getattr(bio, "sleep_hours", None),
            sleep_efficiency=getattr(bio, "sleep_efficiency", None),
        )
        print(f"    Readiness: {readiness.status.value.upper()} -- {readiness.reasoning}")

        # --- Step 5: Determine session ---
        print("  [5/8] Determining session plan...")
        if workout_result.status == SourceStatus.FAILED:
            next_session = None
            days_since_last = None
            last_weights = {}
            valid_exercises = []
            exercise_trends_text = None
            sessions_history = "Workout data unavailable"
            store.close()
        else:
            last_info = store.get_last_session_info()
            last_sessions = store.get_last_sessions(3)
            if last_info:
                days_since_last = (today - last_info["start_date"]).days
                next_session = determine_next_session(
                    last_info.get("session_key"), config.SESSIONS
                )
            else:
                days_since_last = None
                next_session = determine_next_session(None, config.SESSIONS)

            last_weights = {}
            if next_session:
                for ex in next_session["session"]["exercises"]:
                    name = ex["name"]
                    sets_data = store.get_last_exercise_sets(name, n_sessions=1)
                    if sets_data and sets_data[0]["sets"]:
                        exercise_sets = sets_data[0]["sets"]
                        weighted = [s for s in exercise_sets if s.weight_kg is not None]
                        if weighted:
                            best = max(weighted, key=lambda s: s.weight_kg)
                            last_weights[name] = {
                                "weight_lbs": round(best.weight_kg * 2.20462, 1),
                                "reps": best.reps,
                                "sets": len([s for s in exercise_sets if s.set_type == "normal"]) or len(exercise_sets),
                            }
                        else:
                            repped = [s for s in exercise_sets if s.reps]
                            if repped:
                                best_reps = max(s.reps for s in repped)
                                last_weights[name] = {
                                    "weight_lbs": None, "reps": best_reps,
                                    "sets": len(exercise_sets),
                                }

            valid_exercises = [ex["name"] for ex in next_session["session"]["exercises"]] if next_session else []
            exercise_trends_text = format_exercise_trends(valid_exercises, store) if next_session else None
            store.close()
            sessions_history = format_session_history(last_sessions)

            if next_session:
                print(f"    Next: Session {next_session['session_key']} -- {next_session['session']['name']}")
            else:
                print("    No next session determined")

        # --- Step 6: Build prompts ---
        print("  [6/8] Building prompts...")
        bio_dict = bio.to_dict()
        bio_dict["weight_kg"] = body_comp_latest.weight_kg
        bio_dict["fat_pct"] = body_comp_latest.fat_pct
        bio_dict["muscle_kg"] = body_comp_latest.muscle_kg
        if body_comp_analysis.weight_trend.current_avg is not None:
            bio_dict["avg_weight"] = body_comp_analysis.weight_trend.current_avg

        class _BioWithBodyComp:
            pass
        enriched_bio = _BioWithBodyComp()
        for k, v in bio_dict.items():
            setattr(enriched_bio, k, v)

        body_comp_summary = ""
        if body_comp_analysis:
            parts = []
            wt = body_comp_analysis.weight_trend
            if wt.current_avg is not None:
                parts.append(f"Weight: {wt.current_avg}kg avg, {wt.direction} trend")
            ft = body_comp_analysis.fat_trend
            if ft.current_avg is not None:
                parts.append(f"Body fat: {ft.current_avg}% avg, {ft.direction} trend")
            mt = body_comp_analysis.muscle_trend
            if mt.current_avg is not None:
                parts.append(f"Muscle: {mt.current_avg}kg avg, {mt.direction} trend")
            if body_comp_analysis.alerts:
                parts.extend(a.message for a in body_comp_analysis.alerts)
            body_comp_summary = "\n".join(parts) if parts else "No body composition data available"
        else:
            body_comp_summary = "No body composition data available"

        session_plan_text = format_session_plan(
            next_session, readiness_status=readiness.status.value, last_weights=last_weights
        )
        system_prompt = build_system_prompt(readiness_status=readiness.status.value)
        user_prompt = build_user_prompt(
            bio=enriched_bio, readiness=readiness,
            sessions_history=sessions_history, prs=config.PRS,
            next_session=next_session, days_since_last=days_since_last,
            last_weights=last_weights, exercise_trends=exercise_trends_text,
            body_comp_measured_date=yesterday,
            body_comp_analysis=body_comp_analysis,
            session_exercises=valid_exercises,
            source_status=source_status,
        )

        # --- Step 7: Generate brief ---
        print("  [7/8] Generating brief (Claude API call)...")
        brief_result = generate_brief(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            valid_exercises=valid_exercises,
            engine_targets=last_weights,
            readiness=readiness,
            session_plan_text=session_plan_text,
            body_comp_summary=body_comp_summary,
        )
        brief_text = brief_result.text
        print(f"    Source: {brief_result.source}")

        # --- Step 8: Format HTML ---
        print("  [8/8] Formatting HTML email...")
        html_output = format_brief_html(
            brief_text, readiness,
            bio=enriched_bio,
            body_comp=body_comp_analysis,
            source_status=source_status,
        )

        # --- Save output ---
        _save_output("e2e_happy", brief_text, html_output)

        # --- Send or save ---
        if live:
            today_label = today.strftime("%A, %B %-d")
            subject = f"[E2E TEST] Morning Brief -- {today_label}"
            ok = send_brief_smtp(subject=subject, html_body=html_output, plain_text=brief_text, to=config.EMAIL_ADDRESS)
            if ok:
                print("    Email sent successfully")
            else:
                print("    Email send FAILED -- saving fallback")
                save_brief_fallback(brief_text, html_output)

    except Exception as e:
        results.append(CheckResult("Pipeline execution", False, f"Crashed: {e}"))
        import traceback
        traceback.print_exc()
        return _print_results(results, "E2E Happy Path")

    # -----------------------------------------------------------------------
    # Validation checks
    # -----------------------------------------------------------------------

    # Check a: Brief text is non-empty
    results.append(CheckResult(
        "Brief text non-empty",
        brief_text is not None and len(brief_text.strip()) > 0,
        f"{len(brief_text)} chars" if brief_text else "empty",
    ))

    # Check b: All 4 sections present (case-insensitive)
    section_checks = {
        "readiness": r"readiness",
        "session": r"session|workout",
        "recomp": r"recomp",
        "coaching": r"coaching",
    }
    if brief_text:
        for section_name, pattern in section_checks.items():
            found = bool(re.search(pattern, brief_text, re.IGNORECASE))
            results.append(CheckResult(
                f"Section present: {section_name}",
                found,
                "found" if found else "NOT FOUND in brief text",
            ))
    else:
        for section_name in section_checks:
            results.append(CheckResult(f"Section present: {section_name}", False, "no brief text"))

    # Check c: No hallucinated exercises
    if brief_text and valid_exercises:
        from engine import detect_hallucinated_exercises
        hallucinated = detect_hallucinated_exercises(brief_text, valid_exercises)
        results.append(CheckResult(
            "No hallucinated exercises",
            len(hallucinated) == 0,
            f"hallucinated: {hallucinated}" if hallucinated else f"all exercises match config ({len(valid_exercises)} checked)",
        ))
    else:
        results.append(CheckResult(
            "No hallucinated exercises",
            True,
            "skipped (no exercises to check)" if not valid_exercises else "skipped (no brief text)",
        ))

    # Check d: HTML output valid
    results.append(CheckResult(
        "HTML output valid",
        html_output is not None and len(html_output) > 100 and "<html" in html_output.lower(),
        f"{len(html_output)} chars" if html_output else "empty",
    ))

    # Check e: Weight target validation
    if brief_text and valid_exercises and last_weights:
        weight_check_details = []
        exercises_checked = 0
        exercises_matched = 0

        for ex_name, prev in last_weights.items():
            w_lbs = prev.get("weight_lbs")
            if w_lbs is None:
                continue

            # The engine target is the weight from _per_exercise_advice in the prompt
            # We check if the brief mentions a weight for this exercise within +/- 5 lbs
            # Find any number near the exercise name in the brief
            ex_pattern = re.escape(ex_name)
            # Look for the exercise name followed by weight-like numbers
            exercise_section = ""
            match = re.search(
                rf"{ex_pattern}[^#]*?(\d+(?:\.\d+)?)\s*(?:lb|lbs|pound)",
                brief_text,
                re.IGNORECASE | re.DOTALL,
            )
            if match:
                brief_weight = float(match.group(1))
                tolerance = 5.0  # +/- 5 lbs
                in_range = abs(brief_weight - w_lbs) <= tolerance
                exercises_checked += 1
                if in_range:
                    exercises_matched += 1
                    weight_check_details.append(f"{ex_name}: OK (engine={w_lbs}lb, brief={brief_weight}lb)")
                else:
                    weight_check_details.append(
                        f"{ex_name}: MISMATCH (engine={w_lbs}lb, brief={brief_weight}lb, diff={abs(brief_weight - w_lbs):.1f}lb)"
                    )
            else:
                weight_check_details.append(f"{ex_name}: no weight found in brief")

        if exercises_checked > 0:
            detail = f"{exercises_matched}/{exercises_checked} matched; " + "; ".join(weight_check_details[:3])
            if len(weight_check_details) > 3:
                detail += f" ... ({len(weight_check_details) - 3} more)"
            results.append(CheckResult(
                "Weight targets match engine",
                exercises_matched >= exercises_checked * 0.5,  # >50% must match
                detail,
                warning=True,  # warning-level, not hard fail
            ))
        else:
            results.append(CheckResult(
                "Weight targets match engine",
                True,
                "no weighted exercises to check",
                warning=True,
            ))
    else:
        results.append(CheckResult(
            "Weight targets match engine",
            True,
            "skipped (no last_weights data)",
            warning=True,
        ))

    return _print_results(results, "E2E Happy Path" + (" (live)" if live else " (dry-run)"))


# ---------------------------------------------------------------------------
# Degradation tests
# ---------------------------------------------------------------------------

def run_degradation_test(source: str) -> bool:
    """Simulate a data source failure and validate degraded pipeline output.

    Args:
        source: One of "fitbit", "withings", "workouts", "all".

    Returns:
        True if all checks pass.
    """
    results: list[CheckResult] = []

    # Check credentials
    missing = _check_credentials()
    if missing:
        print(f"\n  Skipping degradation test -- missing credentials: {', '.join(missing)}")
        return False

    import config
    import data_fetchers
    import workout_fetchers as wf_module
    import mailer as mailer_module
    from data_fetchers import (
        BiometricData,
        BodyComposition,
        FetchResult,
        SourceStatus,
        _classify_error,
        fetch_withings_history,
        retry_fetch,
    )
    from engine import (
        analyze_body_composition,
        compute_readiness,
        determine_next_session,
        format_exercise_trends,
        format_session_history,
        format_session_plan,
        build_system_prompt,
        build_user_prompt,
        generate_brief,
    )
    from mailer import format_brief_html, save_brief_fallback
    from workout_store import WorkoutStore

    today = date.today()
    yesterday = today - timedelta(days=1)

    # Build mock patches based on source
    patches = []
    if source in ("fitbit", "all"):
        patches.append(mock.patch(
            "data_fetchers.fetch_all_biometrics",
            side_effect=ConnectionError("Simulated Fitbit failure"),
        ))
    if source in ("withings", "all"):
        patches.append(mock.patch(
            "data_fetchers.fetch_withings_body_composition",
            side_effect=ConnectionError("Simulated Withings failure"),
        ))
    if source in ("workouts", "all"):
        patches.append(mock.patch(
            "workout_fetchers.sync_workouts",
            side_effect=ConnectionError("Simulated workout sync failure"),
        ))
    # For "all" failures, also prevent SQLite fallback for biometrics
    if source == "all":
        patches.append(mock.patch.object(
            WorkoutStore, "get_last_biometrics", return_value=None,
        ))
    # Patch time.sleep to avoid retry delays
    patches.append(mock.patch("time.sleep", return_value=None))

    print(f"\n  Simulating {source.upper()} failure...")

    brief_text = None
    html_output = None
    all_failed_called = False
    all_failed_mock = None

    # Start all patches
    mocks = [p.start() for p in patches]

    # If testing "all", also mock send_all_failed_email to verify it's called
    if source == "all":
        all_failed_patcher = mock.patch("mailer.send_all_failed_email", return_value=True)
        all_failed_mock = all_failed_patcher.start()

    try:
        # --- Step 1: Sync workouts ---
        print("  [1/8] Syncing workouts...")
        store = WorkoutStore()
        result_data, retries, err = retry_fetch(lambda: wf_module.sync_workouts(store), "Workouts")
        if err:
            workout_result = FetchResult(SourceStatus.FAILED, None, _classify_error(err), None, retries)
            print(f"    Workouts: FAILED ({type(err).__name__})")
        else:
            workout_result = FetchResult(SourceStatus.OK, result_data, retries_attempted=retries)
            print(f"    Workouts: OK")
        store.close()

        # --- Step 2: Fetch Fitbit ---
        print("  [2/8] Fetching Fitbit biometrics...")
        try:
            bio = data_fetchers.fetch_all_biometrics(today)
        except ConnectionError:
            bio = BiometricData(date=today)

        if bio.has_any_data:
            fitbit_result = FetchResult(SourceStatus.OK, bio)
            print("    Fitbit: OK")
        else:
            # Check for last-known fallback
            store = WorkoutStore()
            last_bio = store.get_last_biometrics()
            store.close()
            if last_bio and (last_bio["hrv_rmssd"] is not None or last_bio["resting_hr"] is not None):
                from datetime import date as date_type
                last_date = date_type.fromisoformat(last_bio["date"])
                days_ago = (today - last_date).days
                stale_bio = BiometricData(
                    date=last_date,
                    hrv_rmssd=last_bio["hrv_rmssd"],
                    resting_hr=last_bio["resting_hr"],
                    sleep_quality_score=last_bio["sleep_quality_score"],
                )
                fitbit_result = FetchResult(
                    SourceStatus.STALE, stale_bio,
                    f"using last available reading from {days_ago} days ago",
                )
                bio = stale_bio
                print(f"    Fitbit: STALE (last-known from {days_ago} days ago)")
            else:
                fitbit_result = FetchResult(SourceStatus.FAILED, bio, "no data returned -- simulated failure")
                print("    Fitbit: FAILED (simulated)")

        # --- Step 3: Fetch Withings ---
        print("  [3/8] Fetching Withings body composition...")
        wdata, retries, err = retry_fetch(
            lambda: data_fetchers.fetch_withings_body_composition(yesterday), "Withings"
        )
        if err or wdata is None:
            body_comp_latest = BodyComposition(date=datetime.now())
            body_comp_history = []
            withings_result = FetchResult(SourceStatus.FAILED, None, _classify_error(err) if err else "unknown", None, retries)
            print(f"    Withings: FAILED ({type(err).__name__ if err else 'no data'})")
        else:
            body_comp_latest = wdata
            if body_comp_latest.has_any_data:
                body_comp_history = fetch_withings_history(days=14, target_date=yesterday)
                withings_result = FetchResult(
                    SourceStatus.STALE if body_comp_latest.is_stale else SourceStatus.OK,
                    body_comp_latest,
                )
                print(f"    Withings: OK")
            else:
                body_comp_history = []
                withings_result = FetchResult(SourceStatus.FAILED, None, "no data returned")
                print("    Withings: FAILED (no data)")

        body_comp_analysis = analyze_body_composition(
            body_comp_history,
            threshold_pct=config.MAX_WEEKLY_WEIGHT_LOSS_PCT,
        )

        source_status = {
            "fitbit": fitbit_result,
            "withings": withings_result,
            "workouts": workout_result,
        }

        # --- All-sources-failed check ---
        all_failed_check = (
            fitbit_result.status == SourceStatus.FAILED
            and withings_result.status == SourceStatus.FAILED
            and workout_result.status == SourceStatus.FAILED
        )

        if all_failed_check:
            print("  [ALL FAILED] Triggering error-only email path...")
            mailer_module.send_all_failed_email(
                errors={
                    "Fitbit": fitbit_result.error_hint,
                    "Withings": withings_result.error_hint,
                    "Workouts": workout_result.error_hint,
                },
                to=config.EMAIL_ADDRESS,
            )
            all_failed_called = True
        else:
            # --- Steps 4-8: Continue pipeline with degraded data ---
            print("  [4/8] Computing readiness...")
            store = WorkoutStore()
            store.store_biometrics(
                date_str=str(today),
                hrv_rmssd=bio.hrv_rmssd,
                resting_hr=bio.resting_hr,
                sleep_quality_score=getattr(bio, "sleep_quality_score", None),
            )
            hrv_history = store.get_hrv_history(config.HRV_BASELINE_DAYS)
            readiness = compute_readiness(
                bio.hrv_rmssd, hrv_history,
                sleep_hours=getattr(bio, "sleep_hours", None),
                sleep_efficiency=getattr(bio, "sleep_efficiency", None),
            )
            print(f"    Readiness: {readiness.status.value.upper()}")

            # --- Step 5: Session ---
            print("  [5/8] Determining session plan...")
            if workout_result.status == SourceStatus.FAILED:
                next_session = None
                days_since_last = None
                last_weights = {}
                valid_exercises = []
                exercise_trends_text = None
                sessions_history = "Workout data unavailable"
                store.close()
            else:
                last_info = store.get_last_session_info()
                last_sessions = store.get_last_sessions(3)
                if last_info:
                    days_since_last = (today - last_info["start_date"]).days
                    next_session = determine_next_session(
                        last_info.get("session_key"), config.SESSIONS
                    )
                else:
                    days_since_last = None
                    next_session = determine_next_session(None, config.SESSIONS)

                last_weights = {}
                if next_session:
                    for ex in next_session["session"]["exercises"]:
                        name = ex["name"]
                        sets_data = store.get_last_exercise_sets(name, n_sessions=1)
                        if sets_data and sets_data[0]["sets"]:
                            exercise_sets = sets_data[0]["sets"]
                            weighted = [s for s in exercise_sets if s.weight_kg is not None]
                            if weighted:
                                best = max(weighted, key=lambda s: s.weight_kg)
                                last_weights[name] = {
                                    "weight_lbs": round(best.weight_kg * 2.20462, 1),
                                    "reps": best.reps,
                                    "sets": len([s for s in exercise_sets if s.set_type == "normal"]) or len(exercise_sets),
                                }

                valid_exercises = [ex["name"] for ex in next_session["session"]["exercises"]] if next_session else []
                exercise_trends_text = format_exercise_trends(valid_exercises, store) if next_session else None
                store.close()
                sessions_history = format_session_history(last_sessions)

            # --- Step 6: Build prompts ---
            print("  [6/8] Building prompts...")
            bio_dict = bio.to_dict()
            bio_dict["weight_kg"] = body_comp_latest.weight_kg
            bio_dict["fat_pct"] = body_comp_latest.fat_pct
            bio_dict["muscle_kg"] = body_comp_latest.muscle_kg
            if body_comp_analysis.weight_trend.current_avg is not None:
                bio_dict["avg_weight"] = body_comp_analysis.weight_trend.current_avg

            class _BioWithBodyComp:
                pass
            enriched_bio = _BioWithBodyComp()
            for k, v in bio_dict.items():
                setattr(enriched_bio, k, v)

            body_comp_summary = ""
            parts = []
            wt = body_comp_analysis.weight_trend
            if wt.current_avg is not None:
                parts.append(f"Weight: {wt.current_avg}kg avg, {wt.direction} trend")
            ft = body_comp_analysis.fat_trend
            if ft.current_avg is not None:
                parts.append(f"Body fat: {ft.current_avg}% avg, {ft.direction} trend")
            mt = body_comp_analysis.muscle_trend
            if mt.current_avg is not None:
                parts.append(f"Muscle: {mt.current_avg}kg avg, {mt.direction} trend")
            if body_comp_analysis.alerts:
                parts.extend(a.message for a in body_comp_analysis.alerts)
            body_comp_summary = "\n".join(parts) if parts else "No body composition data available"

            session_plan_text = format_session_plan(
                next_session, readiness_status=readiness.status.value, last_weights=last_weights
            )
            system_prompt = build_system_prompt(readiness_status=readiness.status.value)
            user_prompt = build_user_prompt(
                bio=enriched_bio, readiness=readiness,
                sessions_history=sessions_history, prs=config.PRS,
                next_session=next_session, days_since_last=days_since_last,
                last_weights=last_weights, exercise_trends=exercise_trends_text,
                body_comp_measured_date=yesterday,
                body_comp_analysis=body_comp_analysis,
                session_exercises=valid_exercises,
                source_status=source_status,
            )

            # --- Step 7: Generate brief ---
            print("  [7/8] Generating brief (Claude API call)...")
            brief_result = generate_brief(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                valid_exercises=valid_exercises,
                engine_targets=last_weights,
                readiness=readiness,
                session_plan_text=session_plan_text,
                body_comp_summary=body_comp_summary,
            )
            brief_text = brief_result.text
            print(f"    Source: {brief_result.source}")

            # --- Step 8: Format HTML ---
            print("  [8/8] Formatting HTML email...")
            html_output = format_brief_html(
                brief_text, readiness,
                bio=enriched_bio,
                body_comp=body_comp_analysis,
                source_status=source_status,
            )

            _save_output(f"degrade_{source}", brief_text, html_output)

    except Exception as e:
        results.append(CheckResult("Pipeline execution", False, f"Crashed: {e}"))
        import traceback
        traceback.print_exc()
    finally:
        # Stop all patches
        for p in patches:
            p.stop()
        if source == "all" and all_failed_mock is not None:
            all_failed_patcher.stop()

    # -----------------------------------------------------------------------
    # Validate degraded output
    # -----------------------------------------------------------------------

    if source == "all":
        # All-failed: verify error email path was triggered
        results.append(CheckResult(
            "All-sources-failed detected",
            all_failed_check,
            "correctly identified all sources failed",
        ))
        results.append(CheckResult(
            "Error email triggered",
            all_failed_mock is not None and all_failed_mock.called,
            "send_all_failed_email() was called" if (all_failed_mock and all_failed_mock.called) else "NOT called",
        ))
        results.append(CheckResult(
            "No brief generated",
            brief_text is None,
            "correctly skipped brief generation" if brief_text is None else f"unexpected brief: {len(brief_text)} chars",
        ))
        return _print_results(results, f"Degradation Test: {source.upper()}")

    # Individual failure: pipeline should still produce output
    results.append(CheckResult(
        "Pipeline completed",
        brief_text is not None and len(brief_text.strip()) > 0,
        f"{len(brief_text)} chars" if brief_text else "no brief produced",
    ))

    results.append(CheckResult(
        "HTML saved",
        html_output is not None and len(html_output) > 100,
        f"{len(html_output)} chars" if html_output else "no HTML",
    ))

    # Source-specific checks
    if source == "fitbit":
        # Readiness should show yellow/unavailable or last-known with stale label
        if brief_text:
            has_degradation_hint = any(
                kw in brief_text.lower()
                for kw in ["yellow", "unavailable", "defaulting", "baseline", "no hrv", "last available"]
            )
            results.append(CheckResult(
                "Fitbit degradation notice",
                has_degradation_hint,
                "readiness section shows degraded state" if has_degradation_hint else "no degradation notice found",
            ))
        # Check HTML for degradation notice
        if html_output:
            has_html_notice = any(
                kw in html_output.lower()
                for kw in ["degradation", "unavailable", "stale", "last available", "failed"]
            )
            results.append(CheckResult(
                "HTML degradation notice",
                has_html_notice,
                "HTML contains degradation notice" if has_html_notice else "no degradation notice in HTML",
            ))

    elif source == "withings":
        if brief_text:
            has_notice = any(
                kw in brief_text.lower()
                for kw in ["unavailable", "no body", "no weight", "no composition", "limited"]
            )
            results.append(CheckResult(
                "Withings degradation in brief",
                has_notice,
                "body recomp section shows unavailable data" if has_notice else "no degradation notice found (may still be ok if stale data used)",
                warning=True,
            ))
        if html_output:
            has_html_notice = any(
                kw in html_output.lower()
                for kw in ["degradation", "unavailable", "failed", "stale"]
            )
            results.append(CheckResult(
                "HTML degradation notice",
                has_html_notice,
                "HTML contains degradation notice" if has_html_notice else "no degradation notice in HTML",
            ))

    elif source == "workouts":
        if brief_text:
            has_notice = any(
                kw in brief_text.lower()
                for kw in ["rest", "unavailable", "no workout", "recovery", "active recovery"]
            )
            results.append(CheckResult(
                "Workout degradation in brief",
                has_notice,
                "session section shows rest/unavailable" if has_notice else "no workout degradation notice found",
            ))
        if html_output:
            has_html_notice = any(
                kw in html_output.lower()
                for kw in ["degradation", "unavailable", "failed", "rest"]
            )
            results.append(CheckResult(
                "HTML degradation notice",
                has_html_notice,
                "HTML contains degradation notice" if has_html_notice else "no degradation notice in HTML",
            ))

    return _print_results(results, f"Degradation Test: {source.upper()}")


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="E2E pipeline tests")
    parser.add_argument("--live", action="store_true", help="Send real email (default: dry-run)")
    parser.add_argument(
        "--degrade",
        choices=["fitbit", "withings", "workouts", "all"],
        help="Simulate source failure",
    )
    args = parser.parse_args()

    if args.degrade:
        ok = run_degradation_test(args.degrade)
    else:
        ok = run_e2e(live=args.live)

    sys.exit(0 if ok else 1)
