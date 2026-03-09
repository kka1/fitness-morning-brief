"""Black-box E2E test: runs main.py as a subprocess and validates output artifacts.

Usage:
    python test_e2e.py              # Run all tests
    python test_e2e.py --verbose    # Verbose output
"""

import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

# Project root (where main.py lives)
PROJECT_ROOT = Path(__file__).parent
MAIN_PY = PROJECT_ROOT / "main.py"


def run_pipeline(extra_args=None, timeout=120):
    """Run main.py as subprocess, return CompletedProcess."""
    cmd = [sys.executable, str(MAIN_PY), "--brief", "--dry-run"]
    if extra_args:
        cmd.extend(extra_args)
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=str(PROJECT_ROOT),
    )
    return result


def _dry_run_html_path():
    """Return the expected dry-run HTML file path for today."""
    today = date.today().isoformat()
    return PROJECT_ROOT / "logs" / "dry_run" / f"brief_{today}.html"


# ---------------------------------------------------------------------------
# Test functions
# ---------------------------------------------------------------------------


def test_dry_run_config_loads():
    """Run main.py --dry-run (config-only mode, no --brief) and check exit code."""
    cmd = [sys.executable, str(MAIN_PY), "--dry-run"]
    result = subprocess.run(
        cmd, capture_output=True, text=True, timeout=30,
        cwd=str(PROJECT_ROOT),
    )
    combined = result.stdout + result.stderr
    assert result.returncode == 0, (
        f"Exit code {result.returncode}.\nstdout: {result.stdout[:500]}\nstderr: {result.stderr[:500]}"
    )
    assert "DRY RUN" in combined or "Config loaded" in combined, (
        f"Expected 'DRY RUN' or 'Config loaded' in output, got:\n{combined[:500]}"
    )


def test_brief_dry_run_happy_path():
    """Run --brief --dry-run and validate exit code, log markers, and HTML output."""
    result = run_pipeline()
    combined = result.stdout + result.stderr

    assert result.returncode == 0, (
        f"Exit code {result.returncode}.\nstderr: {result.stderr[:500]}"
    )

    # Check for at least some OK step markers in output
    ok_count = combined.count("[  OK ]")
    assert ok_count >= 2, (
        f"Expected at least 2 '[  OK ]' markers, found {ok_count}.\n{combined[:500]}"
    )

    # Check dry-run HTML file exists
    html_path = _dry_run_html_path()
    assert html_path.exists(), f"HTML file not found at {html_path}"

    # Validate HTML content
    html = html_path.read_text(encoding="utf-8")
    assert "<html" in html.lower(), "HTML file does not contain <html tag"
    assert re.search(r"readiness", html, re.IGNORECASE), (
        "HTML does not contain 'readiness' section"
    )


def test_pipeline_completes_within_timeout():
    """Run pipeline with 120s timeout and verify it completes."""
    try:
        result = run_pipeline(timeout=120)
    except subprocess.TimeoutExpired:
        raise AssertionError(
            "Pipeline did not complete within 120 seconds. "
            "Check API connectivity and credentials."
        )
    assert result.returncode == 0, (
        f"Pipeline failed with exit code {result.returncode}.\nstderr: {result.stderr[:500]}"
    )


def test_brief_output_has_expected_sections():
    """Read the saved HTML file and check for expected brief sections."""
    html_path = _dry_run_html_path()
    assert html_path.exists(), (
        f"HTML file not found at {html_path}. Run test_brief_dry_run_happy_path first."
    )
    html = html_path.read_text(encoding="utf-8")
    html_lower = html.lower()

    # Check for expected section markers (case-insensitive, flexible matching)
    sections = {
        "readiness": ["readiness"],
        "session/workout": ["session", "workout", "rest day", "recovery"],
        "body recomp": ["recomp", "body comp", "composition", "body"],
        "coaching": ["coaching", "coach"],
    }
    for section_name, keywords in sections.items():
        found = any(kw in html_lower for kw in keywords)
        assert found, (
            f"Section '{section_name}' not found in HTML. "
            f"Looked for any of: {keywords}"
        )


def test_stdout_contains_brief_text():
    """Run --brief --dry-run and check stdout has brief text between markers."""
    result = run_pipeline()
    assert result.returncode == 0, f"Exit code {result.returncode}"

    stdout = result.stdout
    # Brief text is printed between "=" * 60 markers
    marker = "=" * 60
    parts = stdout.split(marker)
    # Expect at least 3 parts: before, brief text, after
    assert len(parts) >= 3, (
        f"Expected brief text between '{'=' * 10}...' markers. "
        f"Found {len(parts) - 1} marker(s) in stdout."
    )
    brief_text = parts[1].strip()
    assert len(brief_text) >= 100, (
        f"Brief text too short ({len(brief_text)} chars). Expected at least 100."
    )


# ---------------------------------------------------------------------------
# CLI runner
# ---------------------------------------------------------------------------


def run_all_tests(verbose=False):
    """Run all test functions and print results."""
    tests = [
        test_dry_run_config_loads,
        test_brief_dry_run_happy_path,
        test_pipeline_completes_within_timeout,
        test_brief_output_has_expected_sections,
        test_stdout_contains_brief_text,
    ]
    passed = 0
    failed = 0
    for test_fn in tests:
        name = test_fn.__name__
        try:
            test_fn()
            passed += 1
            print(f"  PASS  {name}")
        except Exception as e:
            failed += 1
            print(f"  FAIL  {name}: {e}")
            if verbose:
                import traceback
                traceback.print_exc()

    print(f"\n{passed} passed, {failed} failed out of {len(tests)} tests")
    return failed == 0


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="E2E pipeline tests")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    success = run_all_tests(verbose=args.verbose)
    sys.exit(0 if success else 1)
