"""Fitness Morning Brief — daily automated training recommendation pipeline."""

import argparse
import logging
import signal
import time
from contextlib import contextmanager
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path


# ---------------------------------------------------------------------------
# SEC-13: Global pipeline timeout (prevents zombie processes under cron/launchd)
# ---------------------------------------------------------------------------

class PipelineTimeoutError(Exception):
    """Raised when the pipeline exceeds the global timeout."""


def _timeout_handler(signum, frame):
    raise PipelineTimeoutError("Pipeline exceeded 180-second global timeout")


def setup_logging(log_dir: str = "logs", retention_days: int = 30) -> logging.Logger:
    """Configure daily-rotating file + console logging.

    Args:
        log_dir: Directory for log files (created if missing).
        retention_days: Number of daily log files to keep.

    Returns:
        Configured logger for the fitness_brief namespace.
    """
    Path(log_dir).mkdir(exist_ok=True)
    logger = logging.getLogger("fitness_brief")
    logger.setLevel(logging.DEBUG)

    # Avoid duplicate handlers on re-import
    if logger.handlers:
        return logger

    fmt = "%(asctime)s | %(levelname)-7s | %(message)s"

    # File handler — daily rotation, DEBUG level
    fh = TimedRotatingFileHandler(
        filename=str(Path(log_dir) / "pipeline.log"),
        when="midnight",
        interval=1,
        backupCount=retention_days,
        encoding="utf-8",
    )
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter(fmt, datefmt="%Y-%m-%d %H:%M:%S"))
    logger.addHandler(fh)

    # Console handler — INFO level
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(logging.Formatter(fmt, datefmt="%H:%M:%S"))
    logger.addHandler(ch)

    return logger


@contextmanager
def log_step(logger: logging.Logger, step_name: str):
    """Context manager that logs step start, duration, and success/failure."""
    logger.info("[START] %s", step_name)
    start = time.monotonic()
    try:
        yield
        elapsed = time.monotonic() - start
        logger.info("[  OK ] %s (%.1fs)", step_name, elapsed)
    except Exception as e:
        elapsed = time.monotonic() - start
        logger.error("[FAIL ] %s (%.1fs): %s", step_name, elapsed, e)
        raise


