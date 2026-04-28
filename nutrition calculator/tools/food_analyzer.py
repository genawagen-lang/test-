"""
Food image analysis using Google Gemini Flash (free tier).
Sends food photos to Gemini, gets structured nutrition estimates back.
"""

import io
import json
import os
import re

from dotenv import load_dotenv
from google import genai
from google.genai import types
from PIL import Image

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# Model fallback chain — tries each model in order if the previous one is rate-limited
MODEL_CHAIN = [
    "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-flash-lite-latest",
]
MAX_IMAGE_SIZE_MB = 3.5

ANALYSIS_PROMPT = """You are a professional nutritionist. Analyze this image — it could be:
- A photo of actual food/meal
- A screenshot of a food/supplement product label or website
- A nutrition facts panel

For supplement products (protein powder, etc.), use the PER SERVING values from the label. If no label is visible, estimate based on the product name.

For each food or supplement item found, provide:
1. food_name: Specific name (e.g., "Tesla ISO Zero 100 - Whey Isolate" or "grilled chicken breast")
2. serving_size: Serving size shown on label, or your best portion estimate
3. calories: Calories for that serving
4. protein_g: Grams of protein
5. carbs_g: Grams of carbohydrates
6. fat_g: Grams of fat
7. fiber_g: Grams of fiber
8. confidence: Your confidence (0.0 to 1.0)

Return ONLY valid JSON, no markdown, no explanation:
{
  "foods": [
    {
      "food_name": "string",
      "serving_size": "string",
      "calories": number,
      "protein_g": number,
      "carbs_g": number,
      "fat_g": number,
      "fiber_g": number,
      "confidence": number
    }
  ],
  "meal_description": "Brief one-line description"
}

If no food or supplement is identifiable, return:
{"foods": [], "meal_description": "No food detected in image"}
"""


def _resize_image(image_bytes: bytes, max_size_mb: float = MAX_IMAGE_SIZE_MB) -> bytes:
    """Resize image if it exceeds the max size limit."""
    if len(image_bytes) <= max_size_mb * 1024 * 1024:
        return image_bytes

    img = Image.open(io.BytesIO(image_bytes))
    quality = 85
    while True:
        buffer = io.BytesIO()
        if img.mode == "RGBA":
            img = img.convert("RGB")
        img.save(buffer, format="JPEG", quality=quality)
        result = buffer.getvalue()
        if len(result) <= max_size_mb * 1024 * 1024 or quality <= 20:
            return result
        quality -= 10
        # Also reduce dimensions if quality alone isn't enough
        if quality <= 50:
            w, h = img.size
            img = img.resize((w // 2, h // 2), Image.LANCZOS)


def _parse_gemini_response(response_text: str) -> dict:
    """Parse Gemini's JSON response with fallbacks."""
    # Try direct JSON parse
    try:
        return json.loads(response_text)
    except json.JSONDecodeError:
        pass

    # Try extracting JSON from markdown code blocks
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", response_text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # Try finding any JSON object in the text
    match = re.search(r"\{.*\}", response_text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass

    raise ValueError(f"Could not parse Gemini response as JSON: {response_text[:200]}")


def _validate_food_entry(food: dict) -> dict:
    """Ensure all required fields exist and are numeric."""
    return {
        "food_name": str(food.get("food_name", "Unknown food")),
        "serving_size": str(food.get("serving_size", "1 serving")),
        "calories": float(food.get("calories", 0)),
        "protein_g": float(food.get("protein_g", 0)),
        "carbs_g": float(food.get("carbs_g", 0)),
        "fat_g": float(food.get("fat_g", 0)),
        "fiber_g": float(food.get("fiber_g", 0)),
        "confidence": float(food.get("confidence", 0.5)),
    }


async def analyze_food_image(image_bytes: bytes, mime_type: str = "image/jpeg") -> dict:
    """
    Analyze a food image using Gemini Flash.

    Args:
        image_bytes: Raw image data
        mime_type: MIME type of the image

    Returns:
        dict with "foods" list and "meal_description" string

    Raises:
        ValueError: If image cannot be analyzed
        RuntimeError: If Gemini API fails
    """
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY not set in .env file")

    # Resize if needed
    image_bytes = _resize_image(image_bytes)

    # Call Gemini — try each model in the fallback chain
    client = genai.Client(api_key=GEMINI_API_KEY)
    last_error = None
    response = None

    for model in MODEL_CHAIN:
        try:
            response = client.models.generate_content(
                model=model,
                contents=[
                    types.Content(parts=[
                        types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                        types.Part.from_text(text=ANALYSIS_PROMPT),
                    ])
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                ),
            )
            break  # success — stop trying models
        except Exception as e:
            error_msg = str(e)
            if "429" in error_msg or "RESOURCE_EXHAUSTED" in error_msg or "404" in error_msg or "NOT_FOUND" in error_msg:
                last_error = error_msg
                continue  # try next model
            raise RuntimeError(f"Gemini API error: {error_msg}")

    if response is None:
        raise RuntimeError(
            "All Gemini models are rate-limited right now. "
            "Wait a minute and try again, or check your API quota at https://aistudio.google.com."
        )

    # Parse response
    raw_text = response.text
    result = _parse_gemini_response(raw_text)

    # Validate each food entry
    if "foods" in result:
        result["foods"] = [_validate_food_entry(f) for f in result["foods"]]
    else:
        result = {"foods": [], "meal_description": "Could not identify foods"}

    if "meal_description" not in result:
        result["meal_description"] = "Meal analyzed"

    # Attach raw response for debugging
    result["_raw_response"] = raw_text

    return result
