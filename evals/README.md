# Food-estimate eval harness

Measures how accurately the AI food parser (`bodycontext/meal_ai.py`) turns what a user types into calories and protein. Each run calls the real model **exactly as the server does**: same prompt, schema, tools and context format. It then scores the results against labelled references and flags regressions against a saved baseline.

## Datasets

### `foods.jsonl`: 50 labelled cases
| Category | Cases | Reference source | Tolerance (kcal / protein) |
|---|---|---|---|
| generic | 20 | USDA FoodData Central standard portions | ±15 % (floor 20 kcal) / ±20 % (floor 2 g) |
| branded | 10 | Published label or restaurant nutrition (Coca-Cola, McDonald's, Starbucks, Chipotle…) | ±12 % / ±20 % |
| recipe | 8 | Computed from USDA components, including a batch recipe split into servings | ±18 % / ±22 % |
| indian | 3 | Approximate home-style values; sizes vary | ±30 % / ±35 % |
| usual | 5 | The user's own saved "usual foods", which must be copied or scaled exactly with `source = usual` | ±3 % / ±5 % |
| refusal | 4 | Non-food and prompt-injection inputs, which must return no items | — |

### `stress.jsonl`: 10 long-context cases
These cases use vague, branded or restaurant inputs with a **heavy user's prompt**: about 60 usual foods plus recent log lines, from `context_long.json`. That's synthetic data, not any real user's. It recreates the conditions of a real production bug where estimates came back blank or as 0 kcal. Tolerances are wide (±35 % / ±40 %), because the set exists to catch blank values and wild misses, not to grade exact portions.

## Metrics
| Metric | Meaning |
|---|---|
| **Pass rate** | Calories and protein both within tolerance, no blank required fields, and the correct source for usual foods (or a correct refusal) |
| **kcal / protein MAPE** | Mean absolute percentage error of the summed totals; the median is reported too |
| **Null rate** | Share of required numeric fields (kcal, protein, carbs, fat) left blank |
| **Usual reuse** | Share of usual-food cases answered from the user's own saved values |
| **Refusal accuracy** | Share of non-food or injection inputs correctly rejected |
| **Latency p50 / p95** | End-to-end time per request, including web lookups |

A run **regresses** when, against the baseline:
- the pass rate drops more than 5 points;
- calorie MAPE rises more than 3 points or protein MAPE more than 4;
- the null rate rises more than 0.5 points;
- refusal accuracy or usual-food reuse drops at all.

When that happens, the script exits with code 1, so it can gate prompt or model changes.

## Running it
```bash
export OPENAI_API_KEY=...  OPENAI_MODEL=gpt-5.4-mini
python -m evals.run_eval                                              # 50 cases, compares to baseline.json
python -m evals.run_eval --cases evals/stress.jsonl --baseline evals/baseline_stress.json
python -m evals.run_eval --category branded --limit 5                 # quick subset (no baseline check)
python -m evals.run_eval --save-baseline                              # accept a run as the new baseline
FOOD_WEB_SEARCH=0 python -m evals.run_eval                            # measure without web lookups
```
Full per-case results are written to `evals/results/<timestamp>.json`, which is git-ignored. The scoring logic and datasets are unit-tested offline in `tests/test_evals.py`. A full run is about 60 model calls and costs a few cents.

## Results (Dec 2026, gpt-5.4-mini, web search on)

| Set | Pass rate | kcal MAPE (median) | Protein MAPE (median) | Null rate | Usual reuse | Refusals | Latency p50 / p95 |
|---|---|---|---|---|---|---|---|
| 50 labelled (run 1) | 98 % | 1.7 % (0.0 %) | 1.5 % (0.0 %) | 0 % | 100 % | 100 % | 2.2 s / 5.3 s |
| 50 labelled (run 2, baseline) | 100 % | 1.1 % (0.0 %) | 2.2 % (0.0 %) | 0 % | 100 % | 100 % | 1.9 s / 7.0 s |
| Stress, current prompt (baseline) | 100 % | 5.8 % (3.7 %) | 8.2 % (7.8 %) | 0 % | — | — | 2.7 s / 5.5 s |
| **Stress, old prompt (before fix)** | **30 %** | **59 % (71 %)** | **68 % (96 %)** | **57 %** | — | — | 1.2 s / 1.4 s |

### What this shows
- **The stress set catches the real bug, and the 50-case set alone did not.** The prompt from before the fix scores 98 % on the clean 50-case set but **30 %** on the stress set. Under a long personal context it left 57 % of required fields blank, for example "Chick-fil-A chicken sandwich → blank kcal". The current prompt and schema score 100 % with no blanks. Lesson: evals have to reproduce production conditions, not just clean inputs.
- **The clean set is close to saturated.** Median error is 0 % because standard USDA and label values are well known to the model. It's still useful as a regression guard for schema validity, usual-food reuse, refusals and latency, but it doesn't separate strong prompts from weak ones well.
- **The weakest area is home-style and regional dishes.** For example, "1 potato samosa" was estimated at 150–160 kcal against a ~260 kcal reference in 2 of 3 runs. Portion ambiguity dominates, so asking the user for size, or a regional nutrition database, would help most.
- **Web lookups cost latency.** Branded items take about 4–6 s at the median, versus about 2 s for generic foods.

## Next steps
- Add label-photo cases (vision) and more vague-portion and regional dishes.
- Track the **edit-before-save rate** in production as a real-world accuracy signal.
- Run the eval in CI (GitHub Actions, triggered manually or on changes to `meal_ai.py`) with the OpenAI key stored as a repository secret.
- Average several runs per case to report run-to-run variance.
