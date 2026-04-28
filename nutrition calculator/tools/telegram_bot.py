"""
Telegram bot handlers for the nutrition tracker.
Wires together food analysis, USDA lookup, database, and scheduling.
"""

import os
import io
from datetime import date, time as dtime

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from telegram.constants import ChatAction

from tools.database import (
    get_or_create_user,
    get_user,
    update_user_goals,
    insert_meal,
    insert_nutrition_entry,
    delete_last_meal,
    get_today_meals,
    get_today_totals,
    get_week_history,
    get_date_totals,
    save_daily_summary,
    get_all_active_users,
    init_db,
)
from tools.food_analyzer import analyze_food_image
from tools.nutrition_lookup import enrich_nutrition_data
from tools.daily_summary import generate_daily_summary

SUMMARY_HOUR = int(os.getenv("DAILY_SUMMARY_HOUR", 21))
SUMMARY_MINUTE = int(os.getenv("DAILY_SUMMARY_MINUTE", 0))


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def _fmt_nutrition_response(enriched_foods: list[dict], totals: dict,
                             meal_description: str) -> str:
    """Format the nutrition response after logging a meal."""
    lines = [f"✅ <b>Logged: {meal_description}</b>\n"]

    for food in enriched_foods:
        name = food["food_name"]
        size = food.get("serving_size", "")
        cal = food["calories"]
        prot = food["protein_g"]
        carb = food["carbs_g"]
        fat = food["fat_g"]
        src = "✓ USDA" if food.get("source") == "usda" else "~ est."
        conf = food.get("confidence", 1.0)
        conf_note = " ⚠️ low confidence" if conf < 0.5 else ""

        lines.append(
            f"<b>{name}</b> ({size}){conf_note}\n"
            f"  {cal:.0f} kcal | {prot:.0f}g protein | "
            f"{carb:.0f}g carbs | {fat:.0f}g fat  [{src}]"
        )

    total_cal = sum(f["calories"] for f in enriched_foods)
    total_prot = sum(f["protein_g"] for f in enriched_foods)
    total_carb = sum(f["carbs_g"] for f in enriched_foods)
    total_fat = sum(f["fat_g"] for f in enriched_foods)

    lines.append(
        f"\n<b>Meal total:</b> {total_cal:.0f} kcal | "
        f"{total_prot:.0f}g protein | {total_carb:.0f}g carbs | {total_fat:.0f}g fat"
    )

    # Running daily total
    day_cal = totals.get("calories", 0)
    lines.append(f"<b>Today so far:</b> {day_cal:.0f} kcal across {totals.get('meal_count', 0)} meal(s)")

    return "\n".join(lines)


