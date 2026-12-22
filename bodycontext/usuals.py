"""Your usual foods, learned from your own log.

Foods you log often are grouped by name (ignoring case, '&' vs 'and', and
plurals). Each keeps the portion and nutrition from the most recent time you
logged it, so a recipe change (e.g. new milk) is picked up automatically.
"""
import re
from collections import Counter
from datetime import date

from .foods import NUMBER_FIELDS


def key(name):
    words = re.sub(r"[^a-z0-9 ]+", " ", name.lower().replace("&", " and ")).split()
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words)


ALIASES = {"supplement": "Protein shake", "protein shake": "Protein shake", "shake": "Protein shake",
           "dinner side": "Dinner", "dessert": "Snack", "snacks": "Snack", "drink": "Beverage", "drinks": "Beverage",
           "meal": "Other", "brunch": "Breakfast"}
HALF_LIFE_DAYS = 7  # something you ate a week ago counts half as much as today


def group_of(meal):
    """'Breakfast / Brunch' -> 'Breakfast', 'Supplement' -> 'Protein shake', '' -> 'Other'."""
    first = re.split(r"[/,&+]", meal or "")[0].strip().lower()
    if not first:
        return "Other"
    return ALIASES.get(first, first[:1].upper() + first[1:])


def build(entries, today, limit=80):
    """Rank by how often you ate it lately: each time counts less the longer ago it was."""
    now = date.fromisoformat(today)
    groups = {}
    for e in entries:
        if e.get("status", "Consumed").casefold() != "consumed" or e.get("kcal") is None or e.get("protein_g") is None:
            continue
        g = groups.setdefault(key(e["food"]), {"count": 0, "score": 0.0, "last": None, "last_scaled": False, "meals": Counter()})
        weight = 0.5 ** (max(0, (now - date.fromisoformat(e["date"])).days) / HALF_LIFE_DAYS)
        g["count"] += 1
        g["score"] += weight
        g["meals"][group_of(e.get("meal"))] += weight
        # Your portion = the latest plain entry; a one-off "usual × 2" doesn't redefine it.
        scaled = "(your usual ×" in (e.get("notes") or "")
        if g["last"] is None or (e["date"] >= g["last"]["date"] and not scaled) or g["last_scaled"]:
            g["last"], g["last_scaled"] = e, scaled
    ranked = sorted(groups.values(), key=lambda g: (g["score"], g["count"], g["last"]["date"]), reverse=True)
    out = []
    for g in ranked:
        if g["count"] < 2:
            continue  # one-offs aren't "usual"
        e = g["last"]
        group = g["meals"].most_common(1)[0][0]
        out.append({"food": e["food"], "quantity": e.get("quantity", ""), "meal": e.get("meal", ""), "group": group, "times": g["count"],
                    "score": round(g["score"], 2),
                    "last_date": e["date"], **{k: e.get(k) for k in NUMBER_FIELDS}})
        if len(out) >= limit:
            break
    return out


def for_prompt(usuals):
    """Compact one-line-per-food text for the AI."""
    def n(v):
        return "?" if v is None else f"{v:g}"
    return "\n".join(f"- {u['food']} | {u['quantity'] or 'usual portion'} | {n(u['kcal'])} kcal, "
                     f"{n(u['protein_g'])} g protein, {n(u['carbs_g'])} g carbs, {n(u['fat_g'])} g fat"
                     for u in usuals)
