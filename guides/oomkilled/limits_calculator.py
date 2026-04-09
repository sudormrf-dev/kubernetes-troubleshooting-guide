"""Kubernetes memory limits calculator.

Given observed memory usage, recommends appropriate resource requests and limits
with configurable safety margins to prevent OOMKilled events.
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass

_MAX_SAFETY_MARGIN = 10
_NICE_BOUNDARY_MI = 128.0


@dataclass
class MemoryRecommendation:
    """Recommended memory request and limit values."""

    observed_mi: float
    safety_margin: float
    recommended_request_mi: float
    recommended_limit_mi: float

    @property
    def recommended_request_str(self) -> str:
        """Human-readable request value rounded to nearest Mi."""
        return f"{math.ceil(self.recommended_request_mi)}Mi"

    @property
    def recommended_limit_str(self) -> str:
        """Human-readable limit value rounded to nearest Mi."""
        return f"{math.ceil(self.recommended_limit_mi)}Mi"

    def as_yaml(self) -> str:
        """Return a YAML snippet suitable for a pod spec."""
        return (
            "resources:\n"
            "  requests:\n"
            f"    memory: {self.recommended_request_str}\n"
            "  limits:\n"
            f"    memory: {self.recommended_limit_str}\n"
        )


def calculate_limits(
    observed_mi: float,
    safety_margin: float = 0.33,
    request_ratio: float = 0.75,
) -> MemoryRecommendation:
    """Calculate recommended memory request and limit from observed usage.

    The recommendation uses these rules:

    1. **Limit** = observed x (1 + safety_margin), rounded up to a power of 2
       for nicer values when the result is >= 128 Mi.
    2. **Request** = limit x request_ratio (request should be lower than limit).

    Args:
        observed_mi: Peak observed memory usage in MiB.
        safety_margin: Fraction of extra headroom above observed usage.
            Default 0.33 means 33% headroom.
        request_ratio: Request as a fraction of the limit.  Default 0.75.

    Returns:
        A :class:`MemoryRecommendation` with computed values.

    Raises:
        ValueError: If ``observed_mi`` is not positive, or margins are out of range.
    """
    if observed_mi <= 0:
        msg = f"observed_mi must be positive, got {observed_mi}"
        raise ValueError(msg)
    if not 0 < safety_margin < _MAX_SAFETY_MARGIN:
        msg = f"safety_margin must be between 0 and {_MAX_SAFETY_MARGIN}, got {safety_margin}"
        raise ValueError(msg)
    if not 0 < request_ratio <= 1.0:
        msg = f"request_ratio must be between 0 and 1, got {request_ratio}"
        raise ValueError(msg)

    raw_limit = observed_mi * (1 + safety_margin)

    # Round up to a "nice" power-of-2 boundary for limits >= 128 Mi
    limit_mi = (
        _round_up_to_nice_boundary(raw_limit)
        if raw_limit >= _NICE_BOUNDARY_MI
        else math.ceil(raw_limit)
    )

    request_mi = limit_mi * request_ratio

    return MemoryRecommendation(
        observed_mi=observed_mi,
        safety_margin=safety_margin,
        recommended_request_mi=request_mi,
        recommended_limit_mi=limit_mi,
    )


def _round_up_to_nice_boundary(value_mi: float) -> float:
    """Round a MiB value up to the next standard memory boundary.

    Standard boundaries: 128, 256, 384, 512, 640, 768, 896, 1024,
    1280, 1536, 1792, 2048, 2560, 3072, 4096 ... (multiples of 128 Mi).

    Args:
        value_mi: Raw value in MiB.

    Returns:
        Rounded-up value in MiB.
    """
    # Use multiples of 128 Mi as "nice" boundaries
    boundary = 128.0
    return math.ceil(value_mi / boundary) * boundary


def suggest_limits_table(
    usages_mi: list[float],
    safety_margin: float = 0.33,
) -> list[MemoryRecommendation]:
    """Generate recommendations for a list of observed memory usages.

    Useful for batch analysis of multiple pods.

    Args:
        usages_mi: List of observed memory usages in MiB.
        safety_margin: Safety headroom fraction.

    Returns:
        List of :class:`MemoryRecommendation` objects in the same order.
    """
    return [calculate_limits(u, safety_margin) for u in usages_mi]


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Calculate Kubernetes memory limits from observed usage."
    )
    parser.add_argument(
        "--observed-mb",
        type=float,
        required=True,
        help="Observed peak memory usage in MiB (from kubectl top pod)",
    )
    parser.add_argument(
        "--safety-margin",
        type=float,
        default=0.33,
        help="Safety margin fraction (default 0.33 = 33%%)",
    )
    args = parser.parse_args()

    rec = calculate_limits(args.observed_mb, args.safety_margin)

    print(f"\nObserved usage:    {rec.observed_mi:.1f} Mi")  # noqa: T201
    print(f"Safety margin:     {rec.safety_margin:.0%}")  # noqa: T201
    print(f"Recommended request: {rec.recommended_request_str}")  # noqa: T201
    print(f"Recommended limit:   {rec.recommended_limit_str}")  # noqa: T201
    print()  # noqa: T201
    print("YAML snippet:")  # noqa: T201
    print(rec.as_yaml())  # noqa: T201


if __name__ == "__main__":
    main()
