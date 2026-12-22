"""Optional UI. Run: streamlit run app.py --server.address 127.0.0.1"""
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st

from bodycontext.__main__ import load_config, load_demo
from bodycontext.coach import ask
from bodycontext.core import Store, report

st.set_page_config(page_title="BodyContext", page_icon="◈", layout="wide")
st.title("BodyContext")
st.caption("Food, activity, recovery, and body trends in one conversation.")
mode_label = st.sidebar.radio("Data", ["Synthetic demo", "My synced data"])
mode = "demo" if mode_label == "Synthetic demo" else "live"
days = st.sidebar.select_slider("Days to review", [7, 14, 28], value=14)
config = load_config("config.json" if Path("config.json").exists() else "config.example.json")
if mode == "demo":
    st.info("SYNTHETIC DEMO • These are example measurements, not your health data.")
    store = Store("data/demo.sqlite", mode)
    if not store.status():
        load_demo(store)
    end, goal = "2026-09-24", {"mode": "recomposition", "protein_g_per_day": 140, "note": "demo target only"}
else:
    store = Store(config["database"], mode)
    end = datetime.now(ZoneInfo(config["timezone"])).date().isoformat()
    goal = config.get("goal")
context = report(store, end, days, goal)
store.close()
summary, coverage = context["summary"], context["coverage"]
st.caption(f"{context['window']['start_inclusive']} through the day before {end} • Completed calendar days")
cols = st.columns(4)
metrics = [("Food days eligible for trends", f"{coverage['complete_food_days']}/{days}"),
           ("Avg protein · complete days", summary["mean_protein_g_on_complete_days"]),
           ("Avg estimated balance · kcal", summary["mean_estimated_balance_kcal_on_paired_days"]),
           ("Weekly mean weight change · kg", summary["weekly_mean_weight_change_kg"])]
for col, (label, value) in zip(cols, metrics):
    col.metric(label, "—" if value is None else value)
trends, coach, evidence = st.tabs(["Trends", "Ask your data", "Evidence & coverage"])
with trends:
    st.subheader("Calories across recorded days")
    st.line_chart(context["daily"], x="date", y=["intake_kcal", "total_burn_kcal_estimate"])
    st.caption("Intake includes partial logs in this chart. Trend calculations exclude incomplete food days.")
    st.subheader("Body measurements")
    st.line_chart(context["daily"], x="date", y="weight_kg")
    st.dataframe(context["daily"], hide_index=True, width="stretch")
with evidence:
    for warning in context["warnings"]:
        st.write("• " + warning)
    st.json(context)
with coach:
    st.write("Try: ‘What can this data tell me about my goal, and what is still missing?’")
    permitted = mode == "demo" or st.checkbox("Send these daily health summaries and this conversation to OpenAI for an answer", value=False)
    st.caption("AI chat needs OPENAI_API_KEY and OPENAI_MODEL. API usage is billed separately. Without them, the dashboard still works.")
    history_key = f"history_{mode}_{days}"
    history = st.session_state.setdefault(history_key, [])
    for message in history:
        with st.chat_message(message["role"]):
            st.write(message["content"])
    question = st.chat_input("Ask about this selected period", disabled=not permitted)
    if question:
        with st.chat_message("user"):
            st.write(question)
        try:
            with st.spinner("Reviewing the evidence…"):
                answer = ask(context, question, history=history, allow_sensitive=permitted)
            history.extend([{"role": "user", "content": question}, {"role": "assistant", "content": answer}])
            with st.chat_message("assistant"):
                st.write(answer)
        except Exception as exc:
            st.error(str(exc))
st.sidebar.caption("Sync from the terminal. Google connections are read-only. Keep this prototype on localhost.")
