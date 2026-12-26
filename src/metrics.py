"""Headline CRM / ROI metrics computed from triaged leads (synthetic demo data)."""
from __future__ import annotations

import pandas as pd

# Admin-time assumptions (stated openly so an SME owner can swap in their own numbers).
MANUAL_MINUTES_PER_ENQUIRY = 8.0     # read, judge urgency, check price list, write reply, log in a sheet
REVIEW_MINUTES_PER_ENQUIRY = 1.5     # staff checks the drafted reply and presses send


def admin_hours_saved(enquiries_per_week: float, manual_minutes: float = MANUAL_MINUTES_PER_ENQUIRY,
                      review_minutes: float = REVIEW_MINUTES_PER_ENQUIRY,
                      hourly_cost_gbp: float = 14.50) -> dict:
    saved_per = max(manual_minutes - review_minutes, 0)
    weekly_hours = enquiries_per_week * saved_per / 60
    return {
        "enquiries_per_week": enquiries_per_week,
        "minutes_saved_per_enquiry": round(saved_per, 2),
        "weekly_hours_saved": round(weekly_hours, 2),
        "monthly_hours_saved": round(weekly_hours * 52 / 12, 2),
        "annual_hours_saved": round(weekly_hours * 52, 1),
        "weekly_admin_cost_saved_gbp": round(weekly_hours * hourly_cost_gbp, 2),
        "annual_admin_cost_saved_gbp": round(weekly_hours * 52 * hourly_cost_gbp, 2),
    }


def compute_metrics(df: pd.DataFrame, enquiries: pd.DataFrame | None = None) -> dict:
    n = int(len(df))
    if n == 0:
        return {"data_label": "SYNTHETIC", "total_enquiries": 0}

    score_counts = {k: int((df["lead_score"] == k).sum()) for k in ("hot", "warm", "cold")}
    urg_counts = {k: int((df["urgency"] == k).sum()) for k in ("emergency", "standard", "flexible")}
    qmin = df["quote_min_gbp"].fillna(0)
    qmax = df["quote_max_gbp"].fillna(0)
    qmid = (qmin + qmax) / 2
    missing_mask = df["missing_fields"].fillna("").astype(str).str.len() > 0

    received = pd.to_datetime(df["received_at"], errors="coerce")
    span_days = None
    if received.notna().sum() >= 2:
        span_days = (received.max().normalize() - received.min().normalize()).days + 1
    weeks = max((span_days or 7) / 7, 1e-9)
    per_week = n / weeks

    by_score_value = {
        k: {
            "leads": score_counts[k],
            "pipeline_min_gbp": round(float(qmin[df["lead_score"] == k].sum()), 2),
            "pipeline_max_gbp": round(float(qmax[df["lead_score"] == k].sum()), 2),
            "pipeline_mid_gbp": round(float(qmid[df["lead_score"] == k].sum()), 2),
        }
        for k in ("hot", "warm", "cold")
    }
    by_niche = {}
    for niche, g in df.groupby("niche"):
        by_niche[niche] = {
            "leads": int(len(g)),
            "emergency": int((g["urgency"] == "emergency").sum()),
            "hot": int((g["lead_score"] == "hot").sum()),
            "missing_info": int((g["missing_fields"].fillna("").astype(str).str.len() > 0).sum()),
            "pipeline_mid_gbp": round(float(((g["quote_min_gbp"].fillna(0) + g["quote_max_gbp"].fillna(0)) / 2).sum()), 2),
        }
    by_channel = {k: int(v) for k, v in df["channel"].value_counts().items()}

    missing_field_counts: dict[str, int] = {}
    for v in df.loc[missing_mask, "missing_fields"]:
        for f in str(v).split(";"):
            f = f.strip()
            if f:
                missing_field_counts[f] = missing_field_counts.get(f, 0) + 1

    hot_or_emergency = df[(df["lead_score"] == "hot") | (df["urgency"] == "emergency")]

    out = {
        "data_label": "SYNTHETIC - all enquiries are generated example data, not real customers",
        "total_enquiries": n,
        "period_start": str(received.min()) if received.notna().any() else None,
        "period_end": str(received.max()) if received.notna().any() else None,
        "period_days": span_days,
        "enquiries_per_week": round(per_week, 1),
        "by_channel": by_channel,
        "lead_score_breakdown": score_counts,
        "urgency_breakdown": urg_counts,
        "urgent_leads_caught": urg_counts["emergency"],
        "urgent_leads_caught_pct": round(100 * urg_counts["emergency"] / n, 1),
        "priority_queue_hot_or_emergency": int(len(hot_or_emergency)),
        "pipeline_value_min_gbp": round(float(qmin.sum()), 2),
        "pipeline_value_max_gbp": round(float(qmax.sum()), 2),
        "pipeline_value_midpoint_gbp": round(float(qmid.sum()), 2),
        "hot_pipeline_midpoint_gbp": by_score_value["hot"]["pipeline_mid_gbp"],
        "pipeline_by_lead_score": by_score_value,
        "by_niche": by_niche,
        "missing_info_count": int(missing_mask.sum()),
        "missing_info_rate": round(float(missing_mask.mean()), 4),
        "missing_info_rate_pct": round(100 * float(missing_mask.mean()), 1),
        "missing_field_counts": missing_field_counts,
        "auto_drafted_replies": int(df["draft_reply"].fillna("").astype(str).str.len().gt(0).sum()),
        "sla_minutes_by_urgency": {
            k: sorted(int(x) for x in df.loc[df["urgency"] == k, "target_sla_minutes"].unique())
            for k in ("emergency", "standard", "flexible")
        },
    }

    roi = admin_hours_saved(per_week)
    out["admin_time_assumptions"] = {
        "manual_minutes_per_enquiry": MANUAL_MINUTES_PER_ENQUIRY,
        "review_minutes_per_enquiry_with_pipeline": REVIEW_MINUTES_PER_ENQUIRY,
        "hourly_admin_cost_gbp": 14.50,
        "note": "Illustrative assumptions for the ROI estimate, not measured timings.",
    }
    out["estimated_weekly_admin_hours_saved"] = roi["weekly_hours_saved"]
    out["estimated_annual_admin_hours_saved"] = roi["annual_hours_saved"]
    out["estimated_annual_admin_cost_saved_gbp"] = roi["annual_admin_cost_saved_gbp"]
    out["admin_hours_manual_for_sample"] = round(n * MANUAL_MINUTES_PER_ENQUIRY / 60, 2)
    out["admin_hours_with_pipeline_for_sample"] = round(n * REVIEW_MINUTES_PER_ENQUIRY / 60, 2)

    if enquiries is not None and "true_service" in enquiries.columns:
        m = df.merge(enquiries, left_on="lead_id", right_on="enquiry_id", how="inner")
        if len(m):
            pc_pred = m["postcode"].fillna("").astype(str).str.upper().str.replace(" ", "")
            pc_true = m["true_postcode"].fillna("").astype(str).str.upper().str.replace(" ", "")
            out["extraction_accuracy_vs_synthetic_labels"] = {
                "service_type": round(float((m["service_type"] == m["true_service"]).mean()), 4),
                "urgency": round(float((m["urgency"] == m["true_urgency"]).mean()), 4),
                "postcode": round(float((pc_pred == pc_true).mean()), 4),
                "note": "Compared with the hidden labels written by the synthetic generator. "
                        "Accuracy on real customer messages would be lower and should be re-measured.",
            }
    return out
