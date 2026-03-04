# Research Summary

**Project:** Fitness Morning Brief
**Date:** 2026-03-04

---

## Critical Discovery

**Google Health Connect has no REST API.** The CLAUDE.md assumes a cloud REST API exists, but Health Connect is on-device Android only. The Pixel Watch syncs to Google Fit, which DOES have a REST API (`fitness.googleapis.com`). This needs immediate verification -- Google Fit REST API has been in deprecation limbo.

**Recommended path:** Use Google Fit REST API. Verify it still works. Fallback: on-device Tasker bridge pushing to Google Sheets.

---

## Stack Recommendation

| Component | Technology | Confidence |
|-----------|-----------|------------|
| Language | Python 3.11+ | HIGH |
| Claude SDK | `anthropic` (official) | HIGH |
| Biometrics | Google Fit REST API (NOT Health Connect) | MEDIUM |
| Body comp | Withings API via `requests` | HIGH |
| Workout data | **Hevy API** (primary), Strong CSV (fallback) | MEDIUM |
| Storage | SQLite (workout/biometric history) + JSON (tokens) | HIGH |
| Email | Gmail API (or SMTP with App Password) | HIGH |
| Scheduler | cron / launchd (macOS) | HIGH |
| Config | `.env` + `python-dotenv` | HIGH |

**Key stack decision:** Hevy (workout tracker with API) as primary, Strong CSV as fallback. Build with abstraction layer to swap easily.

---

## Feature Priorities

### MVP (v1)
1. Reliable data fetching from all 3 sources with fallbacks
2. Readiness scoring (green/yellow/red) with reasoning
3. Today's workout with progressive overload targets
4. Body comp 7-day rolling average with trend
5. Email delivery at consistent time
6. Rest day recs with tomorrow's session preview

### Post-MVP
- Failure/stall detection (needs 3+ weeks of data)
- Weekly volume tracking
- Body recomp phase detection
- Email reply for adjustments (v2)

### Anti-Features (do NOT build)
- Calorie tracking, social features, video libraries, real-time workout tracking, gamification

---

## Architecture

Linear pipeline: `main.py → token_manager → data_fetchers → engine → claude_client → mailer`

Key architectural decisions:
- **`engine.py` is pure logic** (zero I/O, trivially testable)
- **`token_manager.py`** as separate module (OAuth refresh is failure-prone)
- **`claude_client.py`** split from engine (I/O boundary)
- **`program.json`** externalizes A/B/C workout templates
- **Degrade gracefully** -- send degraded brief rather than nothing

---

## Top 5 Pitfalls to Prevent

| # | Pitfall | Impact | Prevention |
|---|---------|--------|------------|
| 1 | Health Connect has no REST API | Architecture blocker | Use Google Fit REST API instead |
| 2 | Withings token cascade failure | Silent permanent auth loss | Atomic file writes, immediate token persistence |
| 3 | Gmail 7-day token expiry | Weekly pipeline breakage | Consider SMTP with App Password |
| 4 | HRV baseline too noisy early on | Bad recs → lost trust | 14-day cold start, default to yellow |
| 5 | Cron silent failures on macOS | Missed briefs unnoticed | Use launchd, add heartbeat monitoring |

---

## Gaps Requiring Live Verification

1. Google Fit REST API deprecation status (March 2026)
2. Hevy API availability, pricing, and endpoints
3. Whether Google shipped a Health Connect cloud API since May 2025
4. Gmail OAuth testing-mode token expiry behavior
5. Current PyPI package versions

---

## Files

| File | Contents |
|------|----------|
| `STACK.md` | Technology choices with rationale and alternatives |
| `FEATURES.md` | Table stakes, differentiators, anti-features, MVP recommendation |
| `ARCHITECTURE.md` | Component boundaries, data flow, error handling, build order |
| `PITFALLS.md` | 13 domain-specific pitfalls with prevention strategies |
| `SUMMARY.md` | This file -- synthesis of all research |