def _fmt_today(totals: dict, meal_rows: list[dict], goals: dict) -> str:
    """Format /today response."""
    cal = totals["calories"]
    cal_goal = goals["calorie_goal"]
    cal_pct = (cal / cal_goal * 100) if cal_goal > 0 else 0

    if totals["meal_count"] == 0:
        return "No meals logged today yet. Send me a food photo to get started! 📸"

    # Group by meal type
    from collections import defaultdict
    groups: dict[str, list] = defaultdict(list)
    seen: set = set()
    for row in meal_rows:
        key = (row["meal_type"], row["food_name"])
        if key not in seen:
            seen.add(key)
            groups[row["meal_type"].capitalize()].append(row["food_name"])

    meal_lines = []
    for meal_type, foods in groups.items():
        meal_lines.append(f"  • <b>{meal_type}</b>: {', '.join(foods)}")

    lines = [
        "📊 <b>Today's Nutrition</b>",
        "",
        "<b>Meals:</b>",
        *meal_lines,
        "",
        "<b>Totals:</b>",
        f"  🔥 Calories: <b>{cal:.0f}</b> / {cal_goal:.0f} kcal ({cal_pct:.0f}%)",
        f"  💪 Protein:  <b>{totals['protein']:.0f}g</b> / {goals['protein_goal']:.0f}g",
        f"  🍞 Carbs:    <b>{totals['carbs']:.0f}g</b> / {goals['carbs_goal']:.0f}g",
        f"  🥑 Fat:      <b>{totals['fat']:.0f}g</b> / {goals['fat_goal']:.0f}g",
        f"  🥦 Fiber:    <b>{totals.get('fiber', 0):.0f}g</b>",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Register user and send welcome message."""
    tg_user = update.effective_user
    user = await get_or_create_user(tg_user.id, tg_user.username)

    await update.message.reply_text(
        f"👋 Hey {tg_user.first_name}! I'm your personal nutrition tracker.\n\n"
        "<b>How to use me:</b>\n"
        "📸 Send a photo of your food → I'll analyze and log it\n\n"
        "<b>Commands:</b>\n"
        "/today — see today's meals and totals\n"
        "/goals — set your daily nutrition goals\n"
        "/history — last 7 days overview\n"
        "/undo — delete your last logged meal\n"
        "/help — show this message\n\n"
        f"Your default goals: <b>{user['calorie_goal']:.0f} kcal</b>, "
        f"<b>{user['protein_goal']:.0f}g protein</b>, "
        f"<b>{user['carbs_goal']:.0f}g carbs</b>, "
        f"<b>{user['fat_goal']:.0f}g fat</b>\n\n"
        "Use <code>/goals 2000 150 250 65</code> to update them.\n\n"
        "🌙 I'll send you a daily summary every evening. Let's go!",
        parse_mode="HTML",
    )

    # Schedule this user's nightly summary
    _schedule_user_summary(context.application, tg_user.id)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📖 <b>Nutrition Tracker Help</b>\n\n"
        "📸 <b>Send a food photo</b> — I'll identify the food and log the nutrition\n\n"
        "<b>Commands:</b>\n"
        "/today — today's meals + running totals\n"
        "/goals [cal] [protein] [carbs] [fat] — update daily goals\n"
        "  Example: <code>/goals 2000 150 250 65</code>\n"
        "/history — last 7 days overview\n"
        "/undo — remove your last logged meal\n"
        "/summary — trigger today's summary now\n"
        "/help — show this message",
        parse_mode="HTML",
    )


async def today_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show today's meals and running totals."""
    tg_id = update.effective_user.id
    user = await get_or_create_user(tg_id, update.effective_user.username)
    totals = await get_today_totals(tg_id)
    meal_rows = await get_today_meals(tg_id)
    msg = _fmt_today(totals, meal_rows, user)
    await update.message.reply_text(msg, parse_mode="HTML")


async def goals_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Update daily nutrition goals. Usage: /goals cal protein carbs fat"""
    tg_id = update.effective_user.id
    args = context.args

    if not args:
        user = await get_user(tg_id)
        if not user:
            user = await get_or_create_user(tg_id, update.effective_user.username)
        await update.message.reply_text(
            f"Your current goals:\n"
            f"  🔥 Calories: <b>{user['calorie_goal']:.0f} kcal</b>\n"
            f"  💪 Protein:  <b>{user['protein_goal']:.0f}g</b>\n"
            f"  🍞 Carbs:    <b>{user['carbs_goal']:.0f}g</b>\n"
            f"  🥑 Fat:      <b>{user['fat_goal']:.0f}g</b>\n\n"
            "To update: <code>/goals 2000 150 250 65</code>",
            parse_mode="HTML",
        )
        return

    if len(args) < 4:
        await update.message.reply_text(
            "Please provide all 4 values: <code>/goals calories protein carbs fat</code>\n"
            "Example: <code>/goals 2000 150 250 65</code>",
            parse_mode="HTML",
        )
        return

    try:
        cal, prot, carbs, fat = float(args[0]), float(args[1]), float(args[2]), float(args[3])
    except ValueError:
        await update.message.reply_text("All values must be numbers. Example: <code>/goals 2000 150 250 65</code>", parse_mode="HTML")
        return

    await update_user_goals(tg_id, cal, prot, carbs, fat)
    await update.message.reply_text(
        f"✅ Goals updated!\n"
        f"  🔥 Calories: <b>{cal:.0f} kcal</b>\n"
        f"  💪 Protein:  <b>{prot:.0f}g</b>\n"
        f"  🍞 Carbs:    <b>{carbs:.0f}g</b>\n"
        f"  🥑 Fat:      <b>{fat:.0f}g</b>",
        parse_mode="HTML",
    )


async def history_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show last 7 days overview."""
    tg_id = update.effective_user.id
    await get_or_create_user(tg_id, update.effective_user.username)
    rows = await get_week_history(tg_id)

    if not rows:
        await update.message.reply_text("No meal history yet. Send me a food photo to start! 📸")
        return

    lines = ["📅 <b>Last 7 Days</b>\n"]
    for row in rows:
        lines.append(
            f"<b>{row['date']}</b>: {row['calories']:.0f} kcal | "
            f"{row['protein']:.0f}g protein | {row['meal_count']} meal(s)"
        )
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def undo_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Delete the last logged meal."""
    tg_id = update.effective_user.id
    result = await delete_last_meal(tg_id)
    if result:
        await update.message.reply_text(f"🗑️ Deleted last meal: {result}")
    else:
        await update.message.reply_text("No meals to undo.")


async def summary_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manually trigger today's summary."""
    tg_id = update.effective_user.id
    await get_or_create_user(tg_id, update.effective_user.username)
    msg, _ = await generate_daily_summary(tg_id)
    await update.message.reply_text(msg, parse_mode="HTML")


# ---------------------------------------------------------------------------
# Photo handler — the core flow
# ---------------------------------------------------------------------------

async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Analyze food photo and log the meal."""
    tg_user = update.effective_user
    tg_id = tg_user.id

    # Show typing indicator
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)

    # Get the highest resolution photo
    photo = update.message.photo[-1]
    photo_file = await photo.get_file()
    image_bytes = await photo_file.download_as_bytearray()
    image_bytes = bytes(image_bytes)

    # Acknowledge receipt while processing
    processing_msg = await update.message.reply_text("🔍 Analyzing your meal...")

    try:
        # Step 1: Gemini analysis
        result = await analyze_food_image(image_bytes)
        foods = result.get("foods", [])
        meal_desc = result.get("meal_description", "Meal")
        raw_response = result.get("_raw_response", "")

        if not foods:
            await processing_msg.edit_text(
                "🤔 I couldn't identify any food in that photo. "
                "Please send a clear, well-lit photo of your food."
            )
            return

        # Step 2: USDA enrichment
        enriched_foods = await enrich_nutrition_data(foods)

        # Step 3: Save to database
        user = await get_or_create_user(tg_id, tg_user.username)
        meal_id = await insert_meal(tg_id, raw_gemini_response=raw_response)

        for food in enriched_foods:
            await insert_nutrition_entry(
                meal_id=meal_id,
                food_name=food["food_name"],
                serving_size=food.get("serving_size", ""),
                calories=food["calories"],
                protein_g=food["protein_g"],
                carbs_g=food["carbs_g"],
                fat_g=food["fat_g"],
                fiber_g=food.get("fiber_g", 0),
                source=food.get("source", "gemini"),
                usda_fdc_id=food.get("usda_fdc_id"),
                confidence=food.get("confidence", 0.5),
            )

        # Step 4: Get updated daily totals
        totals = await get_today_totals(tg_id)

        # Step 5: Format and send response
        response = _fmt_nutrition_response(enriched_foods, totals, meal_desc)

        # Warn about low-confidence items
        low_conf = [f["food_name"] for f in enriched_foods if f.get("confidence", 1) < 0.5]
        if low_conf:
            response += f"\n\n⚠️ <i>Low confidence on: {', '.join(low_conf)}. Use /undo if incorrect.</i>"

        await processing_msg.edit_text(response, parse_mode="HTML")

    except RuntimeError as e:
        await processing_msg.edit_text(f"❌ {str(e)}")
    except Exception as e:
        await processing_msg.edit_text(
            "❌ Something went wrong analyzing your photo. Please try again."
        )
        raise  # Re-raise so it appears in logs


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle plain text messages."""
    text = update.message.text.lower()
    if any(w in text for w in ["today", "ate", "calories", "eat"]):
        await today_command(update, context)
    else:
        await update.message.reply_text(
            "📸 Send me a photo of your food to log it!\n\n"
            "Or use /help to see all commands."
        )


# ---------------------------------------------------------------------------
# Scheduled jobs
# ---------------------------------------------------------------------------

async def _send_nightly_summary_job(context: ContextTypes.DEFAULT_TYPE):
    """Job callback — sends nightly summary to one user."""
    tg_id = context.job.data["telegram_id"]
    user = await get_user(tg_id)
    if not user:
        return

    msg, totals = await generate_daily_summary(tg_id)
    await context.bot.send_message(chat_id=tg_id, text=msg, parse_mode="HTML")

    # Save to database
    from tools.database import save_daily_summary
    today = date.today().isoformat()
    await save_daily_summary(user["id"], today, totals, msg)


def _schedule_user_summary(app: Application, telegram_id: int):
    """Schedule (or re-schedule) the nightly summary for one user."""
    job_name = f"summary_{telegram_id}"
    # Remove existing job if any
    existing = app.job_queue.get_jobs_by_name(job_name)
    for job in existing:
        job.schedule_removal()

    app.job_queue.run_daily(
        _send_nightly_summary_job,
        time=dtime(hour=SUMMARY_HOUR, minute=SUMMARY_MINUTE),
        name=job_name,
        data={"telegram_id": telegram_id},
    )


async def schedule_all_existing_users(app: Application):
    """On startup, schedule summaries for all users who have previously used the bot."""
    users = await get_all_active_users()
    for user in users:
        _schedule_user_summary(app, user["telegram_id"])


# ---------------------------------------------------------------------------
# Application factory
# ---------------------------------------------------------------------------

def build_application(token: str) -> Application:
    """Build and configure the Telegram Application with all handlers."""
    app = Application.builder().token(token).build()

    # Commands
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("today", today_command))
    app.add_handler(CommandHandler("goals", goals_command))
    app.add_handler(CommandHandler("history", history_command))
    app.add_handler(CommandHandler("undo", undo_command))
    app.add_handler(CommandHandler("summary", summary_command))

    # Photo and text
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    return app
