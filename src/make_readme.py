"""Build README.md from results/summary_metrics.json so every number stays in sync with the pipeline.

Usage:  python src/make_readme.py
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def pct(x: float) -> str:
    return f"{x:.0f}%"


def main() -> None:
    m = json.loads((ROOT / "results" / "summary_metrics.json").read_text())
    leads = pd.read_csv(ROOT / "results" / "crm_leads.csv", keep_default_na=False)
    n = m["total_enquiries"]
    sc = m["lead_score_breakdown"]
    ub = m["urgency_breakdown"]
    bn = m["by_niche"]
    ch = m["by_channel"]
    acc = m.get("extraction_accuracy_vs_synthetic_labels", {})
    a = m["admin_time_assumptions"]
    hot_share = 100 * m["hot_pipeline_midpoint_gbp"] / m["pipeline_value_midpoint_gbp"]
    plumb = bn["plumbing_heating"]
    clean = bn["end_of_tenancy_cleaning"]
    mf = m["missing_field_counts"]
    start = pd.Timestamp(m["period_start"]).strftime("%d %b %Y")
    end = pd.Timestamp(m["period_end"]).strftime("%d %b %Y")

    niche_rows = "\n".join(
        f"| {label} | {bn[k]['leads']} | {bn[k]['emergency']} | {bn[k]['hot']} | {bn[k]['missing_info']} | "
        f"£{bn[k]['pipeline_mid_gbp']:,.0f} |"
        for k, label in (("plumbing_heating", "Plumbing & heating"),
                         ("end_of_tenancy_cleaning", "End-of-tenancy cleaning"),
                         ("dental_aesthetic_clinic", "Dental & aesthetic clinic"))
    )
    score_rows = "\n".join(
        f"| {s.capitalize()} | {m['pipeline_by_lead_score'][s]['leads']} | "
        f"£{m['pipeline_by_lead_score'][s]['pipeline_min_gbp']:,.0f} | "
        f"£{m['pipeline_by_lead_score'][s]['pipeline_mid_gbp']:,.0f} | "
        f"£{m['pipeline_by_lead_score'][s]['pipeline_max_gbp']:,.0f} |"
        for s in ("hot", "warm", "cold")
    )

    example = leads[leads["lead_id"] == "ENQ-009"].iloc[0] if (leads["lead_id"] == "ENQ-009").any() else leads.iloc[0]

    readme = f"""# SME Lead-to-CRM & AI Quote/Booking Triage Pipeline

