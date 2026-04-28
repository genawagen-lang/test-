# Food Image Analysis Workflow

## Objective
Analyze a food photo and return accurate, structured nutrition data.

## Inputs
- Food photo (JPEG/PNG, sent via Telegram)
- User's telegram_id

## Tools
- `tools/food_analyzer.py` — Gemini Flash vision analysis
- `tools/nutrition_lookup.py` — USDA FoodData Central enrichment

## Process

### Step 1: Gemini Analysis
- Resize image if > 3.5MB (Pillow)
- Send to `gemini-2.0-flash` with structured JSON prompt
- Receive: list of foods with estimated calories, protein, carbs, fat, fiber, confidence

### Step 2: USDA Enrichment
- Search each identified food in USDA FoodData Central
- If match found and within 30% of Gemini's estimate → use USDA values (marked `source: usda`)
- If match found but differs significantly → keep Gemini estimate (marked `source: gemini`)
- If no match → keep Gemini estimate (marked `source: gemini`)
- All lookups run in parallel via `asyncio.gather`

### Step 3: Response
- Format nutrition breakdown per food item
- Show source tag (USDA verified vs estimate)
- Flag low-confidence items (confidence < 0.5)
- Show running daily total

## Expected Output
```
✅ Logged: Grilled chicken and rice bowl

Grilled chicken breast (150g)
  320 kcal | 42g protein | 0g carbs | 16g fat  [✓ USDA]

Steamed white rice (200g)
  260 kcal | 5g protein | 58g carbs | 0g fat  [✓ USDA]

Meal total: 580 kcal | 47g protein | 58g carbs | 16g fat
Today so far: 1,230 kcal across 2 meal(s)
```

## Edge Cases

| Situation | Handling |
|-----------|----------|
| No food detected | Return "I couldn't identify any food — please send a clear photo" |
| Image > 3.5MB | Auto-resize with Pillow before sending |
| Gemini rate limit (429) | Return "Daily API limit reached. Try again tomorrow." |
| USDA not found | Keep Gemini estimate, mark as `source: gemini` |
| Multiple identical items | Each logged as separate nutrition entry |
| Drinks (coffee, juice) | Gemini handles these — USDA enriches if available |
| Packaged food with label | Gemini reads labels when visible |

## Rate Limits
- **Gemini Free**: 15 RPM, 250 requests/day — sufficient for 3-5 meals/day
- **USDA**: 1,000 requests/hour — effectively unlimited for personal use

## Known Issues / Learnings
- Portion size estimation is inherently approximate (±20-30%)
- Mixed dishes (curries, stews) are harder to estimate accurately
- Poor lighting significantly reduces confidence
- Recommend: take photos in good light, close up
