"""
USDA FoodData Central API integration.
Cross-references Gemini's food identifications with verified nutrition data.
"""

import asyncio
import os
import re

import httpx
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

USDA_API_KEY = os.getenv("USDA_API_KEY")
USDA_BASE_URL = "https://api.nal.usda.gov/fdc/v1"

# USDA nutrient IDs
NUTRIENT_IDS = {1008: "calories", 1003: "protein_g", 1005: "carbs_g", 1004: "fat_g", 1079: "fiber_g"}

# Common serving size estimates in grams
SERVING_ESTIMATES = {
    "cup": 240, "tablespoon": 15, "tbsp": 15, "teaspoon": 5, "tsp": 5,
    "slice": 30, "piece": 100, "medium": 150, "large": 200, "small": 100,
    "handful": 30, "bowl": 300, "plate": 400, "oz": 28.35, "ounce": 28.35,
}


def _estimate_grams(serving_size: str) -> float | None:
    """Parse a serving size string into estimated grams."""
    if not serving_size:
        return None
    text = serving_size.lower().strip()

    match = re.search(r"(\d+\.?\d*)\s*(?:g|grams?)\b", text)
    if match:
        return float(match.group(1))

    match = re.search(r"(\d+\.?\d*)\s*(?:ml|milliliters?)\b", text)
    if match:
        return float(match.group(1))

    match = re.search(r"(\d+\.?\d*)\s+(\w+)", text)
    if match:
        amount, unit = float(match.group(1)), match.group(2)
        if unit in SERVING_ESTIMATES:
            return amount * SERVING_ESTIMATES[unit]

    for unit, grams in SERVING_ESTIMATES.items():
        if unit in text:
            m = re.search(r"(\d+\.?\d*)\s*" + re.escape(unit), text)
            if m:
                return float(m.group(1)) * grams
            return grams

    return None


def _extract_nutrient(food_nutrients: list, nutrient_id: int) -> float:
    """Extract a specific nutrient value from USDA's nutrient array."""
    for n in food_nutrients:
        nid = n.get("nutrientId") or n.get("nutrient", {}).get("id")
        if nid == nutrient_id:
            return float(n.get("value", 0))
    return 0.0


async def search_usda(query: str) -> list[dict]:
    """Search USDA FoodData Central. Returns top 5 results."""
    if not USDA_API_KEY:
        return []
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            r = await client.get(
                f"{USDA_BASE_URL}/foods/search",
                params={"query": query, "api_key": USDA_API_KEY,
                        "pageSize": 5, "dataType": "Foundation,SR Legacy"},
            )
            r.raise_for_status()
            return r.json().get("foods", [])
        except Exception:
            return []


async def lookup_food(food_name: str, serving_size: str = None) -> dict | None:
    """Look up food in USDA, return nutrition scaled to serving size."""
    results = await search_usda(food_name)
    if not results:
        return None

    best = results[0]
    nutrients = best.get("foodNutrients", [])
    grams = _estimate_grams(serving_size) if serving_size else 100
    if grams is None:
        grams = 100
    scale = grams / 100.0

    return {
        "calories": round(_extract_nutrient(nutrients, 1008) * scale, 1),
        "protein_g": round(_extract_nutrient(nutrients, 1003) * scale, 1),
        "carbs_g": round(_extract_nutrient(nutrients, 1005) * scale, 1),
        "fat_g": round(_extract_nutrient(nutrients, 1004) * scale, 1),
        "fiber_g": round(_extract_nutrient(nutrients, 1079) * scale, 1),
        "fdc_id": best.get("fdcId"),
        "estimated_grams": grams,
    }


async def enrich_nutrition_data(gemini_foods: list[dict]) -> list[dict]:
    """
    Cross-reference Gemini estimates with USDA data.
    Uses USDA values when they agree within 30%; otherwise keeps Gemini.
    """
    if not USDA_API_KEY:
        return gemini_foods

    tasks = [lookup_food(f["food_name"], f.get("serving_size")) for f in gemini_foods]
    usda_results = await asyncio.gather(*tasks)

    enriched = []
    for food, usda in zip(gemini_foods, usda_results):
        entry = dict(food)
        if usda is None:
            entry["source"] = "gemini"
            enriched.append(entry)
            continue

        gemini_cal = food.get("calories", 0)
        usda_cal = usda["calories"]

        use_usda = False
        if gemini_cal > 0 and usda_cal > 0:
            diff = abs(gemini_cal - usda_cal) / max(gemini_cal, 1)
            use_usda = diff <= 0.30
        elif usda_cal > 0:
            use_usda = True

        if use_usda:
            entry.update({
                "calories": usda["calories"],
                "protein_g": usda["protein_g"],
                "carbs_g": usda["carbs_g"],
                "fat_g": usda["fat_g"],
                "fiber_g": usda["fiber_g"],
                "source": "usda",
                "usda_fdc_id": usda["fdc_id"],
            })
        else:
            entry["source"] = "gemini"
            entry["usda_fdc_id"] = usda.get("fdc_id")

        enriched.append(entry)

    return enriched
