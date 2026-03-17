#!/usr/bin/env python3
"""Generate and install a launchd plist for daily pipeline execution.

Usage:
    python setup_launchd.py install          # Install with config.yaml settings
    python setup_launchd.py install --time 07:00 --tz US/Central
    python setup_launchd.py uninstall        # Remove the launchd job
    python setup_launchd.py status           # Check if the job is loaded
"""

import argparse
import plistlib
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

PLIST_LABEL = "com.fitness-brief.pipeline"
REPLY_WATCHER_LABEL = "com.fitness-brief.reply-watcher"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def local_to_utc(time_str: str, tz_name: str) -> tuple[int, int]:
    """Convert a local HH:MM time string to UTC (hour, minute).

    Uses today's date for the conversion so DST offsets are current.
    """
    hour, minute = (int(p) for p in time_str.strip().split(":"))
    local_tz = ZoneInfo(tz_name)
    # Build a datetime for today at the requested local time
    today = datetime.now(tz=local_tz).date()
    local_dt = datetime(today.year, today.month, today.day, hour, minute, tzinfo=local_tz)
    utc_dt = local_dt.astimezone(timezone.utc)
    return utc_dt.hour, utc_dt.minute


def _plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{PLIST_LABEL}.plist"


def _reply_watcher_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{REPLY_WATCHER_LABEL}.plist"


# ---------------------------------------------------------------------------
# Core actions
# ---------------------------------------------------------------------------

