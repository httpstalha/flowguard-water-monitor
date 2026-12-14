"""Streamlit UI: paste/upload daily readings or try a demo scenario."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

import streamlit as st  # noqa: E402

from flowguard.data import generate_household, parse_csv_text  # noqa: E402
from flowguard.service import FlowGuard  # noqa: E402

st.set_page_config(page_title="FlowGuard Water Monitor", page_icon="💧")
st.title("💧 FlowGuard — Water Leak Monitor")
st.caption(
    "Daily meter readings in; leak detection, forecast and bill "
    "estimate out. Demo data is synthetic."
)

guard = FlowGuard()
mode = st.radio("Input", ["Demo scenario", "Upload CSV", "Paste CSV"])
household_size = st.number_input("Household size", 1, 30, 5)
readings = None

if mode == "Demo scenario":
    scenario = st.selectbox(
        "Scenario", ["leak", "normal", "spike", "guests"]
    )
    readings = generate_household(
        scenario, household_size=int(household_size)
    )
elif mode == "Upload CSV":
    uploaded = st.file_uploader("CSV with date,litres columns", type="csv")
    if uploaded is not None:
        try:
            readings = parse_csv_text(uploaded.read().decode("utf-8"))
        except ValueError as exc:
            st.error(str(exc))
else:
    text = st.text_area(
        "CSV (date,litres)", "date,litres\n2026-09-01,540\n2026-09-02,565"
    )
    if st.button("Analyse pasted CSV"):
        try:
            readings = parse_csv_text(text)
        except ValueError as exc:
            st.error(str(exc))

if readings:
    try:
        report = guard.analyze(
            readings, household_size=int(household_size)
        )
    except ValueError as exc:
        st.error(str(exc))
        st.stop()
    st.line_chart(
        {"litres/day": [r.litres for r in readings]},
    )
    col1, col2, col3 = st.columns(3)
    col1.metric("Normal usage", f"{report.baseline_median_litres:,.0f} L/day")
    col2.metric("Recent level", f"{report.recent_median_litres:,.0f} L/day")
    col3.metric("Next 30d bill", f"PKR {report.bill_30d_pkr:,.0f}")
    if report.leak_suspected:
        st.error(
            f"Leak suspected ({report.severity}): about "
            f"{report.estimated_leak_litres_per_day:,.0f} L/day since "
            f"~{report.estimated_leak_start}; roughly "
            f"{report.estimated_wasted_litres:,.0f} L "
            f"(PKR {report.estimated_wasted_pkr:,.0f}) wasted so far."
        )
    else:
        st.success("No leak pattern detected in this history.")
    st.subheader("What to do, in order")
    for rec in report.recommendations:
        st.markdown(f"**{rec.priority}. {rec.title}** — {rec.detail}")
    for warning in report.warnings:
        st.warning(warning)
    with st.expander("Full report (JSON)"):
        st.json(report.to_dict())
