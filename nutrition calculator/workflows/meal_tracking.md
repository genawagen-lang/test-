# Meal Tracking Workflow

## Objective
Log every meal, provide running totals, and allow corrections.

## Tools
- `tools/database.py` — all SQLite operations

## Meal Type Auto-Detection

Meal type is determined from the time the photo is sent:

| Time | Meal Type |
|------|-----------|
| Before 10:00 AM | Breakfast |
| 10:00 AM – 1:59 PM | Lunch |
| 2:00 PM – 4:59 PM | Snack |
| 5:00 PM onwards | Dinner |

## Database Schema

**meals** — one row per photo sent
- `id`, `user_id`, `telegram_id`, `timestamp`, `meal_type`, `raw_gemini_response`

**nutrition_entries** — one row per food item in the meal
- `meal_id`, `food_name`, `serving_size`, `calories`, `protein_g`, `carbs_g`, `fat_g`, `fiber_g`, `source`, `confidence`

## Commands

### /today
- Queries `meals` + `nutrition_entries` for `DATE(timestamp) = today`
- Groups by meal type
- Sums calories, protein, carbs, fat, fiber
- Compares to user's goals

### /undo
- Deletes the most recent meal and all its nutrition entries
- Returns description of what was deleted
- Use immediately after a mistaken log

### /history
- Queries last 7 days, one row per day
- Shows: date, total calories, total protein, meal count

### /goals [cal] [protein] [carbs] [fat]
- Updates `users` table with new daily targets
- Example: `/goals 1800 130 200 60`

## Correction Flow
If a food is misidentified:
1. Use `/undo` to remove the last meal
2. Take a new photo from a better angle

Future: Add text correction like "that was salmon not tuna"

## Data Persistence
- Database lives at `data/nutrition.db`
- Created automatically on first run
- Never deleted automatically — your full history is preserved
- To reset: delete `data/nutrition.db` (or specific rows)