def _get_ramp_cap(ramp_week: int) -> int:
    """Look up the weekly cardio session cap for a given ramp week.

    If ramp_week exceeds all entries in the ramp schedule, returns post_ramp_max_cap.
    """
    import config as _cfg
    cc = _cfg.CARDIO_CONFIG
    for entry in cc["ramp_schedule"]:
        if ramp_week in entry["weeks"]:
            return entry["cap"]
    return cc["post_ramp_max_cap"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Fitness Morning Brief pipeline")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Load config and print state, no API calls",
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch and print biometric data from Fitbit",
    )
    parser.add_argument(
        "--brief",
        action="store_true",
        help="Run full pipeline: fetch data, score readiness, call Claude, print brief",
    )
    parser.add_argument(
        "--email",
        action="store_true",
        help="When combined with --brief, send the brief as a formatted HTML email",
    )
    parser.add_argument(
        "--sync-workouts",
        action="store_true",
        help="Sync workout data (Hevy -> Strong CSV -> cached) and print summary",
    )
    args = parser.parse_args()

    # Importing config triggers .env and config.yaml loading + validation
    import config

    # Initialize logging
    logger = setup_logging(config.LOG_DIR, config.LOG_RETENTION_DAYS)
    logger.info("=== Fitness Morning Brief Pipeline ===")

    # Print loaded configuration summary
    profile = config.USER_PROFILE
    logger.info(
        "Profile: %syo %s, %scm, %s lifter | Goal: %s | %d days/week",
        profile.get("age"), profile.get("gender"),
        profile.get("height_cm"), profile.get("training_experience"),
        config.GOAL, config.TRAINING_DAYS_PER_WEEK,
    )

    if args.brief:
        from datetime import date, datetime, timedelta
        from data_fetchers import (
            BiometricData,
            BodyComposition,
            FetchResult,
            NutritionData,
            SourceStatus,
            _classify_error,
            fetch_activity_log,
            fetch_all_biometrics,
            fetch_nutrition,
            get_fitbit_client,
            fetch_withings_body_composition,
            fetch_withings_history,
            retry_fetch,
        )
        from engine import (
            CardioRecommendation,
            MacroTargets,
            analyze_body_composition,
            compute_cardio_plan,
            compute_macro_targets,
            compute_nutrition_averages,
            compute_readiness,
            compute_zone2_hr,
            determine_today_plan,
            format_exercise_trends,
            format_session_history,
            format_session_plan,
            build_system_prompt,
            build_user_prompt,
            generate_brief,
        )
        from mailer import (
            format_brief_html,
            send_brief_smtp,
            send_error_alert,
            save_brief_fallback,
            send_all_failed_email,
        )
        from workout_store import WorkoutStore
        from workout_fetchers import sync_workouts

        # SEC-13: Global pipeline timeout (180s) prevents zombie processes
        old_handler = signal.signal(signal.SIGALRM, _timeout_handler)
        signal.alarm(180)

        current_step = "initialization"
        try:
            today = date.today()
            yesterday = today - timedelta(days=1)

            # --- Step 1: Fetch Fitbit biometrics (always, even rest days) ---
            current_step = "fetch Fitbit biometrics"
            with log_step(logger, "Fetch Fitbit biometrics"):
                bio = fetch_all_biometrics(today)
                if bio.has_any_data:
                    fitbit_result = FetchResult(SourceStatus.OK, bio)
                else:
                    # Fitbit failed -- retrieve last-known values from SQLite store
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
                            SourceStatus.STALE,
                            stale_bio,
                            f"using last available reading from {days_ago} day{'s' if days_ago != 1 else ''} ago",
                            datetime.combine(last_date, datetime.min.time()),
                            0,
                        )
                        bio = stale_bio
                        logger.info("Fitbit: using last-known biometrics from %s (%d days ago)", last_bio["date"], days_ago)
                    else:
                        fitbit_result = FetchResult(SourceStatus.FAILED, bio, "no data returned -- check Fitbit authorization")
                        logger.warning("Fitbit: FAILED, no last-known values available")

            # --- Step 2: Fetch Withings body composition (always, even rest days) ---
            current_step = "fetch Withings body composition"
            with log_step(logger, "Fetch Withings body composition"):
                # Try today first (user may weigh in before 7 AM), fall back to yesterday
                wdata, retries, err = retry_fetch(
                    lambda: fetch_withings_body_composition(today), "Withings"
                )
                # If today returned stale/fallback data, try yesterday explicitly
                if not err and wdata and wdata.is_stale:
                    wdata_y, _, err_y = retry_fetch(
                        lambda: fetch_withings_body_composition(yesterday), "Withings"
                    )
                    if not err_y and wdata_y and wdata_y.has_any_data and not wdata_y.is_stale:
                        wdata = wdata_y
                if err or wdata is None:
                    body_comp_latest = BodyComposition(date=datetime.now())
                    body_comp_history = []
                    withings_result = FetchResult(SourceStatus.FAILED, None, _classify_error(err) if err else "unknown error", None, retries)
                else:
                    body_comp_latest = wdata
                    if body_comp_latest.has_any_data:
                        # Also fetch history for trend analysis
                        body_comp_history = fetch_withings_history(days=14, target_date=today)
                        is_stale = body_comp_latest.is_stale
                        withings_result = FetchResult(
                            SourceStatus.STALE if is_stale else SourceStatus.OK,
                            body_comp_latest,
                            "using last available reading" if is_stale else "",
                            body_comp_latest.date if isinstance(body_comp_latest.date, datetime) else datetime.combine(body_comp_latest.date, datetime.min.time()),
                            retries,
                        )
                    else:
                        body_comp_history = []
                        withings_result = FetchResult(SourceStatus.FAILED, None, "no data returned")

                body_comp_analysis = analyze_body_composition(
                    body_comp_history,
                    threshold_pct=config.MAX_WEEKLY_WEIGHT_LOSS_PCT,
                )
                if body_comp_latest.weight_kg is not None:
                    weight_lbs = round(body_comp_latest.weight_kg * 2.20462, 1)
                    logger.info("Weight: %skg (%slb)", body_comp_latest.weight_kg, weight_lbs)
                else:
                    logger.info("No Withings data available")

            # --- Step 2b: Fetch nutrition (yesterday's macros from Fitbit) ---
            current_step = "fetch nutrition"
            nutrition_data = None
            with log_step(logger, "Fetch nutrition"):
                try:
                    fitbit_client = get_fitbit_client()
                    nutrition_data = fetch_nutrition(fitbit_client, yesterday)
                    if nutrition_data.has_data:
                        store = WorkoutStore()
                        store.store_nutrition(
                            date_str=str(yesterday),
                            calories=nutrition_data.calories,
                            protein_g=nutrition_data.protein_g,
                            carbs_g=nutrition_data.carbs_g,
                            fat_g=nutrition_data.fat_g,
                        )
                        store.close()
                        logger.info(
                            "Nutrition: %d cal | P %.0fg | C %.0fg | F %.0fg",
                            nutrition_data.calories, nutrition_data.protein_g,
                            nutrition_data.carbs_g, nutrition_data.fat_g,
                        )
                    else:
                        logger.info("Nutrition: no data for %s", yesterday)
                except Exception as e:
                    logger.warning("Nutrition fetch error (non-fatal): %s", e)
                    nutrition_data = NutritionData(date=yesterday)

            # --- Step 3: Sync workouts (must run before session plan) ---
            current_step = "sync workouts"
            with log_step(logger, "Sync workouts"):
                store = WorkoutStore()
                result, retries, err = retry_fetch(
                    lambda: sync_workouts(store), "Workouts"
                )
                if err:
                    workout_result = FetchResult(SourceStatus.FAILED, None, _classify_error(err), None, retries)
                    logger.warning("Workouts: FAILED after %d retries: %s", retries, err)
                else:
                    workout_result = FetchResult(SourceStatus.OK, result, retries_attempted=retries)
                    logger.info(
                        "Workouts: %d total (%s, %d new)",
                        result["cached_count"], result["source"], result["count"],
                    )
                store.close()

            # --- Step 4: Compute readiness ---
            current_step = "compute readiness"
            with log_step(logger, "Compute readiness"):
                store = WorkoutStore()
                store.store_biometrics(
                    date_str=str(today),
                    hrv_rmssd=bio.hrv_rmssd,
                    resting_hr=bio.resting_hr,
                    sleep_quality_score=getattr(bio, "sleep_quality_score", None),
                )
                hrv_history = store.get_hrv_history(config.HRV_BASELINE_DAYS)
                if len(hrv_history) < config.HRV_BASELINE_DAYS:
                    logger.info(
                        "HRV baseline: building (day %d/%d)",
                        len(hrv_history), config.HRV_BASELINE_DAYS,
                    )
                readiness = compute_readiness(
                    bio.hrv_rmssd, hrv_history,
                    sleep_hours=getattr(bio, "sleep_hours", None),
                    sleep_efficiency=getattr(bio, "sleep_efficiency", None),
                )
                logger.info("Readiness: %s -- %s", readiness.status.value.upper(), readiness.reasoning)

            # --- Step 5: Determine session plan (using persistent SQLite store) ---
            current_step = "determine session plan"
            with log_step(logger, "Determine session plan"):
                last_info = store.get_last_session_info()
                last_sessions = store.get_last_sessions(3)

                # Build exercise history for stall detection (all exercises across all sessions)
                exercise_history = {}
                exercise_last_sets = {}
                for session_key in config.SESSIONS:
                    for ex in config.SESSIONS[session_key]["exercises"]:
                        name = ex["name"]
                        if name not in exercise_history:
                            exercise_history[name] = store.get_exercise_attempt_history(name, n_attempts=3)
                            sets_data = store.get_last_exercise_sets(name, n_sessions=1)
                            if sets_data and sets_data[0]["sets"]:
                                exercise_last_sets[name] = [
                                    {"weight_kg": s.weight_kg, "reps": s.reps}
                                    for s in sets_data[0]["sets"]
                                ]

                if last_info:
                    logger.info("Last workout: %s on %s", last_info["title"], last_info["start_date"])
                    days_since_last = (today - last_info["start_date"]).days
                else:
                    logger.info("No workout history -- starting at session 1")
                    days_since_last = None

                session_plan = determine_today_plan(
                    last_session_title=last_info["title"] if last_info else None,
                    last_session_date=last_info["start_date"] if last_info else None,
                    sessions=config.SESSIONS,
                    readiness_status=readiness.status.value,
                    exercise_history=exercise_history,
                    exercise_last_sets=exercise_last_sets,
                )

                if session_plan.is_rest_day:
                    logger.info("Rest day: %s", session_plan.reasoning)
                else:
                    logger.info(
                        "Workout day: Session %s (%s)",
                        session_plan.session_key, session_plan.session_name,
                    )

                # Build backward-compat structures from SessionPlan
                last_weights = {}
                for t in session_plan.targets:
                    if t.last_weight_lbs is not None:
                        last_weights[t.exercise_name] = {
                            "weight_lbs": t.last_weight_lbs,
                            "reps": t.last_reps,
                            "sets": t.sets,
                        }

                valid_exercises = [t.exercise_name for t in session_plan.targets]

                # Build exercise trend strings for today's session
                exercise_trends_text = None
                if valid_exercises:
                    exercise_trends_text = format_exercise_trends(valid_exercises, store)

                sessions_history = format_session_history(last_sessions)
                store.close()

            # --- All-sources-failed check ---
            all_failed = (
                fitbit_result.status == SourceStatus.FAILED
                and withings_result.status == SourceStatus.FAILED
                and workout_result.status == SourceStatus.FAILED
            )
            if all_failed:
                logger.critical("All data sources failed -- sending error-only email")
                send_all_failed_email(
                    errors={
                        "Fitbit": fitbit_result.error_hint,
                        "Withings": withings_result.error_hint,
                        "Workouts": workout_result.error_hint,
                    },
                    to=config.EMAIL_ADDRESS,
                )
                return

            # Build source_status dict for downstream use
            source_status = {
                "fitbit": fitbit_result,
                "withings": withings_result,
                "workouts": workout_result,
            }

            # --- Step 5b: Compute macro targets and nutrition averages ---
            current_step = "compute macro targets"
            macro_targets = None
            nutrition_averages = None
            with log_step(logger, "Compute macro targets"):
                is_training = not session_plan.is_rest_day
                weight_kg = body_comp_latest.weight_kg

                # Check if yesterday was a training day (for accurate compensation)
                yesterday_was_training = None
                try:
                    store_tmp = WorkoutStore()
                    yesterday_was_training = store_tmp.had_workout_on(yesterday)
                    store_tmp.close()
                    logger.info("Yesterday was %s", "training" if yesterday_was_training else "rest")
                except Exception:
                    pass  # fall back to blended baseline

                macro_targets = compute_macro_targets(
                    weight_kg, is_training, nutrition_data,
                    yesterday_was_training=yesterday_was_training,
                )
                if macro_targets is not None:
                    logger.info(
                        "Macro targets: %d cal | P %dg | C %dg | F %dg (%s)",
                        macro_targets.calories, macro_targets.protein_g,
                        macro_targets.carbs_g, macro_targets.fat_g,
                        "training" if is_training else "rest",
                    )

                # Weekly averages from SQLite
                store = WorkoutStore()
                nutrition_history = store.get_nutrition_history(days=7)
                store.close()
                if nutrition_history:
                    nutrition_averages = compute_nutrition_averages(nutrition_history)
                    if nutrition_averages:
                        logger.info(
                            "Nutrition %d-day avg: %.0f cal | P %.0fg",
                            nutrition_averages["days"],
                            nutrition_averages["avg_calories"],
                            nutrition_averages["avg_protein_g"],
                        )

            # --- Step 5c: Compute cardio plan ---
            current_step = "fetch cardio activities"
            cardio_recommendation = None
            with log_step(logger, "Fetch cardio activities and compute plan"):
                try:
                    fitbit_client = get_fitbit_client()
                    week_start = today - timedelta(days=today.weekday())  # Monday
                    activities = fetch_activity_log(fitbit_client, week_start)

                    store = WorkoutStore()
                    for act in activities:
                        # Extract date from start_time (ISO format) and convert duration_ms to minutes
                        act_date = act.get("start_time", "")[:10] or str(today)
                        dur_min = act.get("duration_ms", 0) // 60000 if act.get("duration_ms") else None
                        store.store_cardio_session(
                            date_str=act_date,
                            activity_name=act["activity_name"],
                            duration_minutes=dur_min,
                            average_hr=act.get("average_hr"),
                        )

                    sessions_count, _ = store.get_cardio_sessions_this_week(today)
                    ramp_state = store.get_ramp_state()
                    ramp_week = ramp_state["ramp_week"] if ramp_state else 1
                    ramp_start = ramp_state["ramp_week_start_date"] if ramp_state else str(week_start)

                    # Initialize ramp state if first run
                    if ramp_state is None:
                        store.update_ramp_state(1, str(week_start))
                        ramp_start = str(week_start)

                    # Ramp-up week advancement at Monday boundary (completion-gated)
                    if ramp_state and str(week_start) != ramp_state["ramp_week_start_date"]:
                        last_week_start = week_start - timedelta(days=7)
                        last_week_count, _ = store.get_cardio_sessions_this_week(
                            last_week_start + timedelta(days=6)
                        )
                        last_ramp_week = ramp_state["ramp_week"]
                        last_cap = _get_ramp_cap(last_ramp_week)
                        if last_week_count >= last_cap:
                            new_ramp_week = last_ramp_week + 1
                            logger.info("Ramp-up: advancing to week %d", new_ramp_week)
                        else:
                            new_ramp_week = last_ramp_week
                            logger.info("Ramp-up: holding at week %d (met %d/%d)", new_ramp_week, last_week_count, last_cap)
                        store.update_ramp_state(new_ramp_week, str(week_start))
                        ramp_week = new_ramp_week

                    readiness_dist = store.get_readiness_distribution(days=7)
                    store.close()

                    cardio_recommendation = compute_cardio_plan(
                        is_rest_day=session_plan.is_rest_day,
                        readiness_status=readiness.status.value,
                        resting_hr=bio.resting_hr,
                        sessions_this_week=sessions_count,
                        ramp_week=ramp_week,
                        ramp_week_start_date=ramp_start,
                        readiness_distribution=readiness_dist,
                    )
                    if cardio_recommendation.should_recommend:
                        logger.info(
                            "Cardio: %s %dmin, HR %d-%d bpm, sessions %d/%d (ramp week %d)",
                            cardio_recommendation.primary_modality,
                            cardio_recommendation.duration_minutes,
                            cardio_recommendation.hr_range[0],
                            cardio_recommendation.hr_range[1],
                            cardio_recommendation.sessions_this_week,
                            cardio_recommendation.weekly_cap,
                            cardio_recommendation.ramp_week,
                        )
                    else:
                        logger.info("Cardio: skipped (%s)", cardio_recommendation.skip_reason or "n/a")
                except Exception as e:
                    logger.warning("Cardio plan error (non-fatal): %s", e)
                    cardio_recommendation = None

            # Check max_tokens warning
            if config.CLAUDE_MAX_TOKENS < 1500:
                logger.warning(
                    "max_tokens is %d (< 1500) -- nutrition coaching may be truncated. "
                    "Consider increasing to 2000 in config.yaml.",
                    config.CLAUDE_MAX_TOKENS,
                )

            # --- Step 6: Build prompts ---
            current_step = "build prompts"
            with log_step(logger, "Build prompts"):
                # Inject body comp into bio for the prompt builder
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

                # Build body comp summary for fallback brief
                body_comp_summary = ""
                if body_comp_analysis:
                    parts = []
                    wt = body_comp_analysis.weight_trend
                    if wt.current_avg is not None:
                        direction_str = wt.direction.value if wt.direction else None
                        if direction_str:
                            parts.append(f"Weight: {wt.current_avg}kg avg, {direction_str} trend")
                        else:
                            parts.append(f"Weight: {wt.current_avg}kg avg — trend data building (need 2+ weeks)")
                    ft = body_comp_analysis.fat_trend
                    if ft.current_avg is not None:
                        ft_dir = ft.direction.value if ft.direction else None
                        if ft_dir:
                            parts.append(f"Body fat: {ft.current_avg}% avg, {ft_dir} trend")
                        else:
                            parts.append(f"Body fat: {ft.current_avg}% avg — trend data building")
                    mt = body_comp_analysis.muscle_trend
                    if mt.current_avg is not None:
                        mt_dir = mt.direction.value if mt.direction else None
                        if mt_dir:
                            parts.append(f"Muscle: {mt.current_avg}kg avg, {mt_dir} trend")
                        else:
                            parts.append(f"Muscle: {mt.current_avg}kg avg — trend data building")
                    if body_comp_analysis.alerts:
                        parts.extend(a.message for a in body_comp_analysis.alerts)
                    body_comp_summary = "\n".join(parts) if parts else "No body composition data available"
                else:
                    body_comp_summary = "No body composition data available"

                # Use SessionPlan for session plan text (new path)
                session_plan_text = format_session_plan(session_plan=session_plan)

                # For rest days, build next_session as None for build_user_prompt
                next_session = None
                if not session_plan.is_rest_day:
                    # Build legacy next_session dict for build_user_prompt compatibility
                    lookup_key = session_plan.session_key
                    # Find matching key in config.SESSIONS (handles int/str)
                    for k in config.SESSIONS:
                        if str(k) == str(lookup_key):
                            next_session = {"session_key": lookup_key, "session": config.SESSIONS[k]}
                            break

                system_prompt = build_system_prompt(readiness_status=readiness.status.value)
                user_prompt = build_user_prompt(
                    bio=enriched_bio,
                    readiness=readiness,
                    sessions_history=sessions_history,
                    prs=config.PRS,
                    next_session=next_session,
                    days_since_last=days_since_last,
                    last_weights=last_weights,
                    exercise_trends=exercise_trends_text,
                    body_comp_measured_date=body_comp_latest.date.date() if hasattr(body_comp_latest.date, 'date') else today,
                    body_comp_analysis=body_comp_analysis,
                    session_exercises=valid_exercises,
                    source_status=source_status,
                    session_plan=session_plan,
                    nutrition_data=nutrition_data,
                    macro_targets=macro_targets,
                    nutrition_averages=nutrition_averages,
                    yesterday_was_training=yesterday_was_training,
                    cardio_recommendation=cardio_recommendation,
                )

            # --- Step 7: Generate brief ---
            current_step = "generate brief (Claude API)"
            with log_step(logger, "Generate brief (Claude API)"):
                result = generate_brief(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    valid_exercises=valid_exercises,
                    engine_targets=last_weights,
                    readiness=readiness,
                    session_plan_text=session_plan_text,
                    body_comp_summary=body_comp_summary,
                )
                brief = result.text
                logger.info("Brief source: %s", result.source)
                if result.validation and result.validation.weight_overrides:
                    logger.info("Weight overrides applied: %d", len(result.validation.weight_overrides))

            # --- Dry-run: print text + save HTML for browser preview ---
            if args.dry_run:
                logger.info("[DRY RUN] Printing brief text and saving HTML preview")
                print("=" * 60)
                print(brief)
                print("=" * 60)

                html = format_brief_html(
                    brief, readiness,
                    bio=enriched_bio,
                    body_comp=body_comp_analysis,
                    source_status=source_status,
                    nutrition_data=nutrition_data,
                    macro_targets=macro_targets,
                    nutrition_averages=nutrition_averages,
                )
                preview_dir = Path(config.LOG_DIR) / "dry_run"
                preview_dir.mkdir(parents=True, exist_ok=True)
                preview_path = preview_dir / f"brief_{today.isoformat()}.html"
                preview_path.write_text(html, encoding="utf-8")
                logger.info("HTML preview saved: %s", preview_path)
                return

            # --- Print brief to console ---
            print("=" * 60)
            print(brief)
            print("=" * 60)

            # --- Step 8: Send email (if --email) ---
            if args.email:
                current_step = "format and send email"
                with log_step(logger, "Format and send email"):
                    html = format_brief_html(
                        brief, readiness,
                        bio=enriched_bio,
                        body_comp=body_comp_analysis,
                        source_status=source_status,
                        nutrition_data=nutrition_data,
                        macro_targets=macro_targets,
                        nutrition_averages=nutrition_averages,
                    )
                    today_label = date.today().strftime("%A, %B %-d")
                    if session_plan.is_rest_day:
                        subject = f"Recovery Day Brief -- {today_label}"
                    else:
                        subject = f"\U0001f3cb\ufe0f Your Morning Training Brief -- {today_label}"
                    ok = send_brief_smtp(
                        subject=subject,
                        html_body=html,
                        plain_text=brief,
                        to=config.EMAIL_ADDRESS,
                    )
                    if ok:
                        logger.info("Email sent to %s", config.EMAIL_ADDRESS)
                    else:
                        logger.warning("SMTP send failed -- saving brief to fallback file")
                        save_brief_fallback(brief, html)

        except Exception as e:
            logger.critical("Pipeline crashed during '%s': %s", current_step, e, exc_info=True)
            try:
                send_error_alert(e, current_step, config.EMAIL_ADDRESS)
                logger.info("Error alert email sent")
            except Exception as alert_err:
                logger.error("Failed to send error alert: %s", alert_err)
        finally:
            signal.alarm(0)  # Cancel alarm
            signal.signal(signal.SIGALRM, old_handler)  # Restore handler
        return

    if args.sync_workouts:
        from workout_fetchers import sync_workouts
        from workout_store import WorkoutStore

        store = WorkoutStore("workout_data.db")
        try:
            result = sync_workouts(store)
            source = result["source"]
            count = result["count"]
            cached = result["cached_count"]

            print(f"\n--- Sync Result ---")
            print(f"Source used: {source}")
            if source == "cached":
                print(f"No live data fetched; using {cached} cached workouts")
            else:
                print(f"Synced {count} workouts from {source}")
            print(f"Total workouts in DB: {cached}")

            if cached > 0:
                sessions = store.get_last_sessions(3)
                if sessions:
                    print(f"\nLast {len(sessions)} sessions:")
                    for s in sessions:
                        ex_names = sorted(set(e.exercise_name for e in s.exercises))
                        print(f"  {s.start_time.date()} | {s.title} | "
                              f"{len(s.exercises)} sets ({len(ex_names)} exercises)")

                prs = store.get_exercise_prs()
                if prs:
                    print(f"\nExercise PRs ({len(prs)}):")
                    for name, pr in sorted(prs.items()):
                        print(f"  {name}: {pr['weight_kg']}kg "
                              f"({pr['weight_lbs']}lbs) x {pr['reps']} reps")

                volume = store.get_weekly_volume()
                if volume:
                    print(f"\nWeekly volume ({len(volume)} exercises):")
                    for name, vol in sorted(volume.items()):
                        vol_lbs = round(vol["volume_kg"] * 2.20462, 1)
                        print(f"  {name}: {vol['volume_kg']:.0f}kg ({vol_lbs}lbs) "
                              f"over {vol['total_sets']} sets")
        finally:
            store.close()
        return

    if args.fetch:
        from datetime import date, timedelta
        from data_fetchers import fetch_all_biometrics

        yesterday = date.today() - timedelta(days=1)
        print(f"\nFetching biometrics for {yesterday}...\n")

        bio = fetch_all_biometrics(yesterday)

        print(f"Date:             {bio.date}")
        print(f"HRV (RMSSD):      {bio.hrv_rmssd} ms" if bio.hrv_rmssd else "HRV (RMSSD):      None")
        print(f"HRV (deep):       {bio.hrv_deep_rmssd} ms" if bio.hrv_deep_rmssd else "HRV (deep):       None")
        print(f"Resting HR:       {bio.resting_hr} bpm" if bio.resting_hr else "Resting HR:       None")
        print(f"Sleep:            {bio.sleep_hours} hours" if bio.sleep_hours else "Sleep:            None")
        print(f"Sleep Efficiency: {bio.sleep_efficiency}" if bio.sleep_efficiency else "Sleep Efficiency: None")
        print(f"Deep Sleep:       {bio.deep_minutes} min" if bio.deep_minutes else "Deep Sleep:       None")
        print(f"REM Sleep:        {bio.rem_minutes} min" if bio.rem_minutes else "REM Sleep:        None")
        print(f"Light Sleep:      {bio.light_minutes} min" if bio.light_minutes else "Light Sleep:      None")
        print(f"Wake:             {bio.wake_minutes} min" if bio.wake_minutes else "Wake:             None")
        print(f"Wake count:       {bio.wake_count}" if bio.wake_count is not None else "Wake count:       None")
        print(f"Steps:            {bio.steps}" if bio.steps else "Steps:            None")

        print()
        print("--- Sleep Biometrics ---")
        print(f"Breathing Rate:   {bio.breathing_rate} breaths/min" if bio.breathing_rate else "Breathing Rate:   None")
        print(f"SpO2 Avg:         {bio.spo2_avg}%" if bio.spo2_avg else "SpO2 Avg:         None")
        print(f"SpO2 Min:         {bio.spo2_min}%" if bio.spo2_min else "SpO2 Min:         None")
        print(f"SpO2 Max:         {bio.spo2_max}%" if bio.spo2_max else "SpO2 Max:         None")
        print(f"Skin Temp Dev:    {bio.skin_temp_deviation}°" if bio.skin_temp_deviation else "Skin Temp Dev:    None")

        print()
        print("--- Heart & Fitness ---")
        print(f"HR Zone Fat Burn: {bio.hr_zone_fat_burn_min} min" if bio.hr_zone_fat_burn_min else "HR Zone Fat Burn: None")
        print(f"HR Zone Cardio:   {bio.hr_zone_cardio_min} min" if bio.hr_zone_cardio_min else "HR Zone Cardio:   None")
        print(f"HR Zone Peak:     {bio.hr_zone_peak_min} min" if bio.hr_zone_peak_min else "HR Zone Peak:     None")
        print(f"Active Zone Min:  {bio.active_zone_minutes}" if bio.active_zone_minutes else "Active Zone Min:  None")
        print(f"VO2 Max:          {bio.vo2_max_low}-{bio.vo2_max_high}" if bio.vo2_max_low else "VO2 Max:          None")

        print()
        print("--- ECG ---")
        if bio.ecg_readings:
            print(f"ECG Readings:     {len(bio.ecg_readings)} reading(s)")
            for r in bio.ecg_readings:
                print(f"  - {r.get('start_time', '?')}: {r.get('classification', '?')} (avg HR: {r.get('avg_hr', '?')})")
        else:
            print("ECG Readings:     None")

        print(f"\nData available: {bio.has_any_data}")
        return

    if args.dry_run:
        print("\n[DRY RUN] Config loaded successfully. Exiting.")
        return


if __name__ == "__main__":
    main()
