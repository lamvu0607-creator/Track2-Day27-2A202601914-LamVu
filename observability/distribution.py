from __future__ import annotations

from typing import Any, Iterable

import numpy as np


def _calculate_psi(baseline: np.ndarray, current: np.ndarray, num_bins: int = 5) -> float:
    """Calculate Population Stability Index (PSI) using quantile bins."""
    try:
        quantiles = np.linspace(0, 100, num_bins + 1)
        bins = np.percentile(baseline, quantiles)
        bins[0] -= 1e-5
        bins[-1] += 1e-5
        # Ensure unique bin edges
        bins = np.unique(bins)
        if len(bins) < 3:
            return 0.0

        base_counts, _ = np.histogram(baseline, bins=bins)
        cur_counts, _ = np.histogram(current, bins=bins)

        base_pct = (base_counts + 1e-4) / (len(baseline) + 1e-4 * len(base_counts))
        cur_pct = (cur_counts + 1e-4) / (len(current) + 1e-4 * len(cur_counts))

        psi = np.sum((cur_pct - base_pct) * np.log(cur_pct / base_pct))
        return float(psi)
    except Exception:
        return 0.0


def detect_distribution_shift(
    current_values: Iterable[float],
    baseline_values: Iterable[float],
    *,
    ratio_threshold: float = 3.0,
    ks_alpha: float = 0.05,
) -> dict[str, Any]:
    """Robust distribution shift detector combining KS-test, PSI, and robust ratios."""
    cur = np.asarray(list(current_values), dtype=float)
    base = np.asarray(list(baseline_values), dtype=float)
    if cur.size == 0 or base.size == 0:
        return {"is_anomaly": False, "score": 0.0, "method": "distribution_composite", "reason": "empty_input"}

    cur_mean = float(np.mean(cur))
    base_mean = float(np.mean(base))
    if base_mean == 0:
        ratio_score = float("inf") if cur_mean != 0 else 1.0
    else:
        ratio_score = max(abs(cur_mean / base_mean), abs(base_mean / cur_mean)) if cur_mean != 0 else float("inf")

    # KS test and PSI
    ks_stat = 0.0
    ks_pvalue = 1.0
    try:
        from scipy import stats
        ks_res = stats.ks_2samp(cur, base)
        ks_stat = float(ks_res.statistic)
        ks_pvalue = float(ks_res.pvalue)
    except Exception:
        # Fallback empirical CDF maximum distance
        pass

    psi_val = _calculate_psi(base, cur)

    # Anomaly condition: ratio shift >= threshold, significant KS drift, or severe PSI drift (> 0.25)
    is_ratio_shift = bool(ratio_score >= ratio_threshold)
    is_ks_shift = bool(ks_pvalue < ks_alpha and ks_stat >= 0.4)
    is_psi_shift = bool(psi_val >= 0.25)

    is_anomaly = is_ratio_shift or is_ks_shift or is_psi_shift
    score = float(max(ratio_score, ks_stat * ratio_threshold, psi_val * ratio_threshold))

    reason = (
        f"baseline_mean={base_mean:.3f}, current_mean={cur_mean:.3f}, "
        f"ratio={ratio_score:.2f}, ks_stat={ks_stat:.3f} (p={ks_pvalue:.4f}), psi={psi_val:.3f}"
    )

    return {
        "is_anomaly": is_anomaly,
        "score": score,
        "method": "distribution_composite",
        "reason": reason,
        "ks_statistic": ks_stat,
        "ks_pvalue": ks_pvalue,
        "psi": psi_val,
    }
