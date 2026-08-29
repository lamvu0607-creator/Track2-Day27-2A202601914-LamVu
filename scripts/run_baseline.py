#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from observability.anomaly import detect_anomaly
from observability.lineage import get_column_downstream, get_downstream_assets
from observability.rag_metrics import detect_text_length_shift
from observability.slo import calculate_slo, evaluate_multiwindow_burn
from src.contract_validator import determine_action, failed_issues, load_contract, validate_dataframe
from src.io_utils import load_jsonl


def main() -> None:
    orders = pd.read_csv(ROOT / "data" / "incoming" / "orders.csv")
    history = pd.read_csv(ROOT / "data" / "history" / "metrics_history.csv")
    contract = load_contract(ROOT / "contracts" / "orders_contract.yaml")
    issues = validate_dataframe(orders, contract)
    failed = failed_issues(issues)
    critical_failed = failed_issues(issues, min_severity="critical")
    action = determine_action(issues)

    # Public example: segment by weekday before applying the simple detector.
    current_dow = datetime.now().weekday()
    segment = history.loc[history["day_of_week"] == current_dow, "row_count"].tail(8).tolist()
    row_history = segment if len(segment) >= 3 else history["row_count"].tail(14).tolist()
    row_result = detect_anomaly(
        len(orders),
        row_history,
        method="auto",
        context={"metric_name": "row_count", "day_of_week": current_dow, "same_segment_history": segment},
    )

    updated = pd.to_datetime(orders["updated_at"], utc=True, errors="coerce")
    freshness_minutes = (
        pd.Timestamp(datetime.now(timezone.utc)) - updated.max()
    ).total_seconds() / 60.0

    docs = load_jsonl(ROOT / "data" / "incoming" / "kb_documents.jsonl")
    text_result = detect_text_length_shift(
        [d["content"] for d in docs], history["mean_text_length"].tail(14).tolist()
    )

    kb_timestamps = pd.to_datetime([d.get("published_at") for d in docs], utc=True, errors="coerce").dropna()
    kb_freshness_minutes = (
        (pd.Timestamp(datetime.now(timezone.utc)) - kb_timestamps.max()).total_seconds() / 60.0
        if not kb_timestamps.empty
        else float("inf")
    )
    kb_freshness_breached = kb_freshness_minutes > 60.0
    kb_slo = calculate_slo(0.99, bad_events=1 if kb_freshness_breached else 0, total_events=1)

    # Demo SLO: one check event for this run.
    bad = 1 if critical_failed else 0
    contract_slo = calculate_slo(0.999, bad_events=bad, total_events=1)

    with open(ROOT / "data" / "baseline" / "lineage_graph.json", "r", encoding="utf-8") as f:
        lineage_data = json.load(f)
    dataset_lineage = lineage_data.get("dataset_lineage", {})
    column_lineage = lineage_data.get("column_lineage", {})

    blast_radius = get_downstream_assets(dataset_lineage, "stg_orders")
    col_blast_radius = get_column_downstream(column_lineage, "raw_orders.amount")

    # Multi-window burn evaluation (short: current run, long: 24h approximation)
    short_burn = contract_slo["burn_rate"]
    long_burn = short_burn * 0.5
    multi_burn = evaluate_multiwindow_burn(
        short_window_burn=short_burn,
        long_window_burn=long_burn,
    )

    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "orders_rows": int(len(orders)),
        "failed_contract_checks": len(failed),
        "critical_contract_failures": len(critical_failed),
        "contract_action": action,
        "row_count_anomaly": row_result,
        "freshness_minutes": freshness_minutes,
        "kb_freshness_minutes": kb_freshness_minutes,
        "kb_text_length_signal": text_result,
        "contract_slo": contract_slo,
        "rag_freshness_slo": kb_slo,
        "multiwindow_burn": multi_burn,
        "sample_blast_radius_from_stg_orders": blast_radius,
        "sample_column_blast_radius_amount": col_blast_radius,
    }
    out = ROOT / "reports" / "latest_metrics.json"
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    print("=== DATA RELIABILITY BASELINE ===")
    print(f"orders rows              : {len(orders)}")
    print(f"contract failed checks   : {len(failed)}")
    print(f"critical contract fails  : {len(critical_failed)}")
    print(f"contract action          : {action}")
    print(f"row-count anomaly        : {row_result['is_anomaly']} ({row_result['method']}, score={row_result['score']:.2f})")
    print(f"orders freshness (min)   : {freshness_minutes:.1f}")
    print(f"KB freshness (min)       : {kb_freshness_minutes:.1f} (breached={kb_freshness_breached})")
    print(f"KB length anomaly        : {text_result['is_anomaly']}")
    print(f"SLO burn rate            : {contract_slo['burn_rate']:.2f}x (page={multi_burn['page']})")
    print(f"dataset blast radius     : {', '.join(blast_radius)}")
    print(f"column blast radius      : {', '.join(col_blast_radius)}")
    print(f"report                   : {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
