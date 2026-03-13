# Fitness Morning Brief

## What This Is

An automated daily pipeline that pulls health data (HRV, sleep, body composition) and workout history from wearables and apps, sends it to Claude, and emails a personalized morning training recommendation at 7 AM CST. It replaces the manual morning routine of checking multiple apps and agonizing over whether to train, rest, or go easy.

## Core Value

Remove morning decision fatigue: wake up, open email, know exactly what to do — with enough reasoning to trust the recommendation or confidently override it.

## Requirements

### Validated

- ✓ Pull HRV, resting heart rate, sleep stages, SpO2, skin temp, VO2 Max from Fitbit Web API — Phase 2
- ✓ Pull weight, body fat %, muscle mass from Withings API with rolling averages — Phase 3/5
- ✓ Ingest workout history from Strong CSV via Google Drive polling — Phase 4
- ✓ Compute readiness score (green/yellow/red) from HRV vs 14-day rolling baseline — Phase 6
- ✓ Track A→B→C session rotation and progressive overload with stall detection — Phase 6
- ✓ Build structured prompt and send to Claude API — Phase 7
- ✓ Email HTML morning brief at 8:30 AM CST via SMTP — Phase 8
- ✓ 5-section brief: readiness, workout, daily targets, body recomp pulse, coaching note — Phase 7
- ✓ Graceful degradation when data sources are unavailable — Phase 9
- ✓ OAuth token management with keychain storage — Phase 11
- ✓ Security hardening: input sanitization, API validation, pre-commit hooks — Phase 10-12

### Active

- [ ] Reply to brief email for adjustments or re-send ("resend" = re-pull data; free text = Claude interprets and adjusts)
- [ ] Pull macro data (carbs, fat, protein, fiber) from Fitbit API (synced from Cronometer)
- [ ] Daily nutrition coaching: adjust macro targets based on training vs rest day and yesterday's intake
- [ ] Recovery-based zone 2 cardio recommendations (up to 3 sessions/week on non-lifting days, gated by recovery)
- [ ] Cardio duration scaled by readiness (capped at 45 min), 2-3 modality options per session
- [ ] Sauna as optional recovery recommendation

### Out of Scope

- Mobile app — email-only
- Real-time notifications — daily batch + reply only
- Multi-user support — single user
- Specific food logging — Cronometer handles this; we consume macro totals via Fitbit sync
- Biking/rowing as cardio options — user preference
- Calorie counting in the brief — focus on macro targets not calories

## Current Milestone: v2

**Goal:** Make the brief interactive (reply-to-adjust), nutrition-aware (daily macro coaching from Cronometer data), and cardio-smart (recovery-based zone 2 recommendations to improve HRV/RHR).

**Target features:**
- Conversational email replies — "resend" or free-text adjustments generate a fresh brief
- Nutrition coaching — pull yesterday's macros from Fitbit (Cronometer sync), dynamically adjust today's targets
- Zone 2 cardio — up to 2 sessions/week on non-lifting days when recovery allows, duration scaled by readiness

## Context

- User profile: female, 32, 5'3", 117lb, body recomposition goal
- Training: 3x/week full body strength, strict A → B → C session rotation
- Nutrition tracking: Cronometer app → syncs to Fitbit → accessible via Fitbit Web API
- Macro targets: ~100-120g protein (floor), 25g fiber floor, carbs/fat dynamically set by Claude based on training vs rest day
- Cardio goal: improve HRV and resting heart rate via zone 2
- Available cardio modalities: treadmill, walking pad + weighted vest, outdoor run, elliptical, stairmaster (no bike, no rowing)
- Sauna access at gym — can be recommended for recovery
- Current data sources: Fitbit Web API (biometrics), Withings (body comp), Strong CSV via Google Drive (workouts)
- The hardest problem to solve isn't data collection — it's the "am I tired or lazy?" question. The readiness assessment with reasoning is the most important section of the brief.
- User wants to see the *why* behind recommendations, not just orders — enables them to factor in context the system can't see (stress, travel, kids, etc.)
- Both strength progress (lift numbers) and body composition trends matter equally

## Constraints

- **Data source**: Strong has no API — must use CSV export (or find alternative with API)
- **Health Connect**: Requires native Android app for initial OAuth flow
- **Withings**: Tokens expire — must implement refresh flow
- **Delivery**: Gmail to Gmail (same address), cron-triggered
- **Schedule**: 7 AM CST daily (13:00 UTC cron)
- **Model**: Claude claude-sonnet-4-20250514, max 1000 tokens (may need increase for nutrition + cardio sections)
- **Cardio cap**: 45 min max per session, user gets bored beyond that
- **Macro floors**: protein 100-120g, fiber 25g
- **Reply latency**: <5 min target (Gmail polling interval)

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Email as delivery channel | Low friction, works everywhere, no app to build | — Pending |
| One-way brief for v1 | Reply-to-update adds significant complexity (email watching); get core value working first | ✓ Good — shipping in v2 |
| Research workout tracker alternatives | Strong's lack of API is the biggest integration friction; may find better option | — Pending |
| Show reasoning in readiness assessment | User needs to trust or override recommendations based on context system can't see | — Pending |
| Strict A→B→C rotation tracking | User follows fixed rotation regardless of schedule; system needs to track last session and serve next | — Pending |
| 5-section brief (added Daily Targets) | Recomp clients need specific calorie/macro targets for training vs rest days, step goal, and hydration | Done |
| Session duration in workout header | "~45 min | 6 exercises" removes the "I don't have time" mental barrier | Done |
| Positive MAINTENANCE framing | "Lock in form, hit top of rep ranges" instead of demotivating "no progression today" | Done |
| Data-specific coaching notes | Generic coaching adds zero value; must reference today's heaviest lift, sleep data, or recovery status | Done |
| 120-130g protein floor | 2.0g/kg was too low for body recomp at user's weight; enforced higher minimum in system prompt | Done |

| Cronometer via Fitbit API | Cronometer syncs to Fitbit; avoids building a new integration | — Pending |
| Recovery-based cardio scheduling | User wants dynamic not fixed days; readiness engine already scores daily | — Pending |
| "Resend" keyword for re-trigger | Explicit command vs Claude interpretation; clearer intent | — Pending |
| No bike/rowing in cardio options | User preference — uncomfortable/disliked | — Pending |

---
*Last updated: 2026-03-13 — v2 milestone started (conversational, nutrition, cardio)*
