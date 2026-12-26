"""FastAPI webhook for inbound leads.

Run:  uvicorn src.api:app --reload
Docs: http://127.0.0.1:8000/docs

Endpoints
  POST /webhook/lead  accept a raw enquiry, triage it, store it in the CRM, return fields + draft reply
  GET  /leads         list stored leads (filters: lead_score, urgency, niche)
  GET  /metrics       headline pipeline metrics
  GET  /health        health check

All demo data is synthetic.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import FastAPI, Query
from pydantic import BaseModel, Field

from src import crm_store
from src.metrics import compute_metrics
from src.triage_engine import triage

app = FastAPI(
    title="SME Lead-to-CRM & Quote/Booking Triage API (synthetic demo)",
    description="Receives inbound WhatsApp / web form / email enquiries, triages them with offline rules, "
                "stores them in a SQLite CRM and returns a draft customer reply. Demo data is synthetic.",
    version="1.0.0",
)


class LeadIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=5000,
                         examples=["hi burst pipe in kitchen!! e15 2gb pls come asap"])
    channel: Literal["whatsapp", "webform", "email", "other"] = "whatsapp"
    received_at: str | None = Field(None, description="Optional timestamp, e.g. 2026-12-21 09:30")
    customer_name: str | None = None


class LeadOut(BaseModel):
    lead_id: str
    channel: str
    niche: str
    service_type: str
    urgency: str
    postcode: str | None
    lead_score: str
    quote_min_gbp: float | None
    quote_max_gbp: float | None
    missing_fields: list[str]
    target_sla_minutes: int
    draft_reply: str
    engine: str
    data_label: str


def process_lead(message: str, channel: str = "whatsapp", received_at: str | None = None,
                 customer_name: str | None = None, lead_id: str | None = None) -> dict:
    """Triage one enquiry and store it. Shared by the API and the batch pipeline."""
    with crm_store.connect() as conn:
        lid = lead_id or crm_store.next_lead_id(conn)
    result = triage(message, channel=channel, lead_id=lid).to_dict()
    record = {
        "lead_id": lid,
        "received_at": received_at or datetime.now().strftime("%Y-%m-%d %H:%M"),
        "channel": channel,
        "raw_message": message,
        **{k: result[k] for k in (
            "customer_name", "niche", "service_type", "urgency", "postcode", "postcode_precision", "bedrooms",
            "lead_score", "lead_points", "quote_min_gbp", "quote_max_gbp", "missing_fields", "target_sla_minutes",
            "draft_reply", "engine")},
        "data_label": "SYNTHETIC",
    }
    if customer_name:
        record["customer_name"] = customer_name
    return crm_store.insert_lead(record)


def _split(v) -> list[str]:
    return [s.strip() for s in str(v or "").split(";") if s.strip()]


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "data_label": "SYNTHETIC"}


@app.post("/webhook/lead", response_model=LeadOut)
def webhook_lead(lead: LeadIn) -> dict:
    stored = process_lead(lead.message, lead.channel, lead.received_at, lead.customer_name)
    return {
        "lead_id": stored["lead_id"],
        "channel": stored["channel"],
        "niche": stored["niche"],
        "service_type": stored["service_type"],
        "urgency": stored["urgency"],
        "postcode": stored["postcode"],
        "lead_score": stored["lead_score"],
        "quote_min_gbp": stored["quote_min_gbp"],
        "quote_max_gbp": stored["quote_max_gbp"],
        "missing_fields": _split(stored["missing_fields"]),
        "target_sla_minutes": stored["target_sla_minutes"],
        "draft_reply": stored["draft_reply"],
        "engine": stored["engine"],
        "data_label": "SYNTHETIC demo - draft reply for staff review before sending",
    }


@app.get("/leads")
def get_leads(lead_score: str | None = Query(None, pattern="^(hot|warm|cold)$"),
              urgency: str | None = Query(None, pattern="^(emergency|standard|flexible)$"),
              niche: str | None = None, limit: int = Query(500, ge=1, le=5000)) -> dict:
    rows = crm_store.list_leads(lead_score, urgency, niche, limit)
    for r in rows:
        r["missing_fields"] = _split(r["missing_fields"])
    return {"count": len(rows), "data_label": "SYNTHETIC", "leads": rows}


@app.get("/metrics")
def get_metrics() -> dict:
    return compute_metrics(crm_store.leads_dataframe())
