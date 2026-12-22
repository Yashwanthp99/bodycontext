"""The fixed meal list, and how older free-form meal names map onto it."""
import re

MEALS = ["Breakfast", "Brunch", "Morning snack", "Lunch", "Evening snack", "Dinner", "Night snack"]
_BY_LOWER = {m.lower(): m for m in MEALS}
MAIN = ("Breakfast", "Brunch", "Lunch", "Dinner")


def canonical(name):
    """A meal name that clearly says which meal it is -> that meal; anything vague -> None."""
    n = re.sub(r"\s+", " ", (name or "").strip().lower())
    if not n:
        return None
    if n in _BY_LOWER:
        return _BY_LOWER[n]
    if n in ("snack", "snacks"):
        return None
    if "brunch" in n:
        return "Brunch"
    if "night" in n:
        return "Night snack"
    if "breakfast" in n:
        return "Breakfast"
    if "morning" in n:
        return "Morning snack"
    if "evening" in n or "afternoon" in n:
        return "Evening snack"
    lunch, dinner = "lunch" in n, "dinner" in n
    if lunch and not dinner:
        return "Lunch"
    if dinner and not lunch:
        return "Dinner"
    return None


def _kind(name):
    n = (name or "").lower()
    if re.search(r"\b(side|oil|topping|condiment|ingredient|accompaniment|dairy)\b", n):
        return "side"
    if re.search(r"\b(snack|dessert|beverage|drink|coffee|tea|supplement|shake|sweet|milk)\b", n):
        return "snack"
    if re.search(r"\b(meal|restaurant|prepped|potluck|lunch|dinner)\b", n):
        return "main"
    return "snack"


def assign_day(names):
    """Map one day's meal names, in the order they were logged, onto MEALS.

    Clear names map directly. Then generic "meals" become lunch or dinner, and with those as
    landmarks, snacks and drinks go to the snack slot they fall in (or join a meal when listed in
    the middle of it) and sides join the meal before them.
    """
    out = [canonical(n) for n in names]
    kinds = [None if m else _kind(n) for n, m in zip(names, out)]

    # 1) Generic meals -> lunch or dinner, around the clear ones.
    for i, k in enumerate(kinds):
        if k != "main":
            continue
        has = set(out)
        first_dinner = next((j for j, m in enumerate(out) if m == "Dinner"), None)
        last_lunch = max((j for j, m in enumerate(out) if m == "Lunch"), default=None)
        if first_dinner is not None and i > first_dinner:
            out[i] = "Dinner"
        elif last_lunch is not None and i > last_lunch and (first_dinner is None or i < first_dinner) and \
                any(kk in ("snack", None) and j > last_lunch and j < i and out[j] not in ("Lunch",) for j, kk in enumerate(kinds)):
            out[i] = "Dinner"  # a second meal after lunch with something in between
        elif "Lunch" not in has or (last_lunch is not None and i < last_lunch) or first_dinner is not None:
            out[i] = "Lunch"
        else:
            out[i] = "Dinner"

    # 2) Snacks and sides, with every meal now placed.
    mains = [(i, m) for i, m in enumerate(out) if m in MAIN]
    for i, k in enumerate(kinds):
        if k not in ("snack", "side"):
            continue
        before = next((m for j, m in reversed(mains) if j < i), None)
        after = next((m for j, m in mains if j > i), None)
        if k == "side":
            out[i] = before or after or "Dinner"
        elif before and after == before:
            out[i] = before  # listed in the middle of a meal: part of it
        elif before is None:
            out[i] = after if after in ("Breakfast", "Brunch") else "Evening snack" if after == "Dinner" else "Morning snack"
        elif before in ("Breakfast", "Brunch"):
            out[i] = "Morning snack"
        elif before == "Lunch":
            out[i] = "Evening snack"
        else:
            out[i] = "Night snack"
    return out


def normalize(name):
    """For new entries: accept the fixed names (any case) or a clear older name; reject anything else."""
    m = canonical(name)
    if m:
        return m
    raise ValueError("Pick a meal: " + ", ".join(MEALS))
