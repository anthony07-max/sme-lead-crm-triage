"""Streamlit sandbox: live enquiry triage + CRM pipeline & ROI.

Run:  streamlit run app.py

All data shown is SYNTHETIC / example data.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from src import crm_store
from src.metrics import MANUAL_MINUTES_PER_ENQUIRY, REVIEW_MINUTES_PER_ENQUIRY, admin_hours_saved
from src.triage_engine import NICHE_LABELS, SERVICE_LABELS, triage

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
ENQUIRIES = ROOT / "data" / "enquiries_synthetic.csv"

SCORE_BADGE = {"hot": "🔥 Hot", "warm": "🌤️ Warm", "cold": "❄️ Cold"}
URGENCY_BADGE = {"emergency": "🚨 Emergency", "standard": "Standard", "flexible": "Flexible"}

st.set_page_config(page_title="SME Lead-to-CRM Triage (synthetic demo)", page_icon="📥", layout="wide")


@st.cache_data
def load_enquiries() -> pd.DataFrame:
    return pd.read_csv(ENQUIRIES, keep_default_na=False)


def load_crm() -> pd.DataFrame:
    csv = RESULTS / "crm_leads.csv"
    if csv.exists():
        df = pd.read_csv(csv, keep_default_na=False)
    else:
        df = crm_store.leads_dataframe()
    for c in ("quote_min_gbp", "quote_max_gbp", "quote_mid_gbp"):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def gbp(v) -> str:
    return "–" if v is None or pd.isna(v) else f"£{v:,.0f}"


st.title("SME Lead-to-CRM & Quote/Booking Triage Pipeline")
st.warning("**Synthetic / example data.** Every enquiry, customer and business in this demo is made up. "
           "Prices are illustrative example prices, and the booking link is a placeholder.")

tab1, tab2 = st.tabs(["Live Enquiry Triage", "CRM Pipeline & ROI"])

# ------------------------------------------------------------------ Tab 1
with tab1:
    st.subheader("Paste an enquiry and see how it would be triaged")
    enq = load_enquiries()
    options = ["(write my own)"] + [
        f"{r.enquiry_id} · {r.channel} · {r.message.splitlines()[-1][:70] if r.channel != 'webform' else r.message.split('Message: ')[-1][:70]}"
        for r in enq.itertuples()
    ]
    pick = st.selectbox("Pick a synthetic sample enquiry", options, index=1)
    if pick == "(write my own)":
        default_msg = "hi, end of tenancy clean needed for my flat, moving out friday. how much?"
        default_channel = "whatsapp"
    else:
        row = enq[enq["enquiry_id"] == pick.split(" · ")[0]].iloc[0]
        default_msg, default_channel = row["message"], row["channel"]

    channels = ["whatsapp", "webform", "email"]
    channel = st.radio("Channel", channels, index=channels.index(default_channel) if default_channel in channels else 0,
                       horizontal=True)
    message = st.text_area("Enquiry message (synthetic)", value=default_msg, height=150, key=f"msg_{pick}")

    if st.button("Triage", type="primary"):
        if not message.strip():
            st.error("Please enter a message.")
        else:
            res = triage(message, channel=channel, lead_id="DEMO")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Lead score", SCORE_BADGE[res.lead_score])
            c2.metric("Urgency", URGENCY_BADGE[res.urgency])
            c3.metric("Quote band", f"{gbp(res.quote_min_gbp)}–{gbp(res.quote_max_gbp)}"
                      if res.quote_min_gbp is not None else "Needs details")
            c4.metric("Target response", f"{res.target_sla_minutes} min")

            left, right = st.columns([1, 1.3])
            with left:
                st.markdown("**Extracted fields**")
                fields = pd.DataFrame({
                    "Field": ["Business niche", "Service", "Urgency", "Postcode", "Bedrooms", "Lead score (points)",
                              "Missing fields", "Customer name", "Engine"],
                    "Value": [
                        NICHE_LABELS.get(res.niche, res.niche),
                        SERVICE_LABELS.get(res.service_type, res.service_type),
                        res.urgency,
                        res.postcode or "not given",
                        "not given" if res.bedrooms is None else ("studio" if res.bedrooms == 0 else str(res.bedrooms)),
                        f"{res.lead_score} ({res.lead_points})",
                        ", ".join(res.missing_fields) or "none",
                        res.customer_name or "not given",
                        res.engine,
                    ],
                })
                st.dataframe(fields, hide_index=True, width="stretch")
                if res.missing_fields:
                    st.info("Missing details detected, so the draft reply asks the customer for them.")
            with right:
                st.markdown("**Instant draft reply to the customer** (staff review before sending)")
                st.code(res.draft_reply, language=None, wrap_lines=True)
            with st.expander("Structured JSON response (as returned by POST /webhook/lead)"):
                st.json(res.to_dict())
    else:
        st.caption("Click **Triage** to extract the service, urgency, postcode, quote band and lead score.")

# ------------------------------------------------------------------ Tab 2
with tab2:
    crm = load_crm()
    if crm.empty:
        st.info("No CRM data yet. Run `python src/run_pipeline.py` first.")
        st.stop()

    st.subheader("CRM pipeline (synthetic leads)")
    f1, f2, f3, f4 = st.columns(4)
    niches = f1.multiselect("Niche", sorted(crm["niche"].unique()), default=sorted(crm["niche"].unique()),
                            format_func=lambda n: NICHE_LABELS.get(n, n))
    scores = f2.multiselect("Lead score", ["hot", "warm", "cold"], default=["hot", "warm", "cold"])
    urgencies = f3.multiselect("Urgency", ["emergency", "standard", "flexible"],
                               default=["emergency", "standard", "flexible"])
    chans = f4.multiselect("Channel", sorted(crm["channel"].unique()), default=sorted(crm["channel"].unique()))
    only_missing = st.checkbox("Only leads missing key details")

    view = crm[crm["niche"].isin(niches) & crm["lead_score"].isin(scores) & crm["urgency"].isin(urgencies)
               & crm["channel"].isin(chans)]
    if only_missing:
        view = view[view["missing_fields"].astype(str).str.len() > 0]

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Leads", len(view))
    k2.metric("Hot leads", int((view["lead_score"] == "hot").sum()))
    k3.metric("Emergencies", int((view["urgency"] == "emergency").sum()))
    k4.metric("Pipeline (midpoint)", gbp(view["quote_mid_gbp"].sum()))
    k5.metric("Missing key details",
              f"{(view['missing_fields'].astype(str).str.len() > 0).mean() * 100:.0f}%" if len(view) else "–")
    st.caption(f"Quote band for the selection: {gbp(view['quote_min_gbp'].sum())} to {gbp(view['quote_max_gbp'].sum())}. "
               "Pipeline value is the sum of example quote bands, not booked revenue.")

    show_cols = ["lead_id", "received_at", "channel", "niche", "service_type", "urgency", "postcode", "lead_score",
                 "quote_min_gbp", "quote_max_gbp", "missing_fields", "target_sla_minutes", "draft_reply"]
    st.dataframe(view[show_cols], hide_index=True, width="stretch", height=380)
    st.download_button("Download filtered leads (CSV, Google Sheets-ready)",
                       view.to_csv(index=False).encode("utf-8"), "crm_leads_filtered.csv", "text/csv")

    if len(view):
        chosen = st.selectbox("Inspect a lead's draft reply", view["lead_id"].tolist())
        lead = view[view["lead_id"] == chosen].iloc[0]
        a, b = st.columns(2)
        a.markdown("**Original enquiry (synthetic)**")
        a.code(lead["raw_message"], language=None, wrap_lines=True)
        b.markdown("**Draft reply**")
        b.code(lead["draft_reply"], language=None, wrap_lines=True)

    st.divider()
    st.subheader("Weekly admin hours saved: ROI calculator")
    st.caption("Set the numbers for your business. Defaults are illustrative assumptions, not measured timings.")
    r1, r2, r3, r4 = st.columns(4)
    per_week = r1.number_input("Enquiries per week", 1, 500, 30, 1)
    manual = r2.number_input("Minutes per enquiry, manual triage", 1.0, 60.0, MANUAL_MINUTES_PER_ENQUIRY, 0.5)
    review = r3.number_input("Minutes per enquiry, reviewing draft", 0.0, 30.0, REVIEW_MINUTES_PER_ENQUIRY, 0.5)
    hourly = r4.number_input("Admin cost per hour (£)", 5.0, 100.0, 14.50, 0.5)
    roi = admin_hours_saved(per_week, manual, review, hourly)
    h1, h2, h3, h4 = st.columns(4)
    h1.metric("Hours saved / week", f"{roi['weekly_hours_saved']:.1f}")
    h2.metric("Hours saved / year", f"{roi['annual_hours_saved']:,.0f}")
    h3.metric("Admin cost saved / week", gbp(roi["weekly_admin_cost_saved_gbp"]))
    h4.metric("Admin cost saved / year", gbp(roi["annual_admin_cost_saved_gbp"]))

    metrics_path = RESULTS / "summary_metrics.json"
    if metrics_path.exists():
        with st.expander("Headline metrics from the full synthetic run (results/summary_metrics.json)"):
            st.json(json.loads(metrics_path.read_text()))
