# Validation record

Checked on 2026-09-24 using Python 3.12 in a local Linux environment.

## Passed

- `python -m unittest discover -s tests -v`: 31 tests passed after the Daily Log update.
- `python -m bodycontext demo`: completed end-to-end using synthetic CSV/JSON inputs, SQLite, and a 14-day report.
- `python -m compileall -q bodycontext app.py`: passed.
- Optional dependencies installed successfully from `requirements.txt`.
- For the initial version, Streamlit AppTest executed the dashboard with synthetic data and with an empty live database, without application exceptions. The Daily Log update passes Python compilation and parser tests; the optional Streamlit environment was no longer available for another runtime UI check.
- The real-data AI consent checkbox defaulted to off.

The synthetic 14-day report had 12 complete nutrition days, 13 observed wearable days, and 11 paired energy days. Its balance used only those 11 matched dates. These numbers are test outputs, not user measurements.

Tests exercise snapshot correction/deletion, idempotency, transaction rollback, demo/live separation, missing versus zero, incomplete-day exclusion, date bounds, duplicate dates, NaN/infinity rejection, weight coverage, no exercise double-counting, 14-day API chunks, sleep end dates, pagination loops, API request construction, and the live-AI opt-in gate.

The Daily Log update adds checks for per-date meal sums, underlying numeric precision, skipped items, repeated servings, native Google date serials, missing nutrition, blank versus colored separators, highlighted food rows, dated separators, late additions reopening days, and today's incomplete status. The parser was also exercised on a current private sheet snapshot obtained through a read-only connector. That snapshot and its personal values are excluded from the downloadable project.

## Still requires your accounts

- Google consent and token refresh against your actual OAuth client.
- Google Health responses compared with your Fitbit Air / Google Health app.
- Your local Google OAuth client fetching the configured sheet with the new grid-data request.
- A real OpenAI model response and its evidence accuracy.

Google/AI network calls in automated tests are mocked. Unit tests do not establish compatibility with your live data or clinical usefulness. UI smoke tests check execution and basic controls, not a full browser visual review. No production load test, security assessment, public deployment, or third-party verification has been performed.

The model is prompted to cite evidence and respect uncertainty, but the prototype does not independently verify every sentence or guarantee hallucination-free output. Automated claim checking and an answer-evaluation dataset are recommended next development steps.
