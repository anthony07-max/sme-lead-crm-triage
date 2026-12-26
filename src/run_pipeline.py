"""Replay all synthetic enquiries through the triage engine into the CRM.

Usage:  python src/run_pipeline.py

Writes:
  data/crm.db                    SQLite CRM (rebuilt from scratch on each run)
  results/crm_leads.csv          Google Sheets-ready export of every triaged lead
  results/summary_metrics.json   headline metrics used by the README, charts and app
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import crm_store  # noqa: E402
from src.api import process_lead  # noqa: E402
from src.generate_enquiries import OUT_PATH, generate  # noqa: E402
from src.metrics import compute_metrics  # noqa: E402

RESULTS = ROOT / "results"


def main() -> None:
    if OUT_PATH.exists():
        enquiries = pd.read_csv(OUT_PATH, keep_default_na=False)
    else:
        enquiries = generate()
        OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        enquiries.to_csv(OUT_PATH, index=False)

    crm_store.reset()
    for r in enquiries.itertuples():
        process_lead(r.message, r.channel, r.received_at, lead_id=r.enquiry_id)

    leads = crm_store.leads_dataframe()
    csv_path = crm_store.export_csv(RESULTS / "crm_leads.csv")
    metrics = compute_metrics(leads, enquiries)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "summary_metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")

    print(f"Triaged {len(leads)} synthetic enquiries -> {csv_path.relative_to(ROOT)}")
    print(json.dumps({k: metrics[k] for k in (
        "total_enquiries", "lead_score_breakdown", "pipeline_value_min_gbp", "pipeline_value_max_gbp",
        "pipeline_value_midpoint_gbp", "urgent_leads_caught", "missing_info_rate_pct",
        "estimated_weekly_admin_hours_saved")}, indent=2))
    if "extraction_accuracy_vs_synthetic_labels" in metrics:
        print("accuracy:", metrics["extraction_accuracy_vs_synthetic_labels"])


if __name__ == "__main__":
    main()
