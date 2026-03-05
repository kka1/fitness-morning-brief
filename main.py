"""Fitness Morning Brief — daily automated training recommendation pipeline."""

import argparse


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
        from data_fetchers import fetch_all_biometrics
        from engine import (
            compute_readiness,
            determine_next_session,
            build_system_prompt,
            build_user_prompt,
            call_claude,
        )

        yesterday = date.today() - timedelta(days=1)
        print(f"\nFetching biometrics for {yesterday}...")
        bio = fetch_all_biometrics(yesterday)

        # Readiness — no history storage yet, so single-value baseline
        hrv_history = [bio.hrv_rmssd] if bio.hrv_rmssd is not None else []
        readiness = compute_readiness(bio.hrv_rmssd, hrv_history)
        print(f"Readiness: {readiness['status'].upper()} — {readiness['note']}")

        # Determine next session (no tracking of last session yet — start at first)
        next_session = determine_next_session(None, config.SESSIONS)
        print(f"Next session: {next_session['session_key']} — {next_session['session']['name']}")

        # Build prompts
        system_prompt = build_system_prompt()
        user_prompt = build_user_prompt(
            bio=bio,
            readiness=readiness,
            sessions_history=None,  # Strong CSV parser not built yet
            prs=config.PRS,
            next_session=next_session,
            days_since_last=None,  # No tracking yet
        )

        print("\nCalling Claude API...\n")
        brief = call_claude(system_prompt, user_prompt)
        print("=" * 60)
        print(brief)
        print("=" * 60)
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
