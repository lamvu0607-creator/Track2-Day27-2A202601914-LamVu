from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

from student_api import (
    column_downstream,
    detect_distribution,
    detect_metric,
    downstream_assets,
    multiwindow_burn,
    rag_embedding_shift,
    validate_orders,
)
from src.contract_validator import determine_action, quarantine_records

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "contracts" / "orders_contract.yaml"


def test_contract_type_drift_is_detected():
    df = pd.DataFrame([
        {
            "order_id": "not_an_integer",
            "customer_id": "C1",
            "amount": 50.0,
            "currency": "USD",
            "status": "completed",
            "created_at": "2026-08-29T10:00:00Z",
            "updated_at": "2026-08-29T10:05:00Z",
        }
    ])
    issues = validate_orders(df, CONTRACT)
    type_issues = [i for i in issues if i["check"] == "type" and i["column"] == "order_id"]
    assert len(type_issues) > 0
    assert not type_issues[0]["passed"]


def test_contract_freshness_stale_detected():
    now = datetime.now(timezone.utc)
    df = pd.DataFrame([
        {
            "order_id": 100,
            "customer_id": "C1",
            "amount": 50.0,
            "currency": "USD",
            "status": "completed",
            "created_at": (now - timedelta(hours=5)).isoformat(),
            "updated_at": (now - timedelta(hours=4)).isoformat(),
        }
    ])
    issues = validate_orders(df, CONTRACT, reference_time=now)
    freshness_issues = [i for i in issues if i["check"] == "freshness"]
    assert len(freshness_issues) > 0
    assert not freshness_issues[0]["passed"]


def test_quarantine_records_and_actions():
    df = pd.DataFrame([
        {
            "order_id": 1,
            "customer_id": "C1",
            "amount": 10.0,
            "currency": "USD",
            "status": "completed",
            "created_at": "2026-08-29T10:00:00Z",
            "updated_at": "2026-08-29T10:05:00Z",
        },
        {
            "order_id": 1,  # Duplicate PK
            "customer_id": "C2",
            "amount": -5.0,  # Invalid amount
            "currency": "INVALID",
            "status": "unknown",
            "created_at": "2026-08-29T10:00:00Z",
            "updated_at": "2026-08-29T10:05:00Z",
        },
    ])
    import yaml
    with open(CONTRACT, "r", encoding="utf-8") as f:
        contract_dict = yaml.safe_load(f)
    clean_df, quarantined_df = quarantine_records(df, contract_dict)
    assert len(quarantined_df) == 2  # Both rows affected by duplicate PK
    
    issues = validate_orders(df, CONTRACT)
    action = determine_action(issues)
    assert action == "block"


def test_column_lineage_transitive_traversal():
    column_graph = {
        "raw_orders.amount": ["stg_orders.amount_usd"],
        "stg_orders.amount_usd": ["fct_daily_revenue.daily_revenue"],
        "fct_daily_revenue.daily_revenue": ["ceo_revenue_dashboard.revenue"],
    }
    result = column_downstream(column_graph, "raw_orders.amount")
    assert result == [
        "stg_orders.amount_usd",
        "fct_daily_revenue.daily_revenue",
        "ceo_revenue_dashboard.revenue",
    ]


def test_multiwindow_burn_sustained_fast_burn_pages():
    # Sustained 14.4x burn pages
    res = multiwindow_burn(short_window_burn=15.0, long_window_burn=14.5)
    assert res["page"] is True
    assert res["severity"] == "critical"


def test_multiwindow_burn_transient_spike_does_not_page():
    # Transient spike (short window 15x, long window 0.5x) should not page
    res = multiwindow_burn(short_window_burn=15.0, long_window_burn=0.5)
    assert res["page"] is False
    assert "transient_spike" in res["reason"]


def test_zero_mad_robust_detection():
    # Majority identical values (MAD = 0)
    history = [100.0, 100.0, 100.0, 100.0, 102.0]
    # Current is identical -> not anomaly
    assert detect_metric(100.0, history, method="mad")["is_anomaly"] is False
    # Current deviates drastically -> should be detected
    assert detect_metric(500.0, history, method="mad")["is_anomaly"] is True


def test_seasonality_context_aware_anomaly():
    # Day-of-week / segmented history provided via context
    overall_history = [1000, 1050, 980, 1020, 1000]
    weekend_segment = [300, 310, 290, 305, 300]
    
    # 315 on weekend would look like a massive drop under overall_history,
    # but context-aware auto mode uses same_segment_history
    res = detect_metric(
        315,
        overall_history,
        method="auto",
        context={"same_segment_history": weekend_segment, "day_of_week": 6},
    )
    assert res["is_anomaly"] is False


def test_rag_embedding_collapse_detected():
    baseline_norms = [1.0, 0.98, 1.02, 0.99, 1.01]
    collapsed_norms = [0.00001, 0.0, 0.00002]
    result = rag_embedding_shift(collapsed_norms, baseline_norms)
    assert result["is_anomaly"] is True


def test_distribution_ks_and_psi_detected():
    import numpy as np
    np.random.seed(42)
    baseline = np.random.normal(100, 10, 50).tolist()
    shifted = np.random.normal(150, 10, 50).tolist()
    res = detect_distribution(shifted, baseline)
    assert res["is_anomaly"] is True
    assert "ks_stat" in res["reason"]
