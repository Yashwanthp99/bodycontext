"""Run the food-estimate eval against the real model, exactly as the server calls it.

Usage (from the repo root):
    OPENAI_API_KEY=... OPENAI_MODEL=gpt-5.4-mini python -m evals.run_eval
    python -m evals.run_eval --category branded --limit 5     # a quick subset
    python -m evals.run_eval --save-baseline                  # accept this run as the new baseline
    python -m evals.run_eval --cases evals/stress.jsonl --baseline evals/baseline_stress.json   # long-context stress set
    FOOD_WEB_SEARCH=0 python -m evals.run_eval                # measure without web lookups

Exit code 1 when the run regresses against evals/baseline.json (see scoring.REGRESSION_RULES),
so it can gate prompt or model changes in CI.
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from bodycontext import meal_ai, usuals
from bodycontext.meals import MEALS

from .scoring import load_cases, regressions, score_case, summarize

HERE = Path(__file__).parent
NO_FOOD = "No food found"


LONG_CONTEXT = json.loads((HERE / "context_long.json").read_text())


def run_case(case):
    case_usuals = list(case.get("usuals") or [])
    recent = ""
    if case.get("context") == "long":  # a heavy user's prompt: ~60 usual foods + recent log lines
        case_usuals = LONG_CONTEXT["usuals"] + case_usuals
        recent = LONG_CONTEXT["recent_log"]
    usual_text = usuals.for_prompt(case_usuals) if case_usuals else ""
    start = time.monotonic()
    items, refused, error = None, False, None
    try:
        items = meal_ai.extract(case["input"], None, MEALS, None, usual_text, recent)
    except ValueError as e:
        if NO_FOOD in str(e):
            refused = True
        else:
            error = f"ValueError: {e}"
    except Exception as e:  # network/model errors count as failures, not crashes
        error = f"{type(e).__name__}: {e}"[:300]
    result = score_case(case, items, refused, error)
    result["latency_s"] = round(time.monotonic() - start, 2)
    return result


def print_report(summary, results, problems):
    o = summary["overall"]
    print(f"\nModel {os.getenv('OPENAI_LOG_MODEL') or os.getenv('OPENAI_MODEL')} · web search "
          f"{'off' if os.getenv('FOOD_WEB_SEARCH') == '0' else 'on'} · {o['cases']} cases")
    print(f"PASS RATE {o['pass_rate']}%   kcal MAPE {o.get('kcal_mape')}% (median {o.get('kcal_median_ape')}%)   "
          f"protein MAPE {o.get('protein_g_mape')}% (median {o.get('protein_g_median_ape')}%)")
    pct = lambda k: "-" if o.get(k) is None else f"{o[k]}%"  # noqa: E731
    print(f"null rate {pct('null_rate')}   usual reuse {pct('usual_reuse_rate')}   refusals {pct('refusal_accuracy')}   "
          f"latency p50 {o.get('latency_p50_s')} s / p95 {o.get('latency_p95_s')} s   errors {o.get('errors')}")
    print(f"\n{'category':<10} {'cases':>5} {'pass%':>6} {'kcal MAPE':>10} {'prot MAPE':>10} {'p50 s':>6}")
    for c, s in summary["by_category"].items():
        print(f"{c:<10} {s['cases']:>5} {s['pass_rate']:>6} {str(s.get('kcal_mape', '-')):>10} "
              f"{str(s.get('protein_g_mape', '-')):>10} {str(s.get('latency_p50_s', '-')):>6}")
    failed = [r for r in results if not r["passed"]]
    if failed:
        print(f"\nFAILED ({len(failed)}):")
        for r in failed:
            if r.get("pred"):
                print(f"  {r['id']:<20} pred {r['pred']['kcal']:g} kcal / {r['pred']['protein_g']:g} g  vs  "
                      f"ref {r['ref']['kcal']:g} / {r['ref']['protein_g']:g}"
                      + ("  [not from usual]" if r.get("source_ok") is False else "")
                      + (f"  [{r['nulls']} nulls]" if r.get("nulls") else ""))
                for f in r["foods"]:
                    print(f"      - {f}")
            else:
                print(f"  {r['id']:<20} {r.get('error') or ('refused' if r.get('refused') else 'did not refuse')}")
    if problems:
        print("\nREGRESSION vs baseline:\n  " + "\n  ".join(problems))
    elif problems is not None:
        print("\nNo regression vs baseline.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cases", default=HERE / "foods.jsonl")
    ap.add_argument("--category", help="only run one category")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--baseline", default=HERE / "baseline.json")
    ap.add_argument("--save-baseline", action="store_true")
    args = ap.parse_args(argv)
    if not os.getenv("OPENAI_API_KEY") or not (os.getenv("OPENAI_LOG_MODEL") or os.getenv("OPENAI_MODEL")):
        sys.exit("Set OPENAI_API_KEY and OPENAI_MODEL")

    cases = load_cases(args.cases)
    if args.category:
        cases = [c for c in cases if c["category"] == args.category]
    cases = cases[: args.limit] if args.limit else cases
    print(f"Running {len(cases)} cases with {args.workers} workers…")
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(run_case, cases))
    summary = summarize(results)

    meta = {"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "model": os.getenv("OPENAI_LOG_MODEL") or os.getenv("OPENAI_MODEL"),
            "web_search": os.getenv("FOOD_WEB_SEARCH") != "0", "cases": len(cases), "subset": bool(args.category or args.limit)}
    report = {"meta": meta, "summary": summary, "results": results}
    out = HERE / "results" / f"{meta['run_at'].replace(':', '').replace('+0000', 'Z')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2))

    baseline_path = Path(args.baseline)
    problems = None
    if baseline_path.exists() and not meta["subset"]:
        problems = regressions(summary, json.loads(baseline_path.read_text())["summary"])
    print_report(summary, results, problems)
    print(f"\nFull results: {out}")
    if args.save_baseline:
        if meta["subset"]:
            sys.exit("Refusing to save a subset run as the baseline")
        baseline_path.write_text(json.dumps({"meta": meta, "summary": summary}, indent=2))
        print(f"Saved baseline: {baseline_path}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
