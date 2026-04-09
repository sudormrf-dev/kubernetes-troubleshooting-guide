"""Resource profiling for Kubernetes namespaces.

Aggregates CPU and memory usage across all pods in a namespace
and identifies resource bottlenecks.
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

_MIN_TOP_COLUMNS = 3


@dataclass
class PodResourceUsage:
    """CPU and memory usage for a single pod."""

    pod_name: str
    namespace: str
    cpu_millicores: float
    memory_mi: float


@dataclass
class NamespaceResourceSummary:
    """Aggregated resource usage for a namespace."""

    namespace: str
    pods: list[PodResourceUsage]

    @property
    def total_cpu_millicores(self) -> float:
        """Total CPU across all pods in millicores."""
        return sum(p.cpu_millicores for p in self.pods)

    @property
    def total_memory_mi(self) -> float:
        """Total memory across all pods in MiB."""
        return sum(p.memory_mi for p in self.pods)

    @property
    def top_cpu_consumers(self) -> list[PodResourceUsage]:
        """Pods sorted by CPU usage, descending."""
        return sorted(self.pods, key=lambda p: p.cpu_millicores, reverse=True)

    @property
    def top_memory_consumers(self) -> list[PodResourceUsage]:
        """Pods sorted by memory usage, descending."""
        return sorted(self.pods, key=lambda p: p.memory_mi, reverse=True)


def _parse_cpu(value: str) -> float:
    """Parse CPU string to millicores.

    Args:
        value: CPU string such as ``"150m"`` or ``"1"`` (cores).

    Returns:
        CPU in millicores.
    """
    if value.endswith("m"):
        return float(value[:-1])
    return float(value) * 1000


def _parse_memory_mi(value: str) -> float:
    """Parse memory string to MiB.

    Args:
        value: Memory string such as ``"256Mi"``, ``"1Gi"``.

    Returns:
        Memory in MiB.
    """
    if value.endswith("Gi"):
        return float(value[:-2]) * 1024
    if value.endswith("Mi"):
        return float(value[:-2])
    if value.endswith("Ki"):
        return float(value[:-2]) / 1024
    if value.endswith("G"):
        return float(value[:-1]) * 953.674
    if value.endswith("M"):
        return float(value[:-1]) * 0.953674
    return float(value) / (1024 * 1024)


def _default_runner(cmd: str) -> str:
    """Run command safely and return stdout."""
    result = subprocess.run(  # noqa: S603
        shlex.split(cmd),
        capture_output=True,
        text=True,
        shell=False,
        timeout=30,
        check=False,
    )
    return result.stdout


def parse_top_output(raw: str, namespace: str) -> list[PodResourceUsage]:
    """Parse ``kubectl top pod`` output into a list of PodResourceUsage.

    Args:
        raw: Raw stdout from kubectl top pod.
        namespace: Namespace the pods belong to.

    Returns:
        List of :class:`PodResourceUsage` instances.
    """
    results = []
    for line in raw.strip().splitlines():
        if line.startswith("NAME") or not line.strip():
            continue
        parts = line.split()
        if len(parts) < _MIN_TOP_COLUMNS:
            continue
        try:
            results.append(
                PodResourceUsage(
                    pod_name=parts[0],
                    namespace=namespace,
                    cpu_millicores=_parse_cpu(parts[1]),
                    memory_mi=_parse_memory_mi(parts[2]),
                )
            )
        except ValueError:
            continue
    return results


def profile_namespace(
    namespace: str = "default",
    runner: Callable[[str], str] | None = None,
) -> NamespaceResourceSummary:
    """Profile CPU and memory usage for all pods in a namespace.

    Args:
        namespace: Kubernetes namespace to analyse.
        runner: Optional command runner for testing.

    Returns:
        :class:`NamespaceResourceSummary` with usage data.
    """
    if runner is None:
        runner = _default_runner

    raw = runner(f"kubectl top pod -n {namespace}")
    pods = parse_top_output(raw, namespace)
    return NamespaceResourceSummary(namespace=namespace, pods=pods)


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Profile resource usage in a namespace.")
    parser.add_argument("--namespace", "-n", default="default")
    parser.add_argument("--top", type=int, default=5, help="Show top N consumers")
    args = parser.parse_args()

    summary = profile_namespace(args.namespace)

    if not summary.pods:
        print(f"No pods found in '{args.namespace}' (metrics-server required).")  # noqa: T201
        return

    print(f"\nNamespace: {args.namespace}")  # noqa: T201
    print(f"Total CPU:    {summary.total_cpu_millicores:.0f}m")  # noqa: T201
    print(f"Total Memory: {summary.total_memory_mi:.1f} Mi")  # noqa: T201

    print(f"\nTop {args.top} CPU consumers:")  # noqa: T201
    for p in summary.top_cpu_consumers[: args.top]:
        print(f"  {p.pod_name:<50} {p.cpu_millicores:.0f}m")  # noqa: T201

    print(f"\nTop {args.top} Memory consumers:")  # noqa: T201
    for p in summary.top_memory_consumers[: args.top]:
        print(f"  {p.pod_name:<50} {p.memory_mi:.1f} Mi")  # noqa: T201


if __name__ == "__main__":
    main()
