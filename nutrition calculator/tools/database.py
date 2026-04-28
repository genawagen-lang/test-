"""
Async SQLite database layer for the nutrition tracker.
Handles all persistence: users, meals, nutrition entries, daily summaries.
"""

import os
import aiosqlite
from datetime import datetime, date

DB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
DB_PATH = os.path.join(DB_DIR, "nutrition.db")


async def init_db():
    """Create database tables if they don't exist."""
    os.makedirs(DB_DIR, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER UNIQUE NOT NULL,
                username TEXT,
                calorie_goal REAL DEFAULT 2000,
                protein_goal REAL DEFAULT 150,
                carbs_goal REAL DEFAULT 250,
                fat_goal REAL DEFAULT 65,
                summary_hour INTEGER DEFAULT 21,
                summary_minute INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS meals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                telegram_id INTEGER NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                meal_type TEXT,
                image_path TEXT,
                raw_gemini_response TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );

            CREATE TABLE IF NOT EXISTS nutrition_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                meal_id INTEGER NOT NULL,
                food_name TEXT NOT NULL,
                serving_size TEXT,
                calories REAL DEFAULT 0,
                protein_g REAL DEFAULT 0,
                carbs_g REAL DEFAULT 0,
                fat_g REAL DEFAULT 0,
                fiber_g REAL DEFAULT 0,
                source TEXT DEFAULT 'gemini',
                usda_fdc_id INTEGER,
                confidence REAL DEFAULT 0.0,
                FOREIGN KEY (meal_id) REFERENCES meals(id)
            );

            CREATE TABLE IF NOT EXISTS daily_summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                date DATE NOT NULL,
                total_calories REAL,
                total_protein REAL,
                total_carbs REAL,
                total_fat REAL,
                total_fiber REAL,
                meal_count INTEGER,
                feedback_text TEXT,
                sent_at TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id),
                UNIQUE(user_id, date)
            );
        """)
        await db.commit()


def _detect_meal_type(timestamp: datetime = None) -> str:
    """Auto-detect meal type based on time of day."""
    if timestamp is None:
        timestamp = datetime.now()
    hour = timestamp.hour
    if hour < 10:
        return "breakfast"
    elif hour < 14:
        return "lunch"
    elif hour < 17:
        return "snack"
    else:
        return "dinner"


# --- Users ---

async def get_or_create_user(telegram_id: int, username: str = None) -> dict:
    """Get existing user or create a new one. Returns user dict."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
        )
        row = await cursor.fetchone()
        if row:
            return dict(row)

        await db.execute(
            "INSERT INTO users (telegram_id, username) VALUES (?, ?)",
            (telegram_id, username)
        )
        await db.commit()
        cursor = await db.execute(
            "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
        )
        row = await cursor.fetchone()
        return dict(row)


async def update_user_goals(telegram_id: int, calorie_goal: float,
                            protein_goal: float, carbs_goal: float,
                            fat_goal: float) -> None:
    """Update a user's daily nutrition goals."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """UPDATE users SET calorie_goal = ?, protein_goal = ?,
               carbs_goal = ?, fat_goal = ? WHERE telegram_id = ?""",
            (calorie_goal, protein_goal, carbs_goal, fat_goal, telegram_id)
        )
        await db.commit()


async def get_user(telegram_id: int) -> dict | None:
    """Get user by telegram_id, or None if not found."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


# --- Meals ---

async def insert_meal(telegram_id: int, meal_type: str = None,
                      image_path: str = None,
                      raw_gemini_response: str = None) -> int:
    """Insert a meal and return the meal_id."""
    user = await get_or_create_user(telegram_id)
    if meal_type is None:
        meal_type = _detect_meal_type()

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """INSERT INTO meals (user_id, telegram_id, meal_type, image_path,
               raw_gemini_response) VALUES (?, ?, ?, ?, ?)""",
            (user["id"], telegram_id, meal_type, image_path, raw_gemini_response)
        )
        await db.commit()
        return cursor.lastrowid


async def insert_nutrition_entry(meal_id: int, food_name: str,
                                 serving_size: str, calories: float,
                                 protein_g: float, carbs_g: float,
                                 fat_g: float, fiber_g: float,
                                 source: str = "gemini",
                                 usda_fdc_id: int = None,
                                 confidence: float = 0.0) -> int:
    """Insert a nutrition entry for a meal. Returns entry id."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """INSERT INTO nutrition_entries
               (meal_id, food_name, serving_size, calories, protein_g,
                carbs_g, fat_g, fiber_g, source, usda_fdc_id, confidence)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (meal_id, food_name, serving_size, calories, protein_g,
             carbs_g, fat_g, fiber_g, source, usda_fdc_id, confidence)
        )
        await db.commit()
        return cursor.lastrowid


