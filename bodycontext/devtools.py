"""Development helpers for running the Android app against a local server. Never active in production:
web.py only mounts them when DB=memory and ALLOW_DEV_LOGIN=1."""
import random
from datetime import date, timedelta

FOODS = [  # (meal, food, quantity, kcal, protein, carbs, fat)
    ("Breakfast", "Greek yogurt with berries", "1 bowl", 230, 22, 24, 5),
    ("Breakfast", "Oats with milk", "60 g oats", 340, 15, 52, 8),
    ("Lunch", "Chicken rice bowl", "1 bowl", 620, 42, 70, 16),
    ("Lunch", "Paneer wrap", "1 wrap", 540, 28, 48, 24),
    ("Evening snack", "Apple", "1 medium", 95, 0.5, 25, 0.3),
    ("Morning snack", "Almonds", "30 g", 175, 6, 6, 15),
    ("Evening snack", "Whey protein shake", "1 scoop + water", 120, 24, 3, 1.5),
    ("Dinner", "Dal and rice", "1 plate", 520, 20, 85, 10),
    ("Dinner", "Salmon with potatoes", "1 plate", 610, 40, 45, 26),
]


def seed(user, today, days=90):
    rng = random.Random(7)
    end = date.fromisoformat(today)
    weight = 82.0
    for n in range(days, 0, -1):
        day = (end - timedelta(days=n)).isoformat()
        if rng.random() < 0.12:
            continue  # some days are never logged
        # One breakfast, lunch and dinner most days, plus shake/snacks: about 1,800–2,500 kcal.
        by_meal = {}
        for f in FOODS:
            by_meal.setdefault(f[0], []).append(f)
        picks = [rng.choice(by_meal[m]) for m in ("Breakfast", "Lunch", "Dinner")]
        picks += [f for f in by_meal["Morning snack"] + by_meal["Evening snack"] if rng.random() < 0.6]
        if rng.random() < 0.5:
            picks.append(rng.choice(by_meal["Lunch"] + by_meal["Dinner"]))
        user.add_meals(day, [{"meal": m, "food": f, "quantity": q, "status": "Consumed", "kcal": k, "protein_g": p,
                              "carbs_g": c, "fat_g": fat, "fiber_g": None, "sugar_g": None, "sodium_mg": None,
                              "notes": "", "source": "manual"} for m, f, q, k, p, c, fat in picks])
        weight += rng.uniform(-0.25, 0.18)
        if n % 2 == 0:
            user.save_body({"date": day, "weight_kg": round(weight, 1), "waist_cm": 90.0 - (days - n) * 0.03 if n % 7 == 0 else None,
                            "body_fat_pct": round(22 - (days - n) * 0.03, 1) if n % 14 == 0 else None})
    rows = [{"date": (end - timedelta(days=n)).isoformat(), "steps": rng.randint(4000, 14000),
             "total_burn_kcal": rng.randint(2100, 2900), "longest_sleep_hours": round(rng.uniform(5.5, 8.2), 2)}
            for n in range(days, -1, -1)]
    user.replace_wearable(rows, rows[0]["date"], (end + timedelta(days=1)).isoformat())
    user.set_fields(health={"refresh_token": "dev", "scopes": [], "connected_at": "dev"},
                    wearable_synced_at="2999-01-01T00:00:00+00:00", wearable_history_from=rows[0]["date"])


def fake_extract(text="", image=None, *args, drafts=None, **kwargs):
    """Stands in for the OpenAI call so the app's flow can be tested offline."""
    if drafts:  # follow-up: keep the drafts, and "2x"/"double" doubles the last one
        kept = [{**d, "changed": False} for d in drafts]
        if any(w in text.lower() for w in ("double", "2x", "2 packets")):
            last = kept[-1]
            kept[-1] = {**last, **{k: last[k] * 2 for k in ("kcal", "protein_g", "carbs_g", "fat_g") if last.get(k) is not None},
                        "quantity": f"2 × {last.get('quantity') or 'serving'}", "changed": True}
            return kept
        return kept + fake_extract(text, image)
    if image and not text:
        return [{"food": "Protein bar (from label)", "quantity": "1 bar (60 g)", "meal": None, "kcal": 210, "protein_g": 20,
                 "carbs_g": 22, "fat_g": 7, "fiber_g": 3, "sugar_g": 6, "sodium_mg": 180, "source": "label",
                 "confidence": "high", "notes": "Read per-serving values; assumed one bar.", "recipe": None}]
    if "masala" in text.lower():
        return [{"food": "Paneer butter masala (homemade)", "quantity": "200 g", "meal": "Dinner", "kcal": 353.4, "protein_g": 16.7,
                 "carbs_g": 9.2, "fat_g": 28.1, "fiber_g": 1.8, "sugar_g": 5, "sodium_mg": 420, "source": "estimate", "confidence": "medium",
                 "notes": "Batch ≈ 1767 kcal / 83.5 g protein, ~1000 g cooked. Ate 20% of batch.",
                 "recipe": {"ingredients": [{"name": "Paneer", "amount": "400 g", "kcal": 1180, "protein_g": 72, "carbs_g": 14, "fat_g": 88, "fiber_g": 0},
                                            {"name": "Butter", "amount": "20 g", "kcal": 143, "protein_g": 0.2, "carbs_g": 0, "fat_g": 16, "fiber_g": 0},
                                            {"name": "Oil", "amount": "2 tbsp", "kcal": 240, "protein_g": 0, "carbs_g": 0, "fat_g": 27, "fiber_g": 0}],
                            "batch_cooked_g": 1000, "portion_fraction": 0.2, "yield_note": "Assumed ~1 kg cooked.",
                            "batch": {"kcal": 1767, "protein_g": 83.5}}}]
    return [{"food": (text or "Food").strip()[:60].capitalize(), "quantity": "1 serving", "meal": None, "kcal": 250, "protein_g": 12,
             "carbs_g": 30, "fat_g": 9, "fiber_g": 2, "sugar_g": 4, "sodium_mg": 200, "source": "estimate", "confidence": "low",
             "notes": "Development server: placeholder values.", "recipe": None}]
