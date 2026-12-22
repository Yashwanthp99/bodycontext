# Source notes

Documentation checked 2026-09-24. Google Health is actively evolving; verify schemas again during your real-account integration.

- [Google Health overview](https://developers.google.com/health/about): Google Health is the successor to the Fitbit Web API; the legacy API has a September 2026 retirement milestone. Fitbit and Pixel wearable support depends on each metric/device.
- [Data types](https://developers.google.com/health/data-types): includes Fitbit Air in relevant compatibility lists. Supported data types do not imply all records will exist for an individual account.
- [Cloud and OAuth setup](https://developers.google.com/health/setup): test users, restricted scopes, refresh-token behavior, API enablement.
- [Scopes](https://developers.google.com/health/scopes): read-only activity and sleep permissions.
- [Daily rollups](https://developers.google.com/health/reference/rest/v4/users.dataTypes.dataPoints/dailyRollUp): civil-date intervals, end-exclusive bounds, 14-day maximum for total calories, reconciled outputs.
- [Steps rollup](https://developers.google.com/health/reference/rest/v4/StepsRollupValue): `steps.countSum`.
- [Calories rollup](https://developers.google.com/health/reference/rest/v4/TotalCaloriesRollupValue): `totalCalories.kcalSum`.
- [Calories guide](https://developers.google.com/health/data-types/calories): total energy includes basal and active energy. Use daily rollup for the daily overview.
- [List data points](https://developers.google.com/health/reference/rest/v4/users.dataTypes.dataPoints/list): sleep filters use session end times; sleep pages have a maximum of 25 records.
- [Data-point schemas](https://developers.google.com/health/reference/rest/v4/users.dataTypes.dataPoints): civil timestamps and sleep `summary.minutesAsleep`.
- [Google Health developer checklist](https://developers.google.com/health/developer-checklist): public verification and production webhook guidance.
- [Google Health data policy](https://developers.google.com/health/policies/health-api-developer-user-data-policy): relevant use cases, consent for third-party transfers, and limited use. This project's AI opt-in is an implementation choice informed by that policy, not an approval by Google.
- [Google Sheets read values](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/get): configured range retrieval and render options.
- [Read a spreadsheet grid](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/get): bounded ranges and field masks with the existing read-only Sheets scope.
- [Google Sheets CellData](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/cells): effective numeric values, formatted dates, and effective background colors used by the Daily Log parser. Inferring day closure from blue separators is this project's user-requested convention, not a Sheets API guarantee.
- [Google Sheets Python quickstart](https://developers.google.com/workspace/sheets/api/quickstart/python): OAuth client and token workflow.
- [Google auth OAuth library](https://google-auth-oauthlib.readthedocs.io/en/latest/reference/google_auth_oauthlib.flow.html): local browser consent flow.
- [Android Health Connect](https://developer.android.com/health-and-fitness/health-connect): an alternative for a future native Android app that reads permitted on-device health records and uploads selected summaries. It is not a general cloud REST endpoint for this Python backend.
- [OpenAI Responses guide](https://developers.openai.com/api/docs/guides/migrate-to-responses): optional text generation from instructions and evidence; application-state storage disabled in requests.
- [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data): storage and retention qualifications.
- [Streamlit chat API](https://docs.streamlit.io/develop/api-reference/chat/st.chat_input): optional local chat UI.

The analytics coverage thresholds and roadmap are original project design choices, not medical recommendations. No general health research evidence is claimed for personalized calorie or exercise prescriptions.

Documentation inconsistencies noticed: the calories guide includes a `list` example while the data-type operation table emphasizes rollups. This starter uses the documented `dailyRollUp` method for total calories. The daily-rollup response reference currently shows only `rollupDataPoints`; the adapter also handles a `nextPageToken` if one is returned, while keeping each requested window small.
