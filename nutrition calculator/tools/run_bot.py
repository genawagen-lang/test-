"""
Entry point for the Nutrition Tracker Bot.
Run this file to start the bot: python tools/run_bot.py
"""

import asyncio
import os
import sys

# Fix Windows terminal encoding for unicode characters
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Add project root to path so imports work from any directory
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

from tools.database import init_db
from tools.telegram_bot import build_application, schedule_all_existing_users

REQUIRED_VARS = {
    "TELEGRAM_BOT_TOKEN": "Telegram Bot Token (get from @BotFather)",
    "GEMINI_API_KEY": "Google Gemini API Key (https://aistudio.google.com/apikey)",
}

OPTIONAL_VARS = {
    "USDA_API_KEY": "USDA FoodData Central API Key (https://fdc.nal.usda.gov/api-key-signup) — optional but improves accuracy",
}


def validate_env():
    """Check all required environment variables are set."""
    missing = []
    for var, description in REQUIRED_VARS.items():
        if not os.getenv(var):
            missing.append(f"  {var}: {description}")

    if missing:
        print("❌ Missing required environment variables in .env:\n")
        print("\n".join(missing))
        print("\nAdd them to your .env file and try again.")
        sys.exit(1)

    for var, description in OPTIONAL_VARS.items():
        if not os.getenv(var):
            print(f"⚠️  Optional: {var} not set — {description}")


async def main():
    validate_env()

    # Initialize database
    print("🗄️  Initializing database...")
    await init_db()
    print("✅ Database ready")

    # Build bot
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    app = build_application(token)

    # Schedule summaries for existing users
    async with app:
        await schedule_all_existing_users(app)
        print("📅 Nightly summary jobs scheduled")
        print(f"🤖 Bot is running! Open Telegram and message your bot.")
        print("   Press Ctrl+C to stop.\n")
        await app.start()
        await app.updater.start_polling(drop_pending_updates=True)

        # Run until interrupted
        try:
            await asyncio.Event().wait()
        except (KeyboardInterrupt, SystemExit):
            print("\n🛑 Shutting down...")
        finally:
            await app.updater.stop()
            await app.stop()


if __name__ == "__main__":
    asyncio.run(main())
