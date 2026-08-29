#!/usr/bin/env python3
"""Great Expectations Core 1.21 workflow.

Demonstrates modern dataframe validation using:
- Expectation Suite
- Validation Definition
- Checkpoint
- Severity-based Actions (block / quarantine / alert / proceed)
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    import great_expectations as gx
except ImportError as exc:
    raise SystemExit("great_expectations is not installed. Run: pip install -r requirements.txt") from exc


def build_expectation_suite(context: gx.DataContext) -> gx.ExpectationSuite:
    suite_name = "orders_contract_suite"
    suite = context.suites.add(gx.ExpectationSuite(name=suite_name))

    # Core expectations based on orders contract
    expectations = [
        gx.expectations.ExpectColumnValuesToNotBeNull(
            column="order_id",
            notes="Primary key must never be null",
        ),
        gx.expectations.ExpectColumnValuesToBeUnique(
            column="order_id",
            notes="Primary key must be strictly unique",
        ),
        gx.expectations.ExpectColumnValuesToNotBeNull(
            column="customer_id",
            notes="Customer ID is required",
        ),
        gx.expectations.ExpectColumnValuesToBeBetween(
            column="amount",
            min_value=0,
            notes="Order amount cannot be negative",
        ),
        gx.expectations.ExpectColumnValuesToBeInSet(
            column="currency",
            value_set=["USD", "VND"],
            notes="Supported transactional currencies",
        ),
        gx.expectations.ExpectColumnValuesToBeInSet(
            column="status",
            value_set=["pending", "completed", "refunded", "cancelled"],
            notes="Standard order lifecycle statuses",
        ),
        gx.expectations.ExpectColumnValuesToNotBeNull(
            column="created_at",
            notes="Creation timestamp required",
        ),
        gx.expectations.ExpectColumnValuesToNotBeNull(
            column="updated_at",
            notes="Update timestamp required for freshness calculation",
        ),
    ]

    for exp in expectations:
        suite.add_expectation(exp)

    return suite


def run_gx_checkpoint(df: pd.DataFrame) -> dict[str, Any]:
    """Execute complete GX 1.21 Checkpoint flow."""
    context = gx.get_context()

    # Data Source & Asset
    data_source = context.data_sources.add_pandas("orders_source")
    asset = data_source.add_dataframe_asset(name="orders_asset")
    batch_definition = asset.add_batch_definition_whole_dataframe("orders_batch_def")

    # Expectation Suite
    suite = build_expectation_suite(context)

    # Validation Definition
    validation_definition = context.validation_definitions.add(
        gx.ValidationDefinition(
            name="orders_validation_definition",
            data=batch_definition,
            suite=suite,
        )
    )

    # Checkpoint
    checkpoint = context.checkpoints.add(
        gx.Checkpoint(
            name="orders_checkpoint",
            validation_definitions=[validation_definition],
        )
    )

    # Run Checkpoint
    checkpoint_result = checkpoint.run(batch_parameters={"dataframe": df})

    # Parse results and determine action
    all_success = checkpoint_result.success
    detailed_results = []
    failed_critical = False

    # Extract individual results
    for val_res in checkpoint_result.run_results.values():
        for res in getattr(val_res, "results", []):
            exp_config = getattr(res, "expectation_config", None)
            exp_type = getattr(exp_config, "type", "UnknownExpectation")
            column = getattr(exp_config, "kwargs", {}).get("column", "table")
            success = bool(getattr(res, "success", False))
            
            # Uniqueness and PK nullability are critical
            is_critical = column == "order_id" or (column == "amount" and not success)
            if not success and is_critical:
                failed_critical = True

            detailed_results.append({
                "expectation": exp_type,
                "column": column,
                "success": success,
                "critical": is_critical,
            })

    if failed_critical:
        action = "BLOCK_DOWNSTREAM_PIPELINE"
    elif not all_success:
        action = "QUARANTINE_INVALID_RECORDS"
    else:
        action = "PROCEED_TO_DBT_TRANSFORMATIONS"

    return {
        "success": all_success,
        "action": action,
        "results": detailed_results,
    }


def main() -> None:
    df = pd.read_csv(ROOT / "data" / "incoming" / "orders.csv")
    print("=== GREAT EXPECTATIONS 1.21 CHECKPOINT RUN ===")
    print(f"Validating {len(df)} records from incoming orders...")
    
    summary = run_gx_checkpoint(df)
    
    for r in summary["results"]:
        status = "[PASS]" if r["success"] else "[FAIL]"
        crit = " (CRITICAL)" if r["critical"] else ""
        print(f"  {status} {r['expectation']:<38} column={r['column']:<12}{crit}")

    print("\n--- Summary ---")
    print(f"Overall Result : {'PASS' if summary['success'] else 'FAIL'}")
    print(f"Triggered Action: {summary['action']}")


if __name__ == "__main__":
    main()
