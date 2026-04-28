# Setup and Deployment

## Objective
Get the Nutrition Tracker Bot running on your machine so you can use it from Telegram.

## Required API Keys (all free)

### 1. Telegram Bot Token
1. Open Telegram and search for `@BotFather`
2. Send `/newbot`
3. Choose a name (e.g., "My Nutrition Tracker")
4. Choose a username ending in `bot` (e.g., `my_nutrition_bot`)
5. Copy the token BotFather gives you

### 2. Google Gemini API Key
1. Go to https://aistudio.google.com/apikey
2. Sign in with your Google account
3. Click "Create API Key"
4. Copy the key
- Free tier: 15 requests/min, 250 requests/day (Gemini 2.0 Flash)
- Plenty for personal use (3-5 meals/day = 3-5 requests)

### 3. USDA FoodData Central API Key (optional but recommended)
1. Go to https://fdc.nal.usda.gov/api-key-signup
2. Enter your email and get an instant API key
3. Free: 1,000 requests/hour
- Without this key, the bot still works but uses only Gemini estimates

## Configuration

Edit `.env` in the project root:

```
TELEGRAM_BOT_TOKEN=your_telegram_bot_token
GEMINI_API_KEY=your_gemini_api_key
USDA_API_KEY=your_usda_api_key

# Optional: change summary time (24h format, default = 9 PM)
DAILY_SUMMARY_HOUR=21
DAILY_SUMMARY_MINUTE=0

# Optional: change default goals
DEFAULT_CALORIE_GOAL=2000
DEFAULT_PROTEIN_GOAL=150
DEFAULT_CARBS_GOAL=250
DEFAULT_FAT_GOAL=65
```

## Install Dependencies

```bash
pip install -r requirements.txt
```

## Run the Bot

```bash
python tools/run_bot.py
```

You should see:
```
🗄️  Initializing database...
✅ Database ready
📅 Nightly summary jobs scheduled
🤖 Bot is running! Open Telegram and message your bot.
   Press Ctrl+C to stop.
```

## First Use

1. Open Telegram on your phone
2. Search for your bot by its username
3. Send `/start`
4. Send a photo of your food — the bot will analyze and log it

## Keep the Bot Running

To keep the bot running while you close your terminal, use one of these:

**Option A: Windows Task Scheduler** (runs on startup)
- Create a task that runs `python tools/run_bot.py` at login

**Option B: Run minimized in background**
- Just leave the terminal window open (minimize it)

**Option C: Cloud VM (always on)**
- Deploy to a free-tier cloud VM (Oracle Cloud Free Tier, or a $5/mo DigitalOcean droplet)
- Run with `nohup python tools/run_bot.py &`

## Troubleshooting

| Error | Fix |
|-------|-----|
| `TELEGRAM_BOT_TOKEN not set` | Add token to `.env` |
| `GEMINI_API_KEY not set` | Add Gemini key to `.env` |
| `Daily API limit reached` | You've used 250 free Gemini requests today. Wait until midnight (Pacific time) |
| Bot doesn't respond | Make sure `run_bot.py` is still running in your terminal |
| `ModuleNotFoundError` | Run `pip install -r requirements.txt` again |
