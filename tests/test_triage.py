"""Tests for the triage engine, CRM webhook API and Streamlit app (synthetic demo data)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.triage_engine import classify_urgency, extract_bedrooms, extract_postcode, triage  # noqa: E402


# ---------------------------------------------------------------- extraction
def test_emergency_burst_pipe_extraction():
    r = triage("hi burst pipe in kitchen!! e151xy pls come asap", "whatsapp")
    assert r.service_type == "burst_pipe"
    assert r.niche == "plumbing_heating"
    assert r.urgency == "emergency"
    assert r.postcode == "E15 1XY"
    assert r.lead_score == "hot"
    assert r.target_sla_minutes == 15
    assert r.missing_fields == []
    assert r.quote_min_gbp < r.quote_max_gbp
    assert "https://example.com/book/" in r.draft_reply


def test_cleaning_quote_uses_bedrooms():
    small = triage("end of tenancy clean for my 1 bed flat, moving out friday. E6 1AA", "whatsapp")
    large = triage("end of tenancy clean for my 4 bed house, moving out friday. E6 1AA", "whatsapp")
    assert small.service_type == large.service_type == "end_of_tenancy_clean"
    assert small.bedrooms == 1 and large.bedrooms == 4
    assert small.quote_max_gbp < large.quote_max_gbp


def test_studio_counts_as_size():
    assert extract_bedrooms("deep clean for my studio flat") == 0
    r = triage("deep clean for my studio flat in IG1 1BA please", "webform")
    assert "property_size" not in r.missing_fields


def test_postcode_forms():
    assert extract_postcode("postcode e16 2qt") == ("E16 2QT", "full")
    assert extract_postcode("we're in e6") == ("E6", "district")
    assert extract_postcode("burst pipe flooding the hallway!! e63bb area") == ("E6 3BB", "full")
    assert extract_postcode("need a 2 bed clean")[0] is None


def test_coverage_question_is_not_a_location():
    r = triage("hi do you cover e7? looking for a plumber for a few small jobs, whenever you're free")
    assert r.postcode is None
    assert "postcode" in r.missing_fields


# ---------------------------------------------------------------- edge cases
def test_missing_info_triggers_clarifying_question():
    r = triage("Hello, looking for a tenancy clean quote please. Thanks")
    assert set(r.missing_fields) == {"postcode", "property_size"}
    assert "postcode" in r.draft_reply and "bedrooms" in r.draft_reply
    assert r.lead_score == "cold"


def test_emergency_without_postcode_is_still_hot_and_asks_for_postcode():
    r = triage("no heating and no hot water since last night, boiler keeps locking out. need someone urgent")
    assert r.urgency == "emergency"
    assert r.lead_score == "hot"
    assert r.target_sla_minutes == 15
    assert "postcode" in r.missing_fields
    assert "postcode" in r.draft_reply.lower()


def test_negated_urgency_is_not_emergency():
    assert classify_urgency("boiler making a noise, not urgent, whenever suits") == "flexible"
    assert classify_urgency("boiler making a noise") == "standard"


def test_gas_leak_reply_includes_safety_advice():
    r = triage("I can smell gas near the boiler, urgent please. E14 5AB")
    assert r.service_type == "gas_leak" and r.urgency == "emergency"
    assert "0800 111 999" in r.draft_reply


def test_dental_does_not_require_postcode():
    r = triage("Hi, how much does teeth whitening cost? Just looking into it for now")
    assert r.niche == "dental_aesthetic_clinic"
    assert r.missing_fields == []
    assert r.urgency == "flexible"


def test_unknown_service_is_flagged():
    r = triage("Hi, can someone call me back please?")
    assert r.service_type == "unknown"
    assert "service_type" in r.missing_fields
    assert r.quote_min_gbp is None


def test_email_reply_has_signoff_and_name():
    r = triage("Subject: Plumbing enquiry\n\nHello,\n\nBoiler broken, no heating. Can you come today??\n\nMany thanks\nEmily",
               "email", "ENQ-001")
    assert r.customer_name == "Emily"
    assert r.draft_reply.startswith("Hi Emily")
    assert "Kind regards" in r.draft_reply


def test_deterministic():
    msg = "URGENT end of tenancy clean needed tomorrow!! 2 bed flat. ig11 7qx"
    assert triage(msg).to_dict() == triage(msg).to_dict()


def test_llm_hook_off_by_default(monkeypatch):
    monkeypatch.delenv("TRIAGE_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert triage("boiler service please E6 1AA").engine == "rules"


# ---------------------------------------------------------------- generator + pipeline
def test_generator_is_reproducible_and_labelled():
    from src.generate_enquiries import generate
    a, b = generate(), generate()
    assert len(a) == 60
    assert a.equals(b)
    assert a["data_label"].str.contains("SYNTHETIC").all()
    assert set(a["channel"]) <= {"whatsapp", "webform", "email"}
    assert a["true_niche"].nunique() == 3


# ---------------------------------------------------------------- API
@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CRM_DB_PATH", str(tmp_path / "test_crm.db"))
    from fastapi.testclient import TestClient
    from src.api import app
    return TestClient(app)


def test_webhook_lead_stores_and_returns_triage(client):
    resp = client.post("/webhook/lead", json={
        "message": "Toilet blocked and overflowing!! need someone urgently. We're in e6",
        "channel": "whatsapp",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["service_type"] == "blocked_drain"
    assert body["urgency"] == "emergency"
    assert body["postcode"] == "E6"
    assert body["lead_score"] == "hot"
    assert body["draft_reply"]
    assert "SYNTHETIC" in body["data_label"]

    leads = client.get("/leads").json()
    assert leads["count"] == 1
    assert leads["leads"][0]["lead_id"] == body["lead_id"]


def test_webhook_rejects_empty_message(client):
    assert client.post("/webhook/lead", json={"message": ""}).status_code == 422


def test_metrics_endpoint(client):
    assert client.get("/metrics").json()["total_enquiries"] == 0
    for msg in ["burst pipe!! come asap E15 1XY", "how much for a boiler service? no rush E12 6AB",
                "end of tenancy clean quote please"]:
        client.post("/webhook/lead", json={"message": msg, "channel": "webform"})
    m = client.get("/metrics").json()
    assert m["total_enquiries"] == 3
    assert sum(m["lead_score_breakdown"].values()) == 3
    assert m["urgent_leads_caught"] == 1
    assert m["missing_info_count"] == 1
    assert m["pipeline_value_min_gbp"] <= m["pipeline_value_midpoint_gbp"] <= m["pipeline_value_max_gbp"]
    hot = client.get("/leads", params={"lead_score": "hot"}).json()
    assert hot["count"] >= 1


def test_leads_filter_validation(client):
    assert client.get("/leads", params={"lead_score": "boiling"}).status_code == 422


# ---------------------------------------------------------------- Streamlit
def test_streamlit_app_smoke():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception
    at.button[0].click().run()
    assert not at.exception
    assert len(at.metric) >= 4
