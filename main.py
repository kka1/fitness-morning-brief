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

    if args.fetch:
        from datetime import date, timedelta
        from data_fetchers import fetch_all_biometrics

        yesterday = date.today() - timedelta(days=1)
        print(f"\nFetching biometrics for {yesterday}...\n")

        bio = fetch_all_biometrics(yesterday)

        print(f"Date:             {bio.date}")
        print(f"HRV (RMSSD):      {bio.hrv_rmssd} ms" if bio.hrv_rmssd else "HRV (RMSSD):      None")
        print(f"Resting HR:       {bio.resting_hr} bpm" if bio.resting_hr else "Resting HR:       None")
        print(f"Sleep:            {bio.sleep_hours} hours" if bio.sleep_hours else "Sleep:            None")
        print(f"Sleep Efficiency: {bio.sleep_efficiency}" if bio.sleep_efficiency else "Sleep Efficiency: None")
        print(f"Deep Sleep:       {bio.deep_minutes} min" if bio.deep_minutes else "Deep Sleep:       None")
        print(f"REM Sleep:        {bio.rem_minutes} min" if bio.rem_minutes else "REM Sleep:        None")
        print(f"Light Sleep:      {bio.light_minutes} min" if bio.light_minutes else "Light Sleep:      None")
        print(f"Wake:             {bio.wake_minutes} min" if bio.wake_minutes else "Wake:             None")
        print(f"\nData available: {bio.has_any_data}")
        return

    if args.dry_run:
        print("\n[DRY RUN] Config loaded successfully. Exiting.")
        return

    print("\n[LIVE] Pipeline not yet implemented. Use --dry-run for now.")


if __name__ == "__main__":
    main()
