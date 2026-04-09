"""Pod analyzer -- batch pod error categorization.

Analyses all pods in a namespace and groups them by error type,
providing a quick triage view for on-call engineers.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

from scripts.k8s_doctor import PodIssue, _determine_error_state, _get_restart_count


@dataclass
class PodAnalysisResult:
    """Results of analysing all pods in a namespace."""

    namespace: str
    total_pods: int
    healthy_pods: int
    issues_by_type: dict[str, list[PodIssue]] = field(default_factory=dict)

    @property
    def total_issues(self) -> int:
        """Total count of pods with issues."""
        return sum(len(v) for v in self.issues_by_type.values())

    def report(self) -> str:
        """Return a compact triage report."""
        lines = [
            f"Pod Analysis -- Namespace: {self.namespace}",
            f"Total: {self.total_pods}  Healthy: {self.healthy_pods}  Issues: {self.total_issues}",
            "",
        ]
        if not self.issues_by_type:
            lines.append("All pods are healthy.")
            return "\n".join(lines)

        for state_name, pods in sorted(self.issues_by_type.items()):
            lines.append(f"{state_name} ({len(pods)}):")
            lines.extend(f"  * {p.name}  restarts={p.restart_count}" for p in pods)
        return "\n".join(lines)


def _default_runner(cmd: str) -> str:
    """Execute a command safely."""
    result = subprocess.run(  # noqa: S603
        shlex.split(cmd),
        capture_output=True,
        text=True,
        shell=False,
        timeout=30,
        check=False,
    )
    return result.stdout


def analyze_pods(
    namespace: str = "default",
    runner: Callable[[str], str] | None = None,
) -> PodAnalysisResult:
    """Analyse all pods in a namespace and categorise by error type.

    Args:
        namespace: Kubernetes namespace to analyse.
        runner: Optional command runner for testing.

    Returns:
        A :class:`PodAnalysisResult` with pods grouped by error state.
    """
    if runner is None:
        runner = _default_runner

    raw = runner(f"kubectl get pods -n {namespace} -o json")

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return PodAnalysisResult(namespace=namespace, total_pods=0, healthy_pods=0)

    items = data.get("items", [])
    total = len(items)
    healthy = 0
    issues_by_type: dict[str, list[PodIssue]] = {}

    for item in items:
        error_state = _determine_error_state(item)
        if error_state is None:
            healthy += 1
            continue

        issue = PodIssue(
            name=item["metadata"]["name"],
            namespace=namespace,
            error_state=error_state,
            restart_count=_get_restart_count(item),
        )
        key = error_state.name
        issues_by_type.setdefault(key, []).append(issue)

    return PodAnalysisResult(
        namespace=namespace,
        total_pods=total,
        healthy_pods=healthy,
        issues_by_type=issues_by_type,
    )


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Analyse and categorise pod errors.")
    parser.add_argument("--namespace", "-n", default="default")
    args = parser.parse_args()

    result = analyze_pods(args.namespace)
    print(result.report())  # noqa: T201


if __name__ == "__main__":
    main()
