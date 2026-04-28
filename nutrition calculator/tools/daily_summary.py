"""
Daily summary generator for the nutrition tracker.
Builds nightly report with totals, goal comparison, and feedback.
"""

from datetime import date
from tools.database import get_user, get_date_totals, get_meals_for_date


def _progress_bar(pct: float, width: int = 10) -> str:
    """Return a simple text progress bar."""
    filled = min(int(pct / 100 * width), width)
    return "█" * filled + "░" * (width - filled)


def _generate_feedback(totals: dict, goals: dict) -> str:
    """Generate personalized feedback based on actual vs goal nutrition."""
    cal = totals["calories"]
    cal_goal = goals["calorie_goal"]
    protein = totals["protein"]
    protein_goal = goals["protein_goal"]
    carbs = totals["carbs"]
    carbs_goal = goals["carbs_goal"]
    fat = totals["fat"]
    fat_goal = goals["fat_goal"]

    lines = []
    cal_pct = (cal / cal_goal * 100) if cal_goal > 0 else 0

    # Calorie feedback
    if cal_pct < 50:
        lines.append(
            f"You only hit {cal_pct:.0f}% of your calorie goal today. "
            "Make sure you're eating enough — undereating consistently can slow your metabolism."
        )
    elif cal_pct < 85:
        deficit = cal_goal - cal
        lines.append(
            f"You were {deficit:.0f} calories under your goal. "
            "A small snack before bed could help if you're still awake!"
        )
    elif cal_pct <= 110:
        lines.append(
            f"Great job — you hit {cal_pct:.0f}% of your calorie goal. Solid day!"
        )
    elif cal_pct <= 130:
        surplus = cal - cal_goal
        lines.append(
            f"You went {surplus:.0f} calories over your goal ({cal_pct:.0f}%). "
            "No worries — just aim to balance it out tomorrow."
        )
    else:
        surplus = cal - cal_goal
        lines.append(
            f"You exceeded your calorie goal by {surplus:.0f} kcal ({cal_pct:.0f}%). "
            "Consider what drove that and plan ahead for tomorrow."
        )

    # Protein feedback
    protein_pct = (protein / protein_goal * 100) if protein_goal > 0 else 0
    if protein_pct < 70:
        lines.append(
            f"Protein was low at {protein:.0f}g ({protein_pct:.0f}% of goal). "
            "Try adding eggs, chicken, Greek yogurt, or legumes to your meals."
        )
    elif protein_pct >= 100:
        lines.append(f"Protein goal crushed — {protein:.0f}g. Great for muscle maintenance!")

    # Macro balance feedback
    total_macros_cal = protein * 4 + carbs * 4 + fat * 9
    if total_macros_cal > 0:
        p_pct = (protein * 4 / total_macros_cal) * 100
        c_pct = (carbs * 4 / total_macros_cal) * 100
        f_pct = (fat * 9 / total_macros_cal) * 100
        if f_pct > 45:
            lines.append(
                f"Fat makes up {f_pct:.0f}% of your calories — a bit high. "
                "Try swapping some fat sources for lean protein or complex carbs."
            )
        if c_pct > 65:
            lines.append(
                f"Carbs are {c_pct:.0f}% of your calories. "
                "Consider balancing with more protein or healthy fats."
            )

    # Fiber feedback
    fiber = totals.get("fiber", 0)
    if fiber < 15:
        lines.append(
            f"Fiber was low ({fiber:.0f}g). Aim for 25-35g/day — "
            "add vegetables, fruit, or whole grains."
        )

    if not lines:
        lines.append("Balanced day overall. Keep up the consistency!")

    return " ".join(lines)


def _group_meals_by_type(meal_rows: list[dict]) -> dict:
    """Group meal rows by meal_type, collecting unique food names."""
    groups: dict[str, list[str]] = {}
    seen: set[tuple] = set()

    for row in meal_rows:
        meal_type = row["meal_type"].capitalize()
        food_name = row["food_name"]
        key = (meal_type, food_name)
        if key not in seen:
            seen.add(key)
            groups.setdefault(meal_type, []).append(food_name)

    return groups


def _format_summary(user: dict, totals: dict, meal_rows: list[dict],
                    feedback: str, target_date: str) -> str:
    """Format the full daily summary message."""
    cal = totals["calories"]
    cal_goal = user["calorie_goal"]
    protein = totals["protein"]
    protein_goal = user["protein_goal"]
    carbs = totals["carbs"]
    carbs_goal = user["carbs_goal"]
    fat = totals["fat"]
    fat_goal = user["fat_goal"]
    fiber = totals.get("fiber", 0)
    meal_count = totals["meal_count"]

    cal_pct = min((cal / cal_goal * 100) if cal_goal > 0 else 0, 100)
    protein_pct = min((protein / protein_goal * 100) if protein_goal > 0 else 0, 100)
    carbs_pct = min((carbs / carbs_goal * 100) if carbs_goal > 0 else 0, 100)
    fat_pct = min((fat / fat_goal * 100) if fat_goal > 0 else 0, 100)

    # Meals section
    meals_section = ""
    if meal_rows:
        groups = _group_meals_by_type(meal_rows)
        meal_lines = []
        for meal_type, foods in groups.items():
            food_str = ", ".join(foods)
            meal_lines.append(f"  • <b>{meal_type}</b>: {food_str}")
        meals_section = "\n".join(meal_lines)
    else:
        meals_section = "  No meals logged today."

    lines = [
        "🌙 <b>Daily Nutrition Summary</b>",
        f"📅 {target_date}",
        "",
        f"<b>Meals Today ({meal_count}):</b>",
        meals_section,
        "",
        "<b>Daily Totals:</b>",
        f"  🔥 Calories:  <b>{cal:.0f}</b> / {cal_goal:.0f} kcal ({cal_pct:.0f}%)",
        f"  {_progress_bar(cal_pct)}",
        f"  💪 Protein:   <b>{protein:.0f}g</b> / {protein_goal:.0f}g ({protein_pct:.0f}%)",
        f"  🍞 Carbs:     <b>{carbs:.0f}g</b> / {carbs_goal:.0f}g ({carbs_pct:.0f}%)",
        f"  🥑 Fat:       <b>{fat:.0f}g</b> / {fat_goal:.0f}g ({fat_pct:.0f}%)",
        f"  🥦 Fiber:     <b>{fiber:.0f}g</b>",
        "",
        f"<b>Feedback:</b>\n{feedback}",
    ]
    return "\n".join(lines)


async def generate_daily_summary(telegram_id: int,
                                 target_date: str = None) -> tuple[str, dict]:
    """
    Generate the daily summary message for a user.

    Returns:
        (message_text, totals_dict)
    """
    if target_date is None:
        target_date = date.today().isoformat()

    user = await get_user(telegram_id)
    if not user:
        return ("No account found. Send /start to set up your tracker.", {})

    totals = await get_date_totals(telegram_id, target_date)
    meal_rows = await get_meals_for_date(telegram_id, target_date)

    if totals["meal_count"] == 0:
        msg = (
            "🌙 <b>Daily Nutrition Summary</b>\n"
            f"📅 {target_date}\n\n"
            "No meals were logged today. Send me a food photo anytime to start tracking!"
        )
        return (msg, totals)

    feedback = _generate_feedback(totals, user)
    msg = _format_summary(user, totals, meal_rows, feedback, target_date)
    return (msg, totals)
