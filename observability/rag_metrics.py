from __future__ import annotations

from typing import Any, Iterable

import numpy as np

from observability.anomaly import zscore_detector


def approximate_token_lengths(texts: Iterable[str]) -> list[int]:
    # Deliberately simple proxy; no tokenizer/model download needed.
    return [len(str(t).split()) for t in texts]


def detect_text_length_shift(
    current_texts: Iterable[str],
    baseline_batch_means: Iterable[float],
    *,
    threshold: float = 3.0,
) -> dict[str, Any]:
    lengths = approximate_token_lengths(current_texts)
    current_mean = float(np.mean(lengths)) if lengths else 0.0
    result = zscore_detector(current_mean, baseline_batch_means, threshold=threshold)
    result["metric"] = "mean_text_length"
    result["current_mean"] = current_mean
    return result


def detect_embedding_norm_shift(
    current_norms: Iterable[float],
    baseline_norms: Iterable[float],
    *,
    threshold: float = 3.0,
) -> dict[str, Any]:
    """Detect embedding-space drift, vector collapse, or norm distortion."""
    cur = np.asarray(list(current_norms), dtype=float)
    base = np.asarray(list(baseline_norms), dtype=float)

    if cur.size == 0 or base.size == 0:
        return {
            "is_anomaly": False,
            "score": 0.0,
            "method": "embedding_norm",
            "reason": "empty_input",
            "metric": "embedding_norm",
        }

    cur_mean = float(np.mean(cur))
    base_mean = float(np.mean(base))

    # Vector collapse check (norms approaching zero)
    if cur_mean < 1e-3 and base_mean >= 0.1:
        return {
            "is_anomaly": True,
            "score": float("inf"),
            "method": "embedding_norm_collapse",
            "reason": f"vector_collapse_detected: current_norm_mean={cur_mean:.6f} vs baseline={base_mean:.3f}",
            "metric": "embedding_norm",
            "current_mean": cur_mean,
        }

    # Z-score on distribution of batch norms
    if base.size >= 3:
        result = zscore_detector(cur_mean, base, threshold=threshold)
        result["metric"] = "embedding_norm"
        result["current_mean"] = cur_mean
        result["method"] = "norm_zscore"
        return result

    # Fallback to ratio
    diff = abs(cur_mean - base_mean) / (base_mean + 1e-6)
    is_anomaly = diff > (threshold * 0.2)
    return {
        "is_anomaly": is_anomaly,
        "score": float(diff),
        "method": "norm_ratio",
        "reason": f"current_norm={cur_mean:.3f}, base_norm={base_mean:.3f}, diff={diff:.3f}",
        "metric": "embedding_norm",
        "current_mean": cur_mean,
    }
