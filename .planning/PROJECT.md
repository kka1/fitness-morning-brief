# Fitness Morning Brief

## What This Is

An automated daily pipeline that pulls health data (HRV, sleep, body composition) and workout history from wearables and apps, sends it to Claude, and emails a personalized morning training recommendation at 7 AM CST. It replaces the manual morning routine of checking multiple apps and agonizing over whether to train, rest, or go easy.

## Core Value

Remove morning decision fatigue: wake up, open email, know exactly what to do — with enough reasoning to trust the recommendation or confidently override it.

## Requirements

### Validated

(None yet — ship to validate)

### Active

- [ ] Pull HRV, resting heart rate, sleep duration/score from Google Health Connect
- [ ] Pull weight, body fat %, muscle mass from Withings scale (with 7-day rolling averages)
- [ ] Ingest workout history from a workout tracker (Strong CSV initially; research API-native alternatives)
- [ ] Compute readiness score from HRV vs. personal rolling baseline
- [ ] Track A → B → C session rotation and determine next session
- [ ] Calculate progressive overload targets per exercise based on last performance
- [ ] Build structured prompt with all data and send to Claude API
- [ ] Email morning brief at 7 AM CST via Gmail API
- [ ] Brief includes: readiness verdict with reasoning, workout prescription (or rest day rec), body comp trend insight, coaching note
- [ ] Handle missing data gracefully (no weigh-in → fallback to last reading, no HRV → neutral readiness)
- [ ] Withings OAuth token refresh with persistent storage

### Out of Scope

- Reply-to-email for updated recommendations — deferred to v2
- Mobile app — email-only for v1
- Real-time notifications — daily batch only
- Multi-user support — single user
- Meal/nutrition tracking — training and body comp only

## Context

- User's goal: body recomposition (build muscle, lose fat)
- Training: 3x/week full body strength, strict A → B → C session rotation
- Current data sources: Google Pixel Watch (HRV/sleep via Health Connect), Withings scale (body comp), Strong app (workout logs — no API, CSV export only)
- User is open to switching from Strong to a workout tracker with API access if one exists
- The hardest problem to solve isn't data collection — it's the "am I tired or lazy?" question. The readiness assessment with reasoning is the most important section of the brief.
- User wants to see the *why* behind recommendations, not just orders — enables them to factor in context the system can't see (stress, travel, kids, etc.)
- Both strength progress (lift numbers) and body composition trends matter equally

## Constraints

- **Data source**: Strong has no API — must use CSV export (or find alternative with API)
- **Health Connect**: Requires native Android app for initial OAuth flow
- **Withings**: Tokens expire — must implement refresh flow
- **Delivery**: Gmail to Gmail (same address), cron-triggered
- **Schedule**: 7 AM CST daily (13:00 UTC cron)
- **Model**: Claude claude-sonnet-4-20250514, max 1000 tokens

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Email as delivery channel | Low friction, works everywhere, no app to build | — Pending |
| One-way brief for v1 | Reply-to-update adds significant complexity (email watching); get core value working first | — Pending |
| Research workout tracker alternatives | Strong's lack of API is the biggest integration friction; may find better option | — Pending |
| Show reasoning in readiness assessment | User needs to trust or override recommendations based on context system can't see | — Pending |
| Strict A→B→C rotation tracking | User follows fixed rotation regardless of schedule; system needs to track last session and serve next | — Pending |

---
*Last updated: 2026-03-04 after initialization*
