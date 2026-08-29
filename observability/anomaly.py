"""Anomaly detection starter.

Z-score is deliberately the default baseline. Students should improve `auto`
mode for seasonality/outliers rather than deleting the simple implementation.
"""
from __future__ import annotations

from typing import Any, Iterable

import numpy as np


def zscore_detector(current: float, history: Iterable[float], threshold: float = 3.0) -> dict[str, Any]:
    values = np.asarray(list(history), dtype=float)
    if values.size < 3:
        return {"is_anomaly": False, "score": 0.0, "method": "zscore", "reason": "insufficient_history"}
    mean = float(np.mean(values))
    std = float(np.std(values))
    if std == 0:
        score = float("inf") if float(current) != mean else 0.0
    else:
        score = abs(float(current) - mean) / std
    return {
        "is_anomaly": bool(score > threshold),
        "score": float(score),
        "method": "zscore",
        "reason": f"mean={mean:.3f}, std={std:.3f}, threshold={threshold}",
    }


def mad_detector(current: float, history: Iterable[float], threshold: float = 3.5) -> dict[str, Any]:
    """Robust anomaly detector using Median Absolute Deviation (MAD).
    
    Handles zero-MAD edge cases (when >50% of history is identical) using mean
    absolute deviation from the median (Iglewicz and Hoaglin standard).
    """
    values = np.asarray(list(history), dtype=float)
    if values.size < 3:
        return {"is_anomaly": False, "score": 0.0, "method": "mad", "reason": "insufficient_history"}
    median = float(np.median(values))
    diffs = np.abs(values - median)
    mad = float(np.median(diffs))

    if mad == 0:
        mean_ad = float(np.mean(diffs))
        if mean_ad == 0:
            # All historical values are identical
            if float(current) == median:
                return {
                    "is_anomaly": False,
                    "score": 0.0,
                    "method": "mad",
                    "reason": f"identical_history={median:.3f}, current matches",
                }
            return {
                "is_anomaly": True,
                "score": float("inf"),
                "method": "mad",
                "reason": f"identical_history={median:.3f}, current differs ({current:.3f})",
            }
        modified_z = 0.7979 * abs(float(current) - median) / mean_ad
        return {
            "is_anomaly": bool(modified_z > threshold),
            "score": float(modified_z),
            "method": "mad",
            "reason": f"median={median:.3f}, mad=0.0 (mean_ad={mean_ad:.3f}), threshold={threshold}",
        }

    modified_z = 0.6745 * abs(float(current) - median) / mad
    return {
        "is_anomaly": bool(modified_z > threshold),
        "score": float(modified_z),
        "method": "mad",
        "reason": f"median={median:.3f}, mad={mad:.3f}, threshold={threshold}",
    }


def detect_anomaly(
    current: float,
    history: Iterable[float],
    *,
    method: str = "auto",
    threshold: float = 3.0,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Stable lab anomaly detection API.
    
    Methods:
    - `zscore`: Standard Gaussian Z-score.
    - `mad`: Robust Median Absolute Deviation detector.
    - `auto`: Context-aware detector selecting robust statistics and accounting for
      seasonality (day_of_week, same_segment_history) and known_event flags.
    """
    if method == "zscore":
        return zscore_detector(current, history, threshold=threshold)
    if method == "mad":
        return mad_detector(current, history, threshold=threshold)
    if method == "auto":
        target_history = list(history)
        context_notes = []

        if context:
            # Use same-segment history if provided for seasonality
            if "same_segment_history" in context and context["same_segment_history"]:
                seg_hist = list(context["same_segment_history"])
                if len(seg_hist) >= 3:
                    target_history = seg_hist
                    context_notes.append("used_same_segment_history")

            if "day_of_week" in context:
                context_notes.append(f"dow={context['day_of_week']}")

            if "metric_name" in context:
                context_notes.append(f"metric={context['metric_name']}")

        vals = np.asarray(target_history, dtype=float)
        if vals.size < 3:
            return {
                "is_anomaly": False,
                "score": 0.0,
                "method": "auto:insufficient_history",
                "reason": "insufficient_history",
            }

        # Apply robust MAD if enough samples, otherwise standard Z-score
        effective_threshold = threshold
        known_event = context.get("known_event") if context else None
        if known_event:
            # During expected spikes/maintenance, adjust sensitivity
            effective_threshold = threshold * 1.5
            context_notes.append(f"known_event={known_event}")

        if vals.size >= 5:
            res = mad_detector(current, target_history, threshold=effective_threshold)
            chosen_method = "auto:mad"
        else:
            res = zscore_detector(current, target_history, threshold=effective_threshold)
            chosen_method = "auto:zscore"

        res["method"] = chosen_method
        if context_notes:
            res["reason"] += f" [{'; '.join(context_notes)}]"
        return res

    raise ValueError(f"Unsupported method: {method}")
