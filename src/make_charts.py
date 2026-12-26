"""Static portfolio charts (synthetic demo data).

Usage:  python src/make_charts.py
Writes charts/01_leads_by_service_urgency.png, 02_pipeline_value_by_score.png, 03_admin_time_saved_roi.png
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.metrics import MANUAL_MINUTES_PER_ENQUIRY, REVIEW_MINUTES_PER_ENQUIRY  # noqa: E402
from src.triage_engine import NICHE_LABELS, SERVICE_LABELS  # noqa: E402

CHARTS = ROOT / "charts"
FOOTER = "Synthetic / example data - 60 generated enquiries, not real customers"

URGENCY_COLORS = {"emergency": "#C0392B", "standard": "#2E86AB", "flexible": "#A8DADC"}
SCORE_COLORS = {"hot": "#C0392B", "warm": "#F4A261", "cold": "#5B8FB9"}

plt.rcParams.update({
    "font.size": 11, "axes.titlesize": 14, "axes.titleweight": "bold", "axes.spines.top": False,
    "axes.spines.right": False, "figure.facecolor": "white", "axes.facecolor": "white",
})


def _footer(fig):
    fig.text(0.01, 0.01, FOOTER, fontsize=8.5, color="#666666", ha="left")


def chart_leads_by_service(df: pd.DataFrame) -> Path:
    ct = pd.crosstab(df["service_type"], df["urgency"])
    for u in URGENCY_COLORS:
        if u not in ct:
            ct[u] = 0
    ct["total"] = ct.sum(axis=1)
    ct = ct.sort_values("total")
    labels = [SERVICE_LABELS.get(s, s) for s in ct.index]
    fig, ax = plt.subplots(figsize=(10, 7))
    left = np.zeros(len(ct))
    for u in ("emergency", "standard", "flexible"):
        vals = ct[u].values
        ax.barh(labels, vals, left=left, color=URGENCY_COLORS[u], label=u.capitalize(), edgecolor="white")
        left += vals
    for i, t in enumerate(ct["total"].values):
        ax.text(t + 0.08, i, str(int(t)), va="center", fontsize=10)
    ax.set_xlabel("Enquiries")
    ax.set_xlim(0, ct["total"].max() + 1)
    ax.set_title("Inbound enquiries by service and urgency")
    ax.legend(title="Urgency", loc="lower right", frameon=False)
    _footer(fig)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    out = CHARTS / "01_leads_by_service_urgency.png"
    fig.savefig(out, dpi=160)
    plt.close(fig)
    return out


def chart_pipeline_by_score(df: pd.DataFrame, m: dict) -> Path:
    order = ["hot", "warm", "cold"]
    fig, ax = plt.subplots(figsize=(9, 6))
    x = np.arange(len(order))
    mids, los, his, counts = [], [], [], []
    for s in order:
        g = df[df["lead_score"] == s]
        lo = g["quote_min_gbp"].fillna(0).sum()
        hi = g["quote_max_gbp"].fillna(0).sum()
        los.append(lo); his.append(hi); mids.append((lo + hi) / 2); counts.append(len(g))
    bars = ax.bar(x, mids, color=[SCORE_COLORS[s] for s in order], width=0.6)
    ax.errorbar(x, mids, yerr=[np.array(mids) - np.array(los), np.array(his) - np.array(mids)],
                fmt="none", ecolor="#333333", capsize=8, lw=1.4)
    for i, b in enumerate(bars):
        ax.text(b.get_x() + b.get_width() / 2, his[i] + 150,
                f"£{mids[i]:,.0f}\n{counts[i]} leads", ha="center", va="bottom", fontsize=10.5)
    ax.set_xticks(x, [s.capitalize() for s in order])
    ax.set_ylabel("Estimated quote value (£, midpoint; bars = min–max band)")
    ax.set_ylim(0, max(his) * 1.25)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"£{v:,.0f}"))
    ax.set_title(f"Quoted pipeline value by lead score: £{m['pipeline_value_midpoint_gbp']:,.0f} midpoint in total")
    _footer(fig)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    out = CHARTS / "02_pipeline_value_by_score.png"
    fig.savefig(out, dpi=160)
    plt.close(fig)
    return out


def chart_admin_roi(m: dict) -> Path:
    vols = np.arange(5, 61, 5)
    manual = vols * MANUAL_MINUTES_PER_ENQUIRY / 60
    assisted = vols * REVIEW_MINUTES_PER_ENQUIRY / 60
    fig, ax = plt.subplots(figsize=(9.5, 6))
    ax.plot(vols, manual, marker="o", color="#7F8C8D", lw=2.2,
            label=f"Manual triage ({MANUAL_MINUTES_PER_ENQUIRY:g} min per enquiry)")
    ax.plot(vols, assisted, marker="o", color="#2E86AB", lw=2.2,
            label=f"Review drafted replies ({REVIEW_MINUTES_PER_ENQUIRY:g} min per enquiry)")
    ax.fill_between(vols, assisted, manual, color="#2E86AB", alpha=0.12, label="Admin time saved")
    v = m["enquiries_per_week"]
    saved = m["estimated_weekly_admin_hours_saved"]
    ax.axvline(v, color="#C0392B", ls="--", lw=1.3)
    ax.annotate(f"This demo: {v:g} enquiries/week\n≈ {saved:.1f} admin hours saved per week",
                xy=(v, v * (MANUAL_MINUTES_PER_ENQUIRY + REVIEW_MINUTES_PER_ENQUIRY) / 120),
                xytext=(v + 7, 2.0), fontsize=10.5,
                arrowprops=dict(arrowstyle="->", color="#C0392B"), color="#C0392B")
    ax.set_xlabel("Inbound enquiries per week")
    ax.set_ylabel("Admin hours per week")
    ax.set_title("Estimated weekly admin time: manual triage vs automated triage")
    ax.legend(frameon=False, loc="upper left")
    ax.set_xlim(5, 60)
    _footer(fig)
    fig.text(0.99, 0.01, "Timings are illustrative assumptions", fontsize=8.5, color="#666666", ha="right")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    out = CHARTS / "03_admin_time_saved_roi.png"
    fig.savefig(out, dpi=160)
    plt.close(fig)
    return out


def main() -> None:
    CHARTS.mkdir(exist_ok=True)
    df = pd.read_csv(ROOT / "results" / "crm_leads.csv", keep_default_na=False)
    df["quote_min_gbp"] = pd.to_numeric(df["quote_min_gbp"], errors="coerce")
    df["quote_max_gbp"] = pd.to_numeric(df["quote_max_gbp"], errors="coerce")
    m = json.loads((ROOT / "results" / "summary_metrics.json").read_text())
    for p in (chart_leads_by_service(df), chart_pipeline_by_score(df, m), chart_admin_roi(m)):
        print("wrote", p.relative_to(ROOT))


if __name__ == "__main__":
    main()