async def delete_last_meal(telegram_id: int) -> str | None:
    """Delete the most recent meal for a user. Returns meal description or None."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        # Find last meal
        cursor = await db.execute(
            """SELECT m.id, m.meal_type, m.timestamp
               FROM meals m WHERE m.telegram_id = ?
               ORDER BY m.timestamp DESC LIMIT 1""",
            (telegram_id,)
        )
        meal = await cursor.fetchone()
        if not meal:
            return None

        meal_id = meal["id"]
        meal_desc = f"{meal['meal_type']} at {meal['timestamp']}"

        # Get food names for the response
        cursor = await db.execute(
            "SELECT food_name FROM nutrition_entries WHERE meal_id = ?",
            (meal_id,)
        )
        foods = await cursor.fetchall()
        food_names = ", ".join(f["food_name"] for f in foods)

        # Delete entries then meal
        await db.execute("DELETE FROM nutrition_entries WHERE meal_id = ?", (meal_id,))
        await db.execute("DELETE FROM meals WHERE id = ?", (meal_id,))
        await db.commit()

        return f"{meal_desc} ({food_names})" if food_names else meal_desc


# --- Queries ---

async def get_today_meals(telegram_id: int) -> list[dict]:
    """Get all meals for today with their nutrition entries."""
    today = date.today().isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """SELECT m.id, m.meal_type, m.timestamp,
                      ne.food_name, ne.serving_size, ne.calories,
                      ne.protein_g, ne.carbs_g, ne.fat_g, ne.fiber_g, ne.source
               FROM meals m
               JOIN nutrition_entries ne ON ne.meal_id = m.id
               WHERE m.telegram_id = ? AND DATE(m.timestamp) = ?
               ORDER BY m.timestamp ASC""",
            (telegram_id, today)
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


async def get_today_totals(telegram_id: int) -> dict:
    """Get today's nutrition totals."""
    today = date.today().isoformat()
    return await get_date_totals(telegram_id, today)


async def get_date_totals(telegram_id: int, target_date: str) -> dict:
    """Get nutrition totals for a specific date."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """SELECT
                 COALESCE(SUM(ne.calories), 0) as calories,
                 COALESCE(SUM(ne.protein_g), 0) as protein,
                 COALESCE(SUM(ne.carbs_g), 0) as carbs,
                 COALESCE(SUM(ne.fat_g), 0) as fat,
                 COALESCE(SUM(ne.fiber_g), 0) as fiber,
                 COUNT(DISTINCT m.id) as meal_count
               FROM meals m
               JOIN nutrition_entries ne ON ne.meal_id = m.id
               WHERE m.telegram_id = ? AND DATE(m.timestamp) = ?""",
            (telegram_id, target_date)
        )
        row = await cursor.fetchone()
        return dict(row)


async def get_meals_for_date(telegram_id: int, target_date: str) -> list[dict]:
    """Get meals with nutrition for a specific date."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """SELECT m.id, m.meal_type, m.timestamp,
                      ne.food_name, ne.serving_size, ne.calories,
                      ne.protein_g, ne.carbs_g, ne.fat_g, ne.fiber_g, ne.source
               FROM meals m
               JOIN nutrition_entries ne ON ne.meal_id = m.id
               WHERE m.telegram_id = ? AND DATE(m.timestamp) = ?
               ORDER BY m.timestamp ASC""",
            (telegram_id, target_date)
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


async def get_week_history(telegram_id: int) -> list[dict]:
    """Get daily totals for the last 7 days."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """SELECT DATE(m.timestamp) as date,
                 COALESCE(SUM(ne.calories), 0) as calories,
                 COALESCE(SUM(ne.protein_g), 0) as protein,
                 COALESCE(SUM(ne.carbs_g), 0) as carbs,
                 COALESCE(SUM(ne.fat_g), 0) as fat,
                 COUNT(DISTINCT m.id) as meal_count
               FROM meals m
               JOIN nutrition_entries ne ON ne.meal_id = m.id
               WHERE m.telegram_id = ?
                 AND DATE(m.timestamp) >= DATE('now', '-7 days')
               GROUP BY DATE(m.timestamp)
               ORDER BY DATE(m.timestamp) DESC""",
            (telegram_id,)
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


# --- Summary ---

async def save_daily_summary(user_id: int, target_date: str,
                             totals: dict, feedback_text: str) -> None:
    """Save or update a daily summary."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO daily_summaries
               (user_id, date, total_calories, total_protein, total_carbs,
                total_fat, total_fiber, meal_count, feedback_text, sent_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(user_id, date) DO UPDATE SET
                 total_calories = excluded.total_calories,
                 total_protein = excluded.total_protein,
                 total_carbs = excluded.total_carbs,
                 total_fat = excluded.total_fat,
                 total_fiber = excluded.total_fiber,
                 meal_count = excluded.meal_count,
                 feedback_text = excluded.feedback_text,
                 sent_at = CURRENT_TIMESTAMP""",
            (user_id, target_date, totals["calories"], totals["protein"],
             totals["carbs"], totals["fat"], totals["fiber"],
             totals["meal_count"], feedback_text)
        )
        await db.commit()


async def get_all_active_users() -> list[dict]:
    """Get all users who have logged at least one meal."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """SELECT DISTINCT u.* FROM users u
               JOIN meals m ON m.user_id = u.id"""
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]
