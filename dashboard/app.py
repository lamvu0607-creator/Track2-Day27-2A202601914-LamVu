from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports" / "latest_metrics.json"
HISTORY = ROOT / "data" / "history" / "metrics_history.csv"

st.set_page_config(page_title="Data & AI Reliability Dashboard", layout="wide")
st.title("Data & AI Reliability Game Day")
st.caption("Production Data Observability, Contracts, Lineage, and SLO Dashboard")

if not REPORT.exists():
    st.warning("Run `python scripts/run_baseline.py` first to generate reports/latest_metrics.json")
    st.stop()

report = json.loads(REPORT.read_text(encoding="utf-8"))

# Incident Status Determination
slo = report.get("contract_slo", {})
multi_burn = report.get("multiwindow_burn", {})
action = report.get("contract_action", "pass")
is_paging = multi_burn.get("page", False)
critical_fails = report.get("critical_contract_failures", 0)
row_anomaly = report.get("row_count_anomaly", {}).get("is_anomaly", False)

if critical_fails > 0 or is_paging:
    st.error("🚨 **SYSTEM ALERT: ACTIVE INCIDENT (CRITICAL)** — Downstream pipelines blocked. On-call paged.")
elif row_anomaly or report.get("failed_contract_checks", 0) > 0:
    st.warning("⚠️ **SYSTEM WARNING: DEGRADED HEALTH** — Anomaly detected or warnings flagged. Quarantining records.")
else:
    st.success("✅ **SYSTEM HEALTHY** — All data contracts, SLOs, and distributions within targets.")

# Top-level KPI Metrics
m1, m2, m3, m4, m5, m6 = st.columns(6)
m1.metric("Orders Ingested", f"{report['orders_rows']:,}")
m2.metric("Freshness", f"{report['freshness_minutes']:.1f} min", delta="target <= 30m")
m3.metric("Contract Failures", report["failed_contract_checks"], delta=f"{critical_fails} critical", delta_color="inverse")
m4.metric("Contract Action", action.upper())
m5.metric("SLO Burn Rate", f"{slo.get('burn_rate', 0):.2f}x", delta=f"Paging: {is_paging}", delta_color="inverse")
budget_pct = slo.get("remaining_error_budget_fraction", 1.0) * 100
m6.metric("Remaining Budget", f"{budget_pct:.1f}%")

st.divider()

# Tabbed layout for deep observability
t_slo, t_contracts, t_lineage, t_history = st.tabs([
    "📈 SLO & Burn Rate",
    "📋 Data Contracts & Quarantine",
    "🕸️ Lineage & Blast Radius",
    "📊 Metric History & Seasonality",
])

with t_slo:
    st.subheader("Service Level Objectives & Google SRE Burn-Rate Policy")
    s_col1, s_col2 = st.columns(2)
    with s_col1:
        st.write("**SLO Configuration:**")
        st.write(f"- **Target Availability / Accuracy:** {slo.get('target', 0.999) * 100:.2f}%")
        st.write(f"- **Allowed Error Budget Rate:** {slo.get('allowed_bad_rate', 0.001) * 100:.3f}%")
        st.write(f"- **Actual Bad Event Rate:** {slo.get('actual_bad_rate', 0) * 100:.3f}%")
        st.write(f"- **SLO Breached:** {'YES' if slo.get('breached') else 'NO'}")
    with s_col2:
        st.write("**Multi-Window Burn-Rate Alerting:**")
        st.write(f"- **Short Window Burn Rate:** {multi_burn.get('short_window_burn', 0):.2f}x")
        st.write(f"- **Long Window Burn Rate:** {multi_burn.get('long_window_burn', 0):.2f}x")
        st.write(f"- **Policy Decision:** {multi_burn.get('severity', 'info').upper()} ({'PAGE' if is_paging else 'NO PAGE'})")
        st.write(f"- **Reason:** `{multi_burn.get('reason', 'N/A')}`")

with t_contracts:
    st.subheader("Data Contracts & Actions")
    st.write(f"**Action Determined:** `{action.upper()}`")
    st.write("- **Critical Failures:** Causes immediate pipeline blocking (`block`).")
    st.write("- **Warning Failures:** Triggers row-level isolation (`quarantine_records`).")
    st.write("- **Info / Clean:** Seamless flow to dbt transformations (`pass`).")
    st.json({
        "contract_failures": report.get("failed_contract_checks"),
        "critical_failures": report.get("critical_contract_failures"),
        "contract_action": action,
        "freshness_minutes": report.get("freshness_minutes"),
    })

with t_lineage:
    st.subheader("Lineage & Downstream Blast Radius")
    l_col1, l_col2 = st.columns(2)
    with l_col1:
        st.markdown("**Dataset-Level Downstream Assets (`stg_orders`):**")
        assets = report.get("sample_blast_radius_from_stg_orders", [])
        st.code("stg_orders\n └── " + "\n     └── ".join(assets), language="text")
    with l_col2:
        st.markdown("**Column-Level Downstream Lineage (`raw_orders.amount`):**")
        cols = report.get("sample_column_blast_radius_amount", [])
        st.code("raw_orders.amount\n └── " + "\n     └── ".join(cols), language="text")

with t_history:
    st.subheader("Historical Volume & Weekly Seasonality")
    if HISTORY.exists():
        df_hist = pd.read_csv(HISTORY)
        st.line_chart(df_hist.set_index("date")[["row_count", "avg_amount"]])
        st.caption("Note weekly cyclicality: Saturday and Sunday traffic drops to ~43% of weekday baseline.")

st.sidebar.markdown("### Operational Links")
st.sidebar.markdown("- **Owner:** Commerce Data Team (`commerce-data`)")
st.sidebar.markdown("- **Secondary Owner:** AI Support Team (`support-ai`)")
st.sidebar.markdown("- **Runbook:** [docs/LAB_GUIDE.md](file:///d:/AITHUCCHIEN/PHASE2/day27-track2-XuanTheDo-01847/docs/LAB_GUIDE.md)")
st.sidebar.markdown("- **Contract:** [contracts/orders_contract.yaml](file:///d:/AITHUCCHIEN/PHASE2/day27-track2-XuanTheDo-01847/contracts/orders_contract.yaml)")
