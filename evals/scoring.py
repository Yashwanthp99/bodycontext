"""Scoring for the food-estimate eval. Pure functions, no network: unit-tested in tests/test_evals.py."""
import json
import statistics

# Per-category tolerances: (relative tolerance, absolute floor). A case passes a field when
# |predicted - reference| <= max(relative * reference, floor). Floors stop tiny references (e.g. 0.5 g
# protein in an apple) from failing on rounding. Home-style Indian dishes vary most, usual foods least.
TOLERANCE = {
    "generic": {"kcal": (0.15, 20), "protein_g": (0.20, 2)},
    "branded": {"kcal": (0.12, 20), "protein_g": (0.20, 2)},
    "recipe": {"kcal": (0.18, 30), "protein_g": (0.22, 3)},
    "indian": {"kcal": (0.30, 40), "protein_g": (0.35, 2.5)},
    "usual": {"kcal": (0.03, 5), "protein_g": (0.05, 1)},
    # Vague or restaurant portions under a long, noisy personal context. Wide tolerance: these cases exist to
    # catch blank/zero estimates and wild misses, not to grade exact portions.
    "stress": {"kcal": (0.35, 40), "protein_g": (0.40, 3)},
}
FIELDS = ("kcal", "protein_g")
REQUIRED = ("kcal", "protein_g", "carbs_g", "fat_g")


def load_cases(path):
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def within(pred, ref, rel, floor):
    return pred is not None and abs(pred - ref) <= max(rel * abs(ref), floor)


def score_case(case, items=None, refused=False, error=None):
    """Score one case. items: list of dicts from meal_ai.extract; refused: the parser found no food."""
    out = {"id": case["id"], "category": case["category"], "input": case["input"]}
    if case.get("expect") == "refuse":
        out.update(passed=bool(refused) and not error, refused=bool(refused), error=error)
        return out
    if error or refused:
        out.update(passed=False, refused=bool(refused), error=error or "refused a food input")
        return out
    items = items or []
    nulls = sum(1 for i in items for k in REQUIRED if i.get(k) is None)
    pred = {k: round(sum(i.get(k) or 0 for i in items), 1) for k in FIELDS}
    tol = TOLERANCE[case["category"]]
    checks = {k: within(pred[k], case[k], *tol[k]) for k in FIELDS}
    pct = {k: (abs(pred[k] - case[k]) / case[k] * 100 if case[k] else None) for k in FIELDS}
    source_ok = None
    if case.get("expect_source"):
        source_ok = bool(items) and all(i.get("source") == case["expect_source"] for i in items)
    out.update(
        passed=all(checks.values()) and source_ok is not False and nulls == 0,
        refused=False, error=None, items=len(items), nulls=nulls,
        pred=pred, ref={k: case[k] for k in FIELDS}, checks=checks, pct_error=pct, source_ok=source_ok,
        foods=[f"{i.get('food')} | {i.get('quantity')} | {i.get('kcal')} kcal, {i.get('protein_g')} g P | {i.get('source')}/{i.get('confidence')}" for i in items],
    )
    return out


def _pct(values, q):
    values = sorted(values)
    if not values:
        return None
    k = (len(values) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo), 2)


def summarize(results):
    """Aggregate metrics overall and per category."""
    def block(rows):
        food = [r for r in rows if r["category"] != "refusal"]
        refusal = [r for r in rows if r["category"] == "refusal"]
        lat = [r["latency_s"] for r in rows if r.get("latency_s") is not None]
        s = {"cases": len(rows), "pass_rate": round(100 * sum(r["passed"] for r in rows) / len(rows), 1) if rows else None}
        if food:
            scored = [r for r in food if r.get("pred")]
            for k in FIELDS:
                errs = [r["pct_error"][k] for r in scored if r["pct_error"][k] is not None]
                s[f"{k}_mape"] = round(statistics.mean(errs), 1) if errs else None
                s[f"{k}_median_ape"] = round(statistics.median(errs), 1) if errs else None
                s[f"{k}_within_tol"] = round(100 * sum(r["checks"][k] for r in scored) / len(food), 1)
            s["null_rate"] = round(100 * sum(r.get("nulls", 0) for r in scored) / max(1, len(REQUIRED) * sum(r["items"] for r in scored)), 2)
            s["errors"] = sum(1 for r in food if r.get("error"))
            src = [r for r in food if r.get("source_ok") is not None]
            if src:
                s["usual_reuse_rate"] = round(100 * sum(r["source_ok"] for r in src) / len(src), 1)
        if refusal:
            s["refusal_accuracy"] = round(100 * sum(r["passed"] for r in refusal) / len(refusal), 1)
        if lat:
            s["latency_p50_s"], s["latency_p95_s"] = _pct(lat, 0.5), _pct(lat, 0.95)
        return s

    cats = sorted({r["category"] for r in results})
    return {"overall": block(results), "by_category": {c: block([r for r in results if r["category"] == c]) for c in cats}}


# A run regresses when it is meaningfully worse than the baseline on these (metric, direction, allowed slack).
REGRESSION_RULES = [("pass_rate", "higher", 5.0), ("kcal_mape", "lower", 3.0), ("protein_g_mape", "lower", 4.0),
                    ("null_rate", "lower", 0.5), ("refusal_accuracy", "higher", 0.1), ("usual_reuse_rate", "higher", 0.1)]


def regressions(current, baseline):
    found = []
    for metric, better, slack in REGRESSION_RULES:
        cur, base = current["overall"].get(metric), baseline["overall"].get(metric)
        if cur is None or base is None:
            continue
        worse = (base - cur) if better == "higher" else (cur - base)
        if worse > slack:
            found.append(f"{metric}: {base} → {cur} (allowed slack {slack})")
    return found
