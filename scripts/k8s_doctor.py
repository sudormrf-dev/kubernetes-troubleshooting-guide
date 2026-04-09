"""k8s_doctor -- One-shot Kubernetes cluster diagnostic script.

Checks all pods across all (or a specific) namespace for error states
and outputs a categorised report with suggested remediation.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


class PodErrorState(Enum):
    """Categorised error states a pod can be in."""

    CRASH_LOOP = auto()
    OOM_KILLED = auto()
    IMAGE_PULL = auto()
    PENDING = auto()
    FAILED = auto()
    TERMINATING = auto()
    UNKNOWN_ERROR = auto()


# Maps well-known reason / phase strings to error categories
_REASON_MAP: dict[str, PodErrorState] = {
    "CrashLoopBackOff": PodErrorState.CRASH_LOOP,
    "OOMKilled": PodErrorState.OOM_KILLED,
    "ErrImagePull": PodErrorState.IMAGE_PULL,
    "ImagePullBackOff": PodErrorState.IMAGE_PULL,
    "Error": PodErrorState.FAILED,
    "Pending": PodErrorState.PENDING,
    "Terminating": PodErrorState.TERMINATING,
}

_FINALIZERS_CMD = (
    "kubectl get pod <pod> -o jsonpath='{.metadata.finalizers}'"
)

_REMEDIATION: dict[PodErrorState, str] = {
    PodErrorState.CRASH_LOOP: (
        "Run: python guides/01_crashloopbackoff/diagnosis_script.py --pod <name>"
    ),
    PodErrorState.OOM_KILLED: (
        "Run: python guides/02_oomkilled/limits_calculator.py --observed-mb <usage>"
    ),
    PodErrorState.IMAGE_PULL: "Verify image tag and imagePullSecrets.",
    PodErrorState.PENDING: "Check node resources and PVC binding.",
    PodErrorState.FAILED: "Run: kubectl logs <pod> -n <ns> --previous",
    PodErrorState.TERMINATING: f"Check for finalizers: {_FINALIZERS_CMD}",
    PodErrorState.UNKNOWN_ERROR: "Run: kubectl describe pod <pod> -n <ns>",
}


@dataclass
class PodIssue:
    """A single pod with an identified issue."""

    name: str
    namespace: str
    error_state: PodErrorState
    details: str = ""
    restart_count: int = 0


@dataclass
class DiagnosticReport:
    """Full diagnostic report from k8s_doctor."""

    namespaces_checked: list[str] = field(default_factory=list)
    issues: list[PodIssue] = field(default_factory=list)

    @property
    def healthy_count(self) -> int:
        """Number of pods without issues (not directly tracked here -- placeholder)."""
        return 0

    def summary(self) -> str:
        """Return a formatted summary string."""
        if not self.issues:
            return "No issues found. All pods appear healthy."

        lines = [
            f"Found {len(self.issues)} pod(s) with issues across "
            f"{len(self.namespaces_checked)} namespace(s):\n"
        ]

        # Group by error state
        by_state: dict[PodErrorState, list[PodIssue]] = {}
        for issue in self.issues:
            by_state.setdefault(issue.error_state, []).append(issue)

        for state, pods in sorted(by_state.items(), key=lambda x: x[0].name):
            lines.append(f"  [{state.name}] -- {len(pods)} pod(s)")
            for p in pods:
                restart_info = f" (restarts: {p.restart_count})" if p.restart_count else ""
                lines.append(f"    * {p.namespace}/{p.name}{restart_info}")
            lines.append(f"    -> {_REMEDIATION[state]}")
            lines.append("")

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


def _determine_error_state(pod_item: dict) -> PodErrorState | None:  # type: ignore[type-arg]
    """Inspect a pod JSON item and return its error state, or None if healthy.

    Args:
        pod_item: Parsed JSON dict for a single pod from kubectl.

    Returns:
        A :class:`PodErrorState` or None if the pod is running normally.
    """
    status = pod_item.get("status", {})
    phase = status.get("phase", "")

    # Immediately terminated pods
    if phase == "Failed":
        return PodErrorState.FAILED

    # Check container statuses
    container_statuses = status.get("containerStatuses", [])
    init_statuses = status.get("initContainerStatuses", [])

    for cs in container_statuses + init_statuses:
        waiting = cs.get("state", {}).get("waiting", {})
        terminated = cs.get("state", {}).get("terminated", {})
        last_terminated = cs.get("lastState", {}).get("terminated", {})

        reason = waiting.get("reason", "") or terminated.get("reason", "")
        last_reason = last_terminated.get("reason", "")

        for r in (reason, last_reason):
            if r in _REASON_MAP:
                return _REASON_MAP[r]

    # Pending phase
    if phase == "Pending":
        return PodErrorState.PENDING

    # Terminating (deletionTimestamp set)
    if pod_item.get("metadata", {}).get("deletionTimestamp"):
        return PodErrorState.TERMINATING

    return None


def _get_restart_count(pod_item: dict) -> int:  # type: ignore[type-arg]
    """Return total restart count across all containers in a pod."""
    statuses = pod_item.get("status", {}).get("containerStatuses", [])
    return sum(cs.get("restartCount", 0) for cs in statuses)


def _get_details(pod_item: dict) -> str:  # type: ignore[type-arg]
    """Extract a brief details string from the pod status."""
    status = pod_item.get("status", {})
    for cs in status.get("containerStatuses", []):
        waiting = cs.get("state", {}).get("waiting", {})
        if waiting:
            msg: str = waiting.get("message", "") or waiting.get("reason", "") or ""
            return msg
    return str(status.get("message", ""))


def diagnose_namespace(
    namespace: str,
    runner: Callable[[str], str] | None = None,
) -> list[PodIssue]:
    """Find all pods with issues in a single namespace.

    Args:
        namespace: Kubernetes namespace to inspect.
        runner: Optional command runner for testing.

    Returns:
        List of :class:`PodIssue` objects.
    """
    if runner is None:
        runner = _default_runner

    cmd = f"kubectl get pods -n {namespace} -o json"
    raw = runner(cmd)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []

    issues = []
    for item in data.get("items", []):
        error_state = _determine_error_state(item)
        if error_state is not None:
            issues.append(
                PodIssue(
                    name=item["metadata"]["name"],
                    namespace=namespace,
                    error_state=error_state,
                    details=_get_details(item),
                    restart_count=_get_restart_count(item),
                )
            )

    return issues


def run_doctor(
    namespaces: list[str] | None = None,
    runner: Callable[[str], str] | None = None,
) -> DiagnosticReport:
    """Run the full k8s doctor diagnostic.

    Args:
        namespaces: List of namespaces to check. If None, checks all namespaces.
        runner: Optional command runner for testing.

    Returns:
        A :class:`DiagnosticReport` with all findings.
    """
    if runner is None:
        runner = _default_runner

    if namespaces is None:
        raw = runner("kubectl get namespaces -o jsonpath={.items[*].metadata.name}")
        namespaces = raw.strip().split() if raw.strip() else ["default"]

    report = DiagnosticReport(namespaces_checked=list(namespaces))

    for ns in namespaces:
        issues = diagnose_namespace(ns, runner=runner)
        report.issues.extend(issues)

    return report


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="k8s-doctor: one-shot Kubernetes cluster diagnostic."
    )
    parser.add_argument(
        "--namespace",
        "-n",
        help="Namespace to check (default: all namespaces)",
    )
    args = parser.parse_args()

    namespaces = [args.namespace] if args.namespace else None
    report = run_doctor(namespaces=namespaces)

    print("\n=== k8s-doctor report ===\n")  # noqa: T201
    print(report.summary())  # noqa: T201


if __name__ == "__main__":
    main()