**Live demo:** [sme-lead-crm-triage.onrender.com](https://sme-lead-crm-triage.onrender.com) (free Render instance; it may take up to a minute to wake after inactivity)

> **All data in this project is synthetic / example data.** The {n} inbound enquiries are generated with a fixed
> seed for three fictional East London service businesses (plumbing & heating, end-of-tenancy cleaning, and a
> dental & aesthetic clinic). Customers, businesses and prices are made up, and the booking link is a placeholder.

Small service businesses win or lose work in the first few minutes after an enquiry arrives. A plumber, cleaner or
clinic often gets WhatsApp messages, web-form submissions and emails while they are on a job or with a patient, and
some of those enquiries are missing the postcode or property size needed to quote. This project automates that
first response end to end:

1. **Capture**: every inbound enquiry (WhatsApp, web form, email) arrives at one webhook, `POST /webhook/lead`.
2. **Triage**: offline rules extract the service, urgency (emergency / standard / flexible), postcode and property
   size, and score the lead **hot / warm / cold** with a transparent points system.
3. **Quote**: an example price book returns a GBP quote band (bedroom-based for cleaning, with an emergency uplift
   for plumbing call-outs).
4. **Reply**: a draft customer reply is written instantly, with the quote estimate or a clarifying question when
   details are missing, plus a booking handoff link. Staff review it before sending.
5. **Store & report**: each lead is saved to a SQLite CRM, exported to a Google Sheets-ready CSV, and summarised in
   pipeline and ROI metrics, charts and an interactive Streamlit app.

It is built as a portfolio piece for junior AI, automation, BI and analytics roles, and as a working demo of the
lead-handling automation a local trades, cleaning or clinic business could run.

## Business decisions this supports

- **Faster lead response**: which enquiries need a reply within 15 minutes, and which can wait?
- **Fewer dropped enquiries**: which leads are missing the details needed to quote, so a follow-up question goes out
  straight away instead of the enquiry going cold?
- **Where to spend sales time**: which hot leads carry the most quoted value and should be called first?
- **Admin hours saved**: how much staff time does automated triage and reply drafting free up each week?

## Headline findings (synthetic demo)

All figures below are computed by [src/run_pipeline.py](src/run_pipeline.py) and stored in
[results/summary_metrics.json](results/summary_metrics.json). Period: {start} to {end}
({m['period_days']} days, about {m['enquiries_per_week']:g} enquiries a week).

1. **{m['urgent_leads_caught']} of {n} enquiries ({m['urgent_leads_caught_pct']}%) were emergencies**, and every one was
   flagged hot with a **15-minute** response target. {plumb['emergency']} of them were plumbing & heating jobs
   (burst pipes, no heating, smell of gas). Without triage these sit in the same inbox as flexible price questions.

2. **{m['missing_info_count']} of {n} enquiries ({m['missing_info_rate_pct']}%) were missing a detail needed to quote**
   ({mf.get('postcode', 0)} missing a postcode, {mf.get('property_size', 0)} missing the property size). Half of the
   cleaning enquiries ({clean['missing_info']} of {clean['leads']}) were incomplete. Each of these gets a draft reply
   that asks for exactly the missing detail, so the lead can be quoted instead of stalling.

3. **Hot leads hold about {hot_share:.0f}% of the quoted pipeline.** The {n} enquiries add up to an estimated
   **£{m['pipeline_value_midpoint_gbp']:,.0f}** in quote value (band £{m['pipeline_value_min_gbp']:,.0f} to
   £{m['pipeline_value_max_gbp']:,.0f}), and the {sc['hot']} hot leads account for
   £{m['hot_pipeline_midpoint_gbp']:,.0f} of it. Sorting the CRM by lead score puts the most valuable work first.

4. **Automated triage saves an estimated {m['estimated_weekly_admin_hours_saved']:.1f} admin hours a week** at this
   enquiry volume, about {m['estimated_annual_admin_hours_saved']:.0f} hours or
   £{m['estimated_annual_admin_cost_saved_gbp']:,.0f} a year. This assumes manual triage takes
   {a['manual_minutes_per_enquiry']:g} minutes per enquiry and reviewing a drafted reply takes
   {a['review_minutes_per_enquiry_with_pipeline']:g} minutes, at £{a['hourly_admin_cost_gbp']:.2f} an hour. These are
   illustrative assumptions; the Streamlit ROI calculator lets an owner enter their own.

On this synthetic set the rules matched the generator's hidden labels for service type
({acc.get('service_type', 0) * 100:.0f}%), urgency ({acc.get('urgency', 0) * 100:.0f}%) and postcode
({acc.get('postcode', 0) * 100:.0f}%). Real customer messages are more varied, so accuracy would need to be
re-measured on real enquiries before relying on it.

### Leads by niche

| Niche | Enquiries | Emergencies | Hot leads | Missing details | Pipeline midpoint |
|---|---:|---:|---:|---:|---:|
{niche_rows}

Channels: WhatsApp {ch.get('whatsapp', 0)}, web form {ch.get('webform', 0)}, email {ch.get('email', 0)}.
Urgency: emergency {ub['emergency']}, standard {ub['standard']}, flexible {ub['flexible']}.
Lead score: hot {sc['hot']}, warm {sc['warm']}, cold {sc['cold']}.

### Pipeline value by lead score

| Lead score | Leads | Quote min | Midpoint | Quote max |
|---|---:|---:|---:|---:|
{score_rows}

## Charts

![Enquiries by service and urgency](charts/01_leads_by_service_urgency.png)

![Pipeline value by lead score](charts/02_pipeline_value_by_score.png)

![Admin time saved](charts/03_admin_time_saved_roi.png)

## Example: one enquiry through the pipeline (synthetic)

**Incoming {example['channel']} message**

```text
{example['raw_message']}
```

**Triage result:** service `{example['service_type']}`, urgency `{example['urgency']}`, postcode
`{example['postcode'] or 'not given'}`, lead score `{example['lead_score']}`, quote band
£{float(example['quote_min_gbp']):,.0f}–£{float(example['quote_max_gbp']):,.0f}, response target
{example['target_sla_minutes']} minutes.

**Draft reply**

```text
{example['draft_reply']}
```

## How the triage works

- **Service & niche**: ordered keyword rules, most specific first (for example "smell of gas" before "boiler",
  "carpet" before "moving out").
- **Urgency**: emergency words (urgent, asap, today, burst, flooding, no heating, severe pain...), flexible words
  (no rush, whenever, next month, just looking...), and negated urgency ("not urgent") handled explicitly.
- **Postcode**: UK postcode regex that copes with missing spaces and lowercase; an area only mentioned in a coverage
  question ("do you cover E7?") is not treated as the customer's address.
- **Lead score** (points): emergency +3, standard +1; +1 if the location is known, +1 if nothing required is missing,
  +1 for booking intent; −1 for flexible price-only questions and for unidentified services. Emergencies and scores
  of 4+ are **hot**, 2–3 **warm**, below 2 **cold**.
- **Response targets**: emergency 15 min, hot standard 30 min, other standard 120 min, flexible 240 min.
- **Missing details**: plumbing and cleaning need a postcode; end-of-tenancy and deep cleans also need the number of
  bedrooms. Clinic enquiries do not need a postcode.

### Optional LLM upgrade path

The engine runs fully offline with no API keys. To experiment with an LLM for messier real-world wording, set
`TRIAGE_LLM_PROVIDER=openai` and `OPENAI_API_KEY` in your environment (never commit keys). The LLM may only refine
the extracted service and urgency; quotes, scores, response targets and replies always come from the auditable
rules, and any LLM error falls back to the rule-based result.

## Run it locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python src/generate_enquiries.py   # 60 synthetic enquiries -> data/enquiries_synthetic.csv
python src/run_pipeline.py        # triage -> data/crm.db, results/crm_leads.csv, results/summary_metrics.json
python src/make_charts.py         # charts/*.png
python src/make_readme.py         # refresh this README from the metrics

pytest -q                         # engine, API and Streamlit checks

uvicorn src.api:app --reload      # API docs at http://127.0.0.1:8000/docs
streamlit run app.py              # interactive sandbox
```

Send a test enquiry to the API:

```bash
curl -X POST http://127.0.0.1:8000/webhook/lead \\
  -H "Content-Type: application/json" \\
  -d '{{"message": "hi burst pipe in kitchen!! e15 2gb pls come asap", "channel": "whatsapp"}}'
```

### API endpoints

| Method | Path | What it does |
|---|---|---|
| POST | `/webhook/lead` | Triage a raw enquiry, store it in the CRM, return the structured fields and draft reply |
| GET | `/leads` | List stored leads, filterable by `lead_score`, `urgency` and `niche` |
| GET | `/metrics` | Headline pipeline metrics for the stored leads |
| GET | `/health` | Health check |

### Streamlit app

- **Live Enquiry Triage**: paste or pick a sample WhatsApp / web form / email message, click **Triage**, and see the
  extracted fields, GBP quote band, lead score, response target and the instant draft reply.
- **CRM Pipeline & ROI**: filterable CRM table, pipeline value KPIs, draft replies per lead, CSV download, and a
  **Weekly Admin Hours Saved** calculator for SME owners.

## Project structure

```text
app.py                      Streamlit sandbox (two tabs)
src/generate_enquiries.py   synthetic enquiry generator (fixed seed)
src/triage_engine.py        extraction, scoring, quoting, draft replies, optional LLM hook
src/crm_store.py            SQLite CRM + CSV export
src/api.py                  FastAPI webhook
src/run_pipeline.py         batch replay of all enquiries + metrics
src/metrics.py              headline metrics and ROI calculation
src/make_charts.py          static charts
src/make_readme.py          README builder
data/                       synthetic enquiries + SQLite CRM
results/                    crm_leads.csv + summary_metrics.json
charts/                     portfolio charts
tests/test_triage.py        automated tests
```

## Limitations

- All enquiries are synthetic and written to resemble real messages; real enquiries will contain wording the rules
  do not cover.
- Prices are illustrative example prices, not quotes from any real business, and pipeline value is quoted value,
  not booked revenue.
- Admin-time savings are estimates based on stated assumptions.
- The demo drafts replies for staff to review; it does not send WhatsApp or email messages.

Built by Anthony Adusei-Poku.
"""
    (ROOT / "README.md").write_text(readme)
    print("wrote README.md")


if __name__ == "__main__":
    main()
