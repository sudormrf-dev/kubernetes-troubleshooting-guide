"""OOMKilled memory analysis utilities.

Parses ``kubectl top pod`` output and computes memory usage ratios
relative to configured limits.
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

_NEAR_LIMIT_THRESHOLD = 0.8
_MIN_TOP_COLUMNS = 3


@dataclass
class PodMemoryInfo:
    """Memory usage information for a single pod container."""

    pod_name: str
    namespace: str
    cpu_usage: str
    memory_usage_mi: float
    memory_limit_mi: float | None = None

    @property
    def usage_ratio(self) -> float | None:
        """Return memory usage as a fraction of limit (0.0-1.0+), or None if no limit set."""
        if self.memory_limit_mi is None or self.memory_limit_mi == 0:
            return None
        return self.memory_usage_mi / self.memory_limit_mi

    @property
    def is_near_limit(self) -> bool:
        """Return True if memory usage exceeds 80% of the limit."""
        ratio = self.usage_ratio
        return ratio is not None and ratio >= _NEAR_LIMIT_THRESHOLD


def parse_memory_value(value: str) -> float:  # noqa: PLR0911
    """Convert a Kubernetes memory string to mebibytes.

    Supports: Mi, Gi, Ki, m (millicores -- ignored), bare numbers (bytes).

    Args:
        value: Memory string such as ``"256Mi"``, ``"1Gi"``, ``"512Ki"``.

    Returns:
        Value in MiB as a float.

    Raises:
        ValueError: If the unit suffix is not recognised.
    """
    value = value.strip()
    if value.endswith("Gi"):
        return float(value[:-2]) * 1024
    if value.endswith("Mi"):
        return float(value[:-2])
    if value.endswith("Ki"):
        return float(value[:-2]) / 1024
    if value.endswith("G"):
        return float(value[:-1]) * 953.674  # 1 GB = ~953.674 MiB
    if value.endswith("M"):
        return float(value[:-1]) * 0.953674
    if value.endswith("K"):
        return float(value[:-1]) * 1000 / (1024 * 1024)  # SI kilo: 1K = 1000 bytes
    try:
        return float(value) / (1024 * 1024)  # bare bytes (int or float) to MiB
    except ValueError:
        pass
    msg = f"Unrecognised memory unit in: {value!r}"
    raise ValueError(msg)


def parse_kubectl_top_output(raw: str, namespace: str = "default") -> list[PodMemoryInfo]:
    """Parse ``kubectl top pod`` text output into a list of PodMemoryInfo objects.

    The expected format is::

        NAME                     CPU(cores)   MEMORY(bytes)
        my-app-7d9f8b-xkr2p      15m          128Mi
        redis-5c6f7b-9abc1        3m           64Mi

    Args:
        raw: Raw stdout from ``kubectl top pod``.
        namespace: The namespace these pods belong to.

    Returns:
        List of :class:`PodMemoryInfo` instances.
    """
    results: list[PodMemoryInfo] = []
    lines = raw.strip().splitlines()

    for line in lines:
        # Skip header line
        if line.startswith("NAME") or not line.strip():
            continue

        parts = line.split()
        if len(parts) < _MIN_TOP_COLUMNS:
            continue

        pod_name = parts[0]
        cpu_usage = parts[1]
        memory_str = parts[2]

        try:
            memory_mi = parse_memory_value(memory_str)
        except ValueError:
            continue

        results.append(
            PodMemoryInfo(
                pod_name=pod_name,
                namespace=namespace,
                cpu_usage=cpu_usage,
                memory_usage_mi=memory_mi,
            )
        )

    return results


def _default_runner(cmd: str) -> str:
    """Execute a command safely and return its stdout+stderr."""
    result = subprocess.run(  # noqa: S603
        shlex.split(cmd),
        capture_output=True,
        text=True,
        shell=False,
        timeout=30,
        check=False,
    )
    return result.stdout + result.stderr


def fetch_memory_usage(
    namespace: str = "default",
    runner: Callable[[str], str] | None = None,
) -> list[PodMemoryInfo]:
    """Fetch live memory usage for all pods in a namespace.

    Args:
        namespace: Kubernetes namespace to query.
        runner: Optional command runner; inject a mock in tests.

    Returns:
        List of :class:`PodMemoryInfo` objects with live usage data.
    """
    if runner is None:
        runner = _default_runner

    cmd = f"kubectl top pod -n {namespace}"
    raw = runner(cmd)
    return parse_kubectl_top_output(raw, namespace)


def report_high_memory_pods(
    pods: list[PodMemoryInfo], threshold: float = 0.8
) -> list[PodMemoryInfo]:
    """Filter pods whose memory usage exceeds the threshold ratio.

    Args:
        pods: List of PodMemoryInfo objects.
        threshold: Usage ratio above which a pod is flagged (default 0.8 = 80%).

    Returns:
        Filtered list of pods near or over their memory limit.
    """
    return [p for p in pods if p.usage_ratio is not None and p.usage_ratio >= threshold]


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Analyse memory usage for pods.")
    parser.add_argument("--namespace", "-n", default="default")
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.8,
        help="Flag pods above this usage ratio (default 0.8)",
    )
    args = parser.parse_args()

    pods = fetch_memory_usage(args.namespace)
    if not pods:
        print(  # noqa: T201
            f"No pods found in namespace '{args.namespace}' (metrics-server required)."
        )
        return

    print(f"\nMemory usage for namespace '{args.namespace}':")  # noqa: T201
    print(f"{'POD':<50} {'USAGE (Mi)':>12} {'LIMIT (Mi)':>12} {'RATIO':>8}")  # noqa: T201
    print("-" * 88)  # noqa: T201
    for pod in pods:
        limit_str = f"{pod.memory_limit_mi:.1f}" if pod.memory_limit_mi else "N/A"
        ratio_str = f"{pod.usage_ratio:.1%}" if pod.usage_ratio is not None else "N/A"
        flag = " !" if pod.is_near_limit else ""
        line = (
            f"{pod.pod_name:<50} {pod.memory_usage_mi:>12.1f}"
            f" {limit_str:>12} {ratio_str:>8}{flag}"
        )
        print(line)  # noqa: T201

    high = report_high_memory_pods(pods, args.threshold)
    if high:
        print(f"\n{len(high)} pod(s) above {args.threshold:.0%} memory threshold.")  # noqa: T201


if __name__ == "__main__":
    main()
