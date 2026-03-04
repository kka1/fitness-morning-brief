# Feature Landscape

**Domain:** Automated fitness morning brief / AI coaching / health data pipeline
**Researched:** 2026-03-04

## Competitive Context

Products in this space fall into three buckets:
1. **Recovery/readiness platforms** (Whoop, Oura) -- HRV-based readiness, sleep analysis
2. **AI programming apps** (Juggernaut AI, RP Hypertrophy, TrainHeroic) -- auto-regulated training
3. **Body composition trackers** (MacroFactor, Carbon Diet Coach) -- weight trend analysis

This project is unique: it aggregates data from all three categories into a single daily brief. No mainstream product does this. The closest analog is what a human coach does.

---

## Table Stakes

Features users expect. Missing any of these and the brief feels broken.

| Feature | Why Expected | Complexity | Notes |
|---------|--------------|------------|-------|
| **Daily readiness score with reasoning** | Whoop/Oura trained users to expect green/yellow/red. But reasoning is what makes it actionable. | Low | Always pair number with plain-English verdict. |
| **Today's workout with exact numbers** | Users open the brief to know EXACTLY what to do. "Squat 3x5 @ 185lb" not "do squats." | Medium | Requires program template + last-performance lookup. |
| **Progressive overload targets** | Every serious app auto-increments. "+5lb from last session" or "+1 rep." | Medium | Handle: what if they failed reps last time? |
| **Body comp trend (not just today's number)** | MacroFactor popularized trend lines. Single day's weight is noise. | Low | 7-day rolling avg + weekly rate of change. Flag if dropping too fast. |
| **Graceful missing data handling** | Real life: forgot to weigh in, watch didn't sync. Brief MUST still arrive. | Medium | Every source needs a fallback. Never crash on missing data. |
| **Consistent delivery time** | Brief arrives at 7 AM every day, not "when the API works." | Low | Cron + error handling. Send degraded brief rather than nothing. |
| **Rest day recommendations** | Don't just say "rest day." Include active recovery suggestion + tomorrow's session preview. | Low | High value-to-effort ratio. |

## Differentiators

Features that make this more valuable than checking three separate apps.

| Feature | Value Proposition | Complexity | Notes |
|---------|-------------------|------------|-------|
| **Cross-source synthesis** | No product combines HRV + body comp + workout history into one rec. This is the core value prop. | Low (LLM's job) | Give Claude ALL data so it can reason across sources. |
| **Readiness-adjusted programming** | Whoop tells recovery, RP tells training. Neither adjusts the other. "HRV red → reduce today's squat by 10%." | Medium | Give Claude permission to deviate from plan based on readiness. |
| **Email reply for adjustment (v2)** | Reply "I only have 30 min" and get updated rec. No app offers this. | High | Requires Gmail polling, conversation context. Defer to v2. |
| **Body recomp phase detection** | Detect cut/bulk/maintenance from trends. Adjust coaching tone. | Low | LLM can infer from trend data. Add to prompt. |
| **Failure/stall detection** | Lift stalled for 2+ sessions? Flag it with deload suggestion. | Medium | Requires 3+ sessions of history per exercise. |
| **Weekly volume tracking** | Total sets per muscle group. Flag if too low (<10) or too high (>20). | Medium | Needs exercise-to-muscle-group mapping. |
| **Session preview for tomorrow** | On rest days: "Tomorrow is Workout B: Deadlift, OHP. Target: 275x5 (+5lb)." | Low | Very high value-to-effort ratio. |

## Anti-Features

Features to deliberately NOT build.

| Anti-Feature | Why Avoid | What to Do Instead |
|--------------|-----------|-------------------|
| **Calorie/macro tracking** | Scope creep. MacroFactor owns this. | Mention body comp trends only. |
| **Social/community features** | Single-user tool. No leaderboards, sharing. | Keep it personal. |
| **Workout video/animation library** | Massive effort, zero ROI for a personal brief. | Claude can describe form cues in text. |
| **Real-time workout tracking** | Strong already does this. Would need a mobile app. | Consume Strong's data, don't replace it. |
| **Detailed sleep stage analysis** | Total hours + score is enough. Stages don't change the rec. | Use total sleep + score only. |
| **Heart rate zone / cardio programming** | User's goal is 3x/week strength. Different user profile. | Suggest "20-30 min walk" for rest days only. |
| **Custom program builder** | User has a fixed 3x/week program. | Store A/B/C templates in config file. |
| **Gamification** | Incentivizes training when you should rest. Counterproductive. | Let data speak. "3x this week as planned." |

## Feature Dependencies

```
Core Pipeline (must exist first)
  ├── Data Fetching (all 3 sources)
  ├── Readiness Scoring (needs biometric data)
  ├── Progressive Overload Engine (needs workout data)
  ├── Body Comp Analysis (needs Withings data)
  ├── Prompt Builder (needs all above)
  ├── Claude API Call (needs prompt)
  └── Email Delivery (needs Claude output)

Volume Tracking ──depends on──> Exercise-to-muscle-group mapping
Stall Detection ──depends on──> 3+ sessions of history per exercise
Session Preview ──depends on──> Workout rotation logic (A/B/C)
```

## MVP Recommendation

1. **Reliable data fetching from all 3 sources with fallbacks**
2. **Readiness scoring (green/yellow/red)**
3. **Today's workout with progressive overload targets**
4. **Body comp 7-day rolling average with trend**
5. **Email delivery at consistent time**
6. **Rest day recs with tomorrow's session preview**

Defer to post-MVP:
- Failure/stall detection (needs 3+ weeks of data)
- Weekly volume tracking (needs exercise mapping)
- Email reply for adjustments (v2 -- significant complexity)
- Body recomp phase detection (add to prompt cheaply once trends work)
