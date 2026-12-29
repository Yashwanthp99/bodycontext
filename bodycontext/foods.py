"""Validation for one logged food item, shared by the API and Quick Add ranking."""

MACROS = ("kcal", "protein_g", "carbs_g", "fat_g")
OPTIONAL_NUTRIENTS = ("fiber_g", "sugar_g", "sodium_mg")
NUMBER_FIELDS = MACROS + OPTIONAL_NUTRIENTS
STATUSES = ("Consumed", "Planned", "Skipped")
SOURCES = ("label", "estimate", "usual", "manual")
from .meal_ai import clean_sources
from .meals import MEALS, normalize as normalize_meal

DEFAULT_MEALS = MEALS


def clean_item(item):
    """Validate one food item coming from the phone before it is stored."""
    if not isinstance(item, dict):
        raise ValueError("Each item must be an object")
    food = str(item.get("food", "")).strip()
    if not food or len(food) > 200:
        raise ValueError("Each item needs a food name (up to 200 characters)")
    status = str(item.get("status") or "Consumed").strip().title()
    if status not in STATUSES:
        raise ValueError(f"Status must be one of {', '.join(STATUSES)}")
    out = {"food": food, "status": status,
           "meal": normalize_meal(str(item.get("meal") or "")),
           "quantity": str(item.get("quantity") or "").strip()[:100]}
    for key in NUMBER_FIELDS:
        value = item.get(key)
        if value is None or value == "":
            out[key] = None
            continue
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{key} must be a number") from None
        if not 0 <= value < 100000:
            raise ValueError(f"{key} must be between 0 and 100000")
        out[key] = round(value, 1)
    if out["status"] == "Consumed" and (out["kcal"] is None or out["protein_g"] is None):
        raise ValueError(f"{food}: calories and protein are required for consumed food")
    out["notes"] = str(item.get("notes") or "").strip()[:400]
    out["source"] = item.get("source") if item.get("source") in SOURCES else "manual"
    out["sources"] = clean_sources(item.get("sources"))  # pages the AI took the numbers from
    factor = item.get("factor")
    if out["source"] == "usual" and isinstance(factor, (int, float)) and factor not in (1, 1.0) and 0 < factor < 20:
        # Quick Add ranking keeps your normal portion; a one-off "× 2" mustn't redefine it.
        out["notes"] = (f"(your usual × {factor:g}) " + out["notes"]).strip()[:400]
    return out


def day_totals(entries):
    consumed = [e for e in entries if e.get("status", "Consumed").casefold() == "consumed"]
    return {k: round(sum(e.get(k) or 0 for e in consumed), 1) for k in NUMBER_FIELDS}
