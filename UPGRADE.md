# Switch to Daily Log

This update removes the need to maintain Daily Summaries or a Complete column for meal-log input.

1. Stop the running Streamlit app.
2. From this updated ZIP, replace the `bodycontext/` folder and `app.py` in your existing project. Keep your `private/`, `data/`, and existing credentials files.
3. In your existing `config.json`, preserve your goal, timezone, credential paths, and optional body settings. Set these fields inside `sheets`:

```json
{
  "nutrition_input": "meal_log",
  "nutrition_range": "'Daily Log'!A3:I",
  "nutrition_columns": {
    "date": "Date",
    "food": "Food",
    "status": "Status",
    "kcal": "Calories",
    "protein_g": "Protein (g)",
    "carbs_g": "Carbs (g)",
    "fat_g": "Fat (g)"
  },
  "separator_color_rgb": [74, 134, 232]
}
```

Keep your real `spreadsheet_id`. An updated personal config is supplied separately; the repository example deliberately keeps the spreadsheet ID as a placeholder.

4. Run `python -m bodycontext sync-sheets`. It recalculates totals from the current meal rows and replaces the existing local nutrition snapshot, including corrections. Your Google Sheet is read-only.
5. Restart with `python -m streamlit run app.py --server.address 127.0.0.1` and select **My synced data**.

The existing Sheets read-only OAuth permission also permits reading cell fill colors. No new dependency or scope is needed.

Rules: group food entries by date, include only Consumed rows, skip the blue rows themselves, and treat a past day as eligible when a separator follows its last food entry. Today always stays open. A date change alone is not proof of completion. Missing separators or missing required nutrition values keep the day unconfirmed. Closure from formatting is explicitly labeled inferred in evidence; it cannot detect a meal never entered into the sheet.

This is a code update: changing configuration alone in the original starter will not work because its parser required one row per day and a Complete header.