def install(utc_hour: int, utc_minute: int, local_time: str, tz_name: str) -> None:
    """Generate the plist, write it, and load the job."""
    project_dir = Path(__file__).parent.resolve()
    python_path = sys.executable
    main_script = str(project_dir / "main.py")
    logs_dir = project_dir / "logs"
    logs_dir.mkdir(exist_ok=True)

    plist: dict = {
        "Label": PLIST_LABEL,
        "ProgramArguments": [python_path, main_script, "--brief", "--email"],
        "StartCalendarInterval": {"Hour": utc_hour, "Minute": utc_minute},
        "WorkingDirectory": str(project_dir),
        "StandardOutPath": str(logs_dir / "launchd-stdout.log"),
        "StandardErrorPath": str(logs_dir / "launchd-stderr.log"),
        "RunAtLoad": False,
    }

    plist_path = _plist_path()
    plist_path.parent.mkdir(parents=True, exist_ok=True)

    # Unload existing job first (ignore errors if not loaded)
    subprocess.run(
        ["launchctl", "unload", str(plist_path)],
        capture_output=True,
    )

    # Write the plist file
    with open(plist_path, "wb") as f:
        plistlib.dump(plist, f)

    # Load the job
    result = subprocess.run(
        ["launchctl", "load", str(plist_path)],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        print(f"ERROR: Failed to load plist: {result.stderr.strip()}", file=sys.stderr)
        sys.exit(1)

    # Print summary
    print()
    print("=" * 56)
    print("  Fitness Morning Brief -- launchd job installed")
    print("=" * 56)
    print()
    print(f"  Plist:       {plist_path}")
    print(f"  Label:       {PLIST_LABEL}")
    print(f"  Python:      {python_path}")
    print(f"  Script:      {main_script}")
    print(f"  Schedule:    {local_time} {tz_name} (UTC {utc_hour:02d}:{utc_minute:02d})")
    print(f"  RunAtLoad:   False")
    print(f"  Stdout log:  {logs_dir / 'launchd-stdout.log'}")
    print(f"  Stderr log:  {logs_dir / 'launchd-stderr.log'}")
    print()
    print("  If your Mac is asleep at the scheduled time, the job")
    print("  will run automatically when your Mac wakes up.")
    print()
    print("  TIP: To ensure your Mac is awake at send time, schedule")
    print("  auto-wake 5 minutes before:")
    print("    System Settings → General → Startup & Shutdown")
    print(f"    → Schedule 'Start up or wake' at {local_time}")
    print()
    print(f"  Verify:  launchctl list {PLIST_LABEL}")
    print(f"  Remove:  python {Path(__file__).name} uninstall")
    print()


def uninstall() -> None:
    """Unload the job and remove the plist file."""
    plist_path = _plist_path()

    if not plist_path.exists():
        print(f"Nothing to uninstall -- {plist_path} does not exist.")
        return

    result = subprocess.run(
        ["launchctl", "unload", str(plist_path)],
        capture_output=True,
        text=True,
    )

    plist_path.unlink(missing_ok=True)

    if result.returncode == 0:
        print(f"Unloaded and removed: {plist_path}")
    else:
        # File removed even if unload had issues (maybe wasn't loaded)
        print(f"Removed plist: {plist_path}")
        if result.stderr.strip():
            print(f"  (launchctl note: {result.stderr.strip()})")


def install_reply_watcher() -> None:
    """Generate and install a launchd plist for the reply watcher.

    Fires every N minutes (from config.REPLY_CONFIG["poll_interval_min"]).
    The reply_watcher.py script self-enforces the time window -- launchd
    fires 24/7 but the script exits immediately outside the window.
    """
    project_dir = Path(__file__).parent.resolve()
    python_path = sys.executable
    script_path = str(project_dir / "reply_watcher.py")
    logs_dir = project_dir / "logs"
    logs_dir.mkdir(exist_ok=True)

    # Get poll interval from config (default 10 min)
    try:
        import config as cfg
        poll_interval_min = cfg.REPLY_CONFIG.get("poll_interval_min", 10)
    except Exception:
        poll_interval_min = 10

    plist: dict = {
        "Label": REPLY_WATCHER_LABEL,
        "ProgramArguments": [python_path, script_path],
        "StartInterval": poll_interval_min * 60,  # seconds
        "WorkingDirectory": str(project_dir),
        "StandardOutPath": str(logs_dir / "reply-watcher-stdout.log"),
        "StandardErrorPath": str(logs_dir / "reply-watcher-stderr.log"),
        "RunAtLoad": False,
    }

    plist_path = _reply_watcher_plist_path()
    plist_path.parent.mkdir(parents=True, exist_ok=True)

    # Unload existing job first (ignore errors if not loaded)
    subprocess.run(
        ["launchctl", "unload", str(plist_path)],
        capture_output=True,
    )

    # Write the plist file
    with open(plist_path, "wb") as f:
        plistlib.dump(plist, f)

    # Load the job
    result = subprocess.run(
        ["launchctl", "load", str(plist_path)],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        print(f"ERROR: Failed to load plist: {result.stderr.strip()}", file=sys.stderr)
        sys.exit(1)

    # Print summary
    print()
    print("=" * 56)
    print("  Reply Watcher -- launchd job installed")
    print("=" * 56)
    print()
    print(f"  Plist:       {plist_path}")
    print(f"  Label:       {REPLY_WATCHER_LABEL}")
    print(f"  Python:      {python_path}")
    print(f"  Script:      {script_path}")
    print(f"  Interval:    every {poll_interval_min} minutes")
    print(f"  RunAtLoad:   False")
    print(f"  Stdout log:  {logs_dir / 'reply-watcher-stdout.log'}")
    print(f"  Stderr log:  {logs_dir / 'reply-watcher-stderr.log'}")
    print()
    print("  The watcher self-enforces the reply window (default 10 AM - 1 PM).")
    print("  Outside the window it exits immediately (no CPU cost).")
    print()
    print(f"  Verify:  launchctl list {REPLY_WATCHER_LABEL}")
    print(f"  Remove:  python {Path(__file__).name} uninstall-reply-watcher")
    print()


def uninstall_reply_watcher() -> None:
    """Unload the reply watcher job and remove its plist file."""
    plist_path = _reply_watcher_plist_path()

    if not plist_path.exists():
        print(f"Nothing to uninstall -- {plist_path} does not exist.")
        return

    result = subprocess.run(
        ["launchctl", "unload", str(plist_path)],
        capture_output=True,
        text=True,
    )

    plist_path.unlink(missing_ok=True)

    if result.returncode == 0:
        print(f"Unloaded and removed: {plist_path}")
    else:
        print(f"Removed plist: {plist_path}")
        if result.stderr.strip():
            print(f"  (launchctl note: {result.stderr.strip()})")


def status() -> None:
    """Check whether the launchd jobs are currently loaded."""
    # Pipeline job
    result = subprocess.run(
        ["launchctl", "list", PLIST_LABEL],
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        print(f"Service LOADED: {PLIST_LABEL}")
        print(result.stdout.strip())
    else:
        print(f"Service NOT LOADED: {PLIST_LABEL}")

    plist_path = _plist_path()
    if plist_path.exists():
        print(f"Plist file exists: {plist_path}")
    else:
        print(f"Plist file not found: {plist_path}")

    print()

    # Reply watcher job
    result2 = subprocess.run(
        ["launchctl", "list", REPLY_WATCHER_LABEL],
        capture_output=True,
        text=True,
    )
    if result2.returncode == 0:
        print(f"Service LOADED: {REPLY_WATCHER_LABEL}")
        print(result2.stdout.strip())
    else:
        print(f"Service NOT LOADED: {REPLY_WATCHER_LABEL}")

    rw_plist_path = _reply_watcher_plist_path()
    if rw_plist_path.exists():
        print(f"Plist file exists: {rw_plist_path}")
    else:
        print(f"Plist file not found: {rw_plist_path}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Manage launchd jobs for the Fitness Morning Brief.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  python setup_launchd.py install                    # Install pipeline job\n"
            "  python setup_launchd.py install --time 07:00       # Override send time\n"
            "  python setup_launchd.py install-reply-watcher      # Install reply watcher\n"
            "  python setup_launchd.py uninstall                  # Remove pipeline job\n"
            "  python setup_launchd.py uninstall-reply-watcher    # Remove reply watcher\n"
            "  python setup_launchd.py status                     # Check both jobs\n"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # install (pipeline)
    install_parser = sub.add_parser("install", help="Install and load the pipeline launchd job")
    install_parser.add_argument(
        "--time",
        default=None,
        help="Send time in HH:MM local format (default: from config.yaml, fallback 10:00)",
    )
    install_parser.add_argument(
        "--tz",
        default=None,
        help="Timezone name, e.g. US/Central or America/Chicago (default: from config.yaml, fallback US/Central)",
    )

    # uninstall (pipeline)
    sub.add_parser("uninstall", help="Unload and remove the pipeline launchd job")

    # install-reply-watcher
    sub.add_parser("install-reply-watcher", help="Install and load the reply watcher launchd job")

    # uninstall-reply-watcher
    sub.add_parser("uninstall-reply-watcher", help="Unload and remove the reply watcher launchd job")

    # status (both jobs)
    sub.add_parser("status", help="Check if launchd jobs are loaded (pipeline + reply watcher)")

    args = parser.parse_args()

    if args.command == "install":
        # Resolve time and timezone: CLI flags > config.yaml > defaults
        send_time = args.time
        tz_name = args.tz

        if send_time is None or tz_name is None:
            try:
                import config as cfg
                if send_time is None:
                    send_time = getattr(cfg, "SEND_TIME", "10:00")
                if tz_name is None:
                    tz_name = getattr(cfg, "TIMEZONE", "US/Central")
            except Exception:
                # config.py may fail if .env is incomplete -- use defaults
                if send_time is None:
                    send_time = "10:00"
                if tz_name is None:
                    tz_name = "US/Central"

        utc_hour, utc_minute = local_to_utc(send_time, tz_name)
        install(utc_hour, utc_minute, send_time, tz_name)

    elif args.command == "uninstall":
        uninstall()

    elif args.command == "install-reply-watcher":
        install_reply_watcher()

    elif args.command == "uninstall-reply-watcher":
        uninstall_reply_watcher()

    elif args.command == "status":
        status()


if __name__ == "__main__":
    main()
