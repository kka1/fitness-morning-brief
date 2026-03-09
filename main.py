"""Fitness Morning Brief — daily automated training recommendation pipeline."""

import argparse
import logging
import time
from contextlib import contextmanager
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path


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

    # Print loaded configuration summary
    profile = config.USER_PROFILE
    print("=== Fitness Morning Brief ===\n")
    print(f"Profile: {profile.get('age')}yo {profile.get('gender')}, "
          f"{profile.get('height_cm')}cm, {profile.get('training_experience')} lifter")
    print(f"Goal: {config.GOAL}")
    print(f"Training days/week: {config.TRAINING_DAYS_PER_WEEK}")
    print(f"HRV thresholds: green>{config.HRV_THRESHOLDS['green']}, "
          f"yellow>{config.HRV_THRESHOLDS['yellow_low']}, "
          f"red<{config.HRV_THRESHOLDS['red']}")
    print(f"\nSessions ({len(config.SESSIONS)}):")

    for key, session in config.SESSIONS.items():
        print(f"\n  [{key}] {session['name']} ({len(session['exercises'])} exercises)")
        for ex in session["exercises"]:
            prog = ex.get("progression_lbs")
            if prog is not None:
                prog_str = f"+{prog}lb"
            else:
                prog_str = ex.get("progression", "?")
            print(f"    - {ex['name']}: {ex['sets']}x{ex['rep_range']} ({prog_str})")

    if config.PRS:
        print(f"\nPRs tracked: {len(config.PRS)} exercises")

    if args.brief:
        from datetime import date, timedelta
        from data_fetchers import (
            fetch_all_biometrics,
            fetch_withings_body_composition,
            fetch_withings_history,
        )
        from engine import (
            analyze_body_composition,
            compute_readiness,
            determine_next_session,
            determine_today_plan,
            format_exercise_trends,
            format_session_history,
            format_session_plan,
            build_system_prompt,
            build_user_prompt,
            generate_brief,
        )
        from workout_store import WorkoutStore
        from workout_fetchers import sync_workouts

        today = date.today()
        yesterday = today - timedelta(days=1)

        # Auto-sync workout data before anything else
        print("\nSyncing workout data...")
        store = WorkoutStore()
        sync_result = sync_workouts(store)
        print(f"Workouts: {sync_result['cached_count']} total ({sync_result['source']}, {sync_result['count']} new)")
        store.close()

        # Fitbit logs last night's sleep/HRV under today's date
        print(f"\nFetching biometrics for {today}...")
        bio = fetch_all_biometrics(today)

        # Fetch Withings body composition (use yesterday — scale data posts with a delay)
        print("Fetching Withings body composition...")
        body_comp_latest = fetch_withings_body_composition(yesterday)
        body_comp_history = fetch_withings_history(days=14, target_date=yesterday)
        body_comp_analysis = analyze_body_composition(
            body_comp_history,
            threshold_pct=config.MAX_WEEKLY_WEIGHT_LOSS_PCT,
        )

        if body_comp_latest.weight_kg is not None:
            weight_lbs = round(body_comp_latest.weight_kg * 2.20462, 1)
            print(f"Weight: {body_comp_latest.weight_kg}kg ({weight_lbs}lb)")
            if body_comp_latest.fat_pct is not None:
                print(f"Body fat: {body_comp_latest.fat_pct}%")
            if body_comp_latest.muscle_kg is not None:
                print(f"Muscle mass: {body_comp_latest.muscle_kg}kg")
        else:
            print("No Withings data available")

        # Store today's biometrics and query HRV history from DB
        store = WorkoutStore()  # reopen after sync
        store.store_biometrics(
            date_str=str(today),
            hrv_rmssd=bio.hrv_rmssd,
            resting_hr=bio.resting_hr,
            sleep_quality_score=getattr(bio, 'sleep_quality_score', None),
        )
        hrv_history = store.get_hrv_history(config.HRV_BASELINE_DAYS)
        if len(hrv_history) < config.HRV_BASELINE_DAYS:
            print(f"HRV baseline: building (day {len(hrv_history)}/{config.HRV_BASELINE_DAYS})")

        readiness = compute_readiness(
            bio.hrv_rmssd, hrv_history,
            sleep_hours=getattr(bio, 'sleep_hours', None),
            sleep_efficiency=getattr(bio, 'sleep_efficiency', None),
        )
        print(f"Readiness: {readiness.status.value.upper()} — {readiness.reasoning}")

        # Determine next session and get workout history from DB
        last_info = store.get_last_session_info()
        last_sessions = store.get_last_sessions(3)
        if last_info:
            print(f"Last workout: {last_info['title']} on {last_info['start_date']}")
            days_since_last = (today - last_info['start_date']).days
            next_session = determine_next_session(
                last_info.get("session_key"), config.SESSIONS
            )
        else:
            print("No workout history — starting at session 1")
            days_since_last = None
            next_session = determine_next_session(None, config.SESSIONS)

        # Look up last-used weights for each exercise in today's plan
        # Returns {name: {"weight_lbs": float|None, "reps": int|None, "sets": int}}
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
                                "weight_lbs": None,
                                "reps": best_reps,
                                "sets": len(exercise_sets),
                            }

        # Build valid exercises list for hallucination detection
        valid_exercises = []
        if next_session:
            valid_exercises = [ex["name"] for ex in next_session["session"]["exercises"]]

        # Build exercise trend strings for today's session
        exercise_trends_text = None
        if next_session:
            exercise_trends_text = format_exercise_trends(valid_exercises, store)

        store.close()
        sessions_history = format_session_history(last_sessions)
        print(f"Next session: {next_session['session_key']} — {next_session['session']['name']}")

        # Inject body comp into bio for the prompt builder
        # (bio is frozen, so we pass body comp data separately via avg_weight etc.)
        bio_dict = bio.to_dict()
        bio_dict["weight_kg"] = body_comp_latest.weight_kg
        bio_dict["fat_pct"] = body_comp_latest.fat_pct
        bio_dict["muscle_kg"] = body_comp_latest.muscle_kg
        if body_comp_analysis.weight_trend.current_avg is not None:
            bio_dict["avg_weight"] = body_comp_analysis.weight_trend.current_avg

        # Build a simple namespace so build_user_prompt can use getattr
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

        # Build session plan text for fallback brief
        session_plan_text = format_session_plan(
            next_session, readiness_status=readiness.status.value, last_weights=last_weights
        )

        # Build prompts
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
            body_comp_measured_date=yesterday,
            body_comp_analysis=body_comp_analysis,
            session_exercises=valid_exercises,
        )

        print("\nGenerating brief...\n")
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
        print(f"Brief source: {result.source}")
        if result.validation and result.validation.weight_overrides:
            print(f"Weight overrides applied: {len(result.validation.weight_overrides)}")
        print("=" * 60)
        print(brief)
        print("=" * 60)

        if args.email:
            from mailer import format_brief_html, send_brief_smtp

            print("\nFormatting and sending email...")
            html = format_brief_html(
                brief, readiness,
                bio=enriched_bio,
                body_comp=body_comp_analysis,
            )
            today_label = date.today().strftime("%A, %B %-d")
            subject = f"🏋️ Your Morning Training Brief — {today_label}"
            ok = send_brief_smtp(
                subject=subject,
                html_body=html,
                plain_text=brief,
                to=config.EMAIL_ADDRESS,
            )
            if ok:
                print(f"Email sent to {config.EMAIL_ADDRESS}")
            else:
                print("Email send failed. Check errors above.")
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

    print("\n[LIVE] Pipeline not yet implemented. Use --dry-run for now.")


if __name__ == "__main__":
    main()
