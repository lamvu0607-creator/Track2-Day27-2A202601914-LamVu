from __future__ import annotations

from typing import Any


def calculate_slo(target: float, bad_events: int, total_events: int) -> dict[str, Any]:
    if not 0 < target < 1:
        raise ValueError("target must be between 0 and 1 (exclusive)")
    if bad_events < 0 or total_events < 0 or bad_events > total_events:
        raise ValueError("invalid event counts")
    allowed_bad_rate = 1.0 - target
    if total_events == 0:
        return {
            "target": target,
            "actual_bad_rate": 0.0,
            "allowed_bad_rate": allowed_bad_rate,
            "burn_rate": 0.0,
            "remaining_error_budget_fraction": 1.0,
            "breached": False,
        }
    actual_bad_rate = bad_events / total_events
    burn_rate = actual_bad_rate / allowed_bad_rate
    consumed_fraction = min(1.0, actual_bad_rate / allowed_bad_rate)
    return {
        "target": target,
        "actual_bad_rate": actual_bad_rate,
        "allowed_bad_rate": allowed_bad_rate,
        "burn_rate": burn_rate,
        "remaining_error_budget_fraction": max(0.0, 1.0 - consumed_fraction),
        "breached": bool(actual_bad_rate > allowed_bad_rate),
    }


def evaluate_multiwindow_burn(
    *,
    short_window_burn: float,
    long_window_burn: float,
    burn_threshold: float = 1.0,
    policy: str = "sre_multiwindow",
) -> dict[str, Any]:
    """Evaluate multi-window multi-burn-rate alerting policy based on Google SRE standards.

    A page is triggered IF AND ONLY IF both short and long windows indicate sustained
    consumption exceeding the error budget rate. Transient spikes in the short window
    alone do not page on-call engineers.
    """
    short_burn = float(short_window_burn)
    long_burn = float(long_window_burn)

    # Sustained fast burn (e.g. 14.4x consumes 2% budget in 1h, 6x consumes 5% in 6h)
    if short_burn >= 14.4 and long_burn >= 14.4:
        return {
            "page": True,
            "severity": "critical",
            "reason": "critical_sustained_fast_burn (burn >= 14.4x across windows)",
            "short_window_burn": short_burn,
            "long_window_burn": long_burn,
        }

    if short_burn >= 6.0 and long_burn >= 6.0:
        return {
            "page": True,
            "severity": "critical",
            "reason": "sustained_fast_burn (burn >= 6.0x across windows)",
            "short_window_burn": short_burn,
            "long_window_burn": long_burn,
        }

    # General sustained breach above threshold
    if short_burn >= burn_threshold and long_burn >= burn_threshold:
        return {
            "page": True,
            "severity": "warning",
            "reason": f"sustained_budget_burn (both windows >= {burn_threshold:.1f}x)",
            "short_window_burn": short_burn,
            "long_window_burn": long_burn,
        }

    # Transient short-term spike - do NOT page
    if short_burn >= burn_threshold and long_burn < burn_threshold:
        return {
            "page": False,
            "severity": "warning",
            "reason": f"transient_spike_short_window_only (short={short_burn:.2f}x, long={long_burn:.2f}x)",
            "short_window_burn": short_burn,
            "long_window_burn": long_burn,
        }

    # Recovery in progress - issue mitigated, short window restored to health
    if long_burn >= burn_threshold and short_burn < burn_threshold:
        return {
            "page": False,
            "severity": "info",
            "reason": f"recovering_short_window_healthy (short={short_burn:.2f}x, long={long_burn:.2f}x)",
            "short_window_burn": short_burn,
            "long_window_burn": long_burn,
        }

    # Normal state
    return {
        "page": False,
        "severity": "info",
        "reason": f"burn_rate_within_budget (short={short_burn:.2f}x, long={long_burn:.2f}x)",
        "short_window_burn": short_burn,
        "long_window_burn": long_burn,
    }
