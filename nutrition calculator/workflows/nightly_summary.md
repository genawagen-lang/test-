# Nightly Summary Workflow

## Objective
Send each user a daily nutrition summary at 9 PM with totals, goal comparison, and personalized feedback.

## Tools
- `tools/daily_summary.py` — summary generation and formatting
- `tools/database.py` — fetch totals and meal history
- `tools/telegram_bot.py` — scheduling via JobQueue

## Schedule
- Default time: **9:00 PM** (configurable via `DAILY_SUMMARY_HOUR` and `DAILY_SUMMARY_MINUTE` in `.env`)
- Frequency: daily
- Mechanism: `python-telegram-bot` JobQueue (wraps APScheduler)
- Each user gets their own named job: `summary_{telegram_id}`

## On Bot Startup
1. Query all users from `users` table who have logged at least one meal
2. Schedule a `run_daily` job for each at their preferred time
3. On `/start` by a new user, schedule their job immediately

If the bot restarts, all jobs are re-scheduled from the database on startup.

## Summary Content
1. **Date** of the summary
2. **Meals logged** — grouped by type (breakfast, lunch, dinner, snack)
3. **Daily totals** — calories, protein, carbs, fat, fiber
4. **Progress vs goals** — percentage and text progress bar
5. **Personalized feedback** — based on how the user did

## Feedback Rules

| Situation | Feedback |
|-----------|---------|
| < 50% of calorie goal | Warning: undereating |
| 50–85% of calorie goal | Mild note about deficit |
| 85–110% of calorie goal | Positive reinforcement |
| 110–130% over | Gentle note about surplus |
| > 130% over | More direct note about excess |
| Protein < 70% of goal | Suggest protein-rich foods |
| Protein ≥ 100% of goal | Positive note |
| Fat > 45% of calories | Suggest rebalancing |
| Fiber < 15g | Suggest more vegetables/fiber |

## No Meals Logged
If no meals were logged for the day, the bot still sends:
> "No meals were logged today. Send me a food photo anytime to start tracking!"

## After Sending
- Summary text and totals saved to `daily_summaries` table with `sent_at` timestamp
- Prevents duplicate sends on bot restart within the same day

## Manual Trigger
User can request the summary anytime with `/summary`

## Timezone Note
All timestamps stored as UTC in SQLite. The scheduler runs in the system's local timezone. If you're in a different timezone, adjust `DAILY_SUMMARY_HOUR` accordingly.
