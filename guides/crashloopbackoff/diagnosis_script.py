"""CrashLoopBackOff diagnosis script.

Runs kubectl describe pod, parses the output, and returns the most likely
root cause as a CrashCause enum value.
"""

from __future__ import annotations

import argparse
import re
import shlex
import subprocess
from enum import Enum, auto
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


class CrashCause(Enum):
    """Enumeration of known CrashLoopBackOff root causes."""

    OOM_KILLED = auto()
    CONFIG_ERROR = auto()
    MISSING_SECRET = auto()
    LIVENESS_PROBE = auto()
    PERMISSION_ERROR = auto()
    IMAGE_PULL = auto()
    APP_ERROR = auto()
    UNKNOWN = auto()


def _default_runner(cmd: str) -> str:
    """Run a shell command and return stdout as a string.

    Args:
        cmd: The command string to execute (will be split safely).

    Returns:
        The stdout output of the command.

    Raises:
        subprocess.CalledProcessError: If the command exits with non-zero status.
    """
    result = subprocess.run(  # noqa: S603
        shlex.split(cmd),
        capture_output=True,
        text=True,
        shell=False,
        timeout=30,
        check=False,
    )
    return result.stdout + result.stderr


def parse_crash_cause(describe_output: str) -> CrashCause:  # noqa: PLR0911
    """Parse kubectl describe pod output and determine the crash cause.

    The function checks for well-known patterns in order of specificity.
    The first matching pattern wins.

    Args:
        describe_output: Raw text output from ``kubectl describe pod``.

    Returns:
        The most likely CrashCause enum value.
    """
    text = describe_output.lower()

    # OOM is signaled by exit code 137 or explicit "oomkilled"
    if "oomkilled" in text or "exit code: 137" in text or "exit code:137" in text:
        return CrashCause.OOM_KILLED

    # ImagePull / ErrImagePull
    if any(
        kw in text
        for kw in ("errimagepull", "imagepullbackoff", "back-off pulling image")
    ):
        return CrashCause.IMAGE_PULL

    # Missing secret or configmap
    if any(
        kw in text
        for kw in (
            "secret",
            "configmap",
            "no such key",
            "couldn't find key",
            "not found",
            "missing env",
        )
    ) and any(kw in text for kw in ("error", "failed")):
        return CrashCause.MISSING_SECRET

    # Liveness probe failures
    if "liveness probe failed" in text or "readiness probe failed" in text:
        return CrashCause.LIVENESS_PROBE

    # Permission errors -- exit code 126 (not executable) or 128 (invalid exit code)
    # or explicit permission denied messages
    if any(
        kw in text
        for kw in (
            "permission denied",
            "operation not permitted",
            "exit code: 126",
            "exit code:126",
            "exit code: 1 (permission",
        )
    ):
        return CrashCause.PERMISSION_ERROR

    # Config / env errors -- broad catch for misconfiguration
    if any(
        kw in text
        for kw in (
            "invalid configuration",
            "config error",
            "configuration error",
            "environment variable",
            "env var",
        )
    ):
        return CrashCause.CONFIG_ERROR

    # Generic application crash -- non-zero exit but no specific pattern
    if re.search(r"exit code[:\s]+[1-9]\d*", text):
        return CrashCause.APP_ERROR

    return CrashCause.UNKNOWN


def diagnose_crash(
    pod_name: str,
    namespace: str = "default",
    runner: Callable[[str], str] | None = None,
) -> CrashCause:
    """Diagnose the root cause of a CrashLoopBackOff for a given pod.

    This is the main entry point. It fetches ``kubectl describe pod`` output
    (or uses the injected ``runner`` in tests) and delegates parsing to
    :func:`parse_crash_cause`.

    Args:
        pod_name: Name of the pod to diagnose.
        namespace: Kubernetes namespace (default: ``"default"``).
        runner: Optional callable that takes a command string and returns its
            output.  Inject a mock here in tests to avoid real kubectl calls.

    Returns:
        A :class:`CrashCause` enum value representing the most likely cause.
    """
    if runner is None:
        runner = _default_runner

    cmd = f"kubectl describe pod {pod_name} -n {namespace}"
    output = runner(cmd)
    return parse_crash_cause(output)


def main() -> None:
    """CLI entry point for standalone use."""
    parser = argparse.ArgumentParser(
        description="Diagnose CrashLoopBackOff root cause for a pod."
    )
    parser.add_argument("--pod", required=True, help="Pod name")
    parser.add_argument("--namespace", "-n", default="default", help="Namespace")
    args = parser.parse_args()

    cause = diagnose_crash(args.pod, args.namespace)
    print(f"Diagnosed cause for pod '{args.pod}': {cause.name}")  # noqa: T201

    suggestions = {
        CrashCause.OOM_KILLED: "Increase memory limits. See guides/02_oomkilled/",
        CrashCause.CONFIG_ERROR: "Check ConfigMaps and environment variables.",
        CrashCause.MISSING_SECRET: "Verify secrets exist: kubectl get secrets -n <ns>",
        CrashCause.LIVENESS_PROBE: "Increase initialDelaySeconds or fix the probe endpoint.",
        CrashCause.PERMISSION_ERROR: "Check securityContext, runAsUser, and file permissions.",
        CrashCause.IMAGE_PULL: "Verify image tag and imagePullSecrets.",
        CrashCause.APP_ERROR: "Check logs: kubectl logs <pod> -n <ns> --previous",
        CrashCause.UNKNOWN: "Run: kubectl logs <pod> -n <ns> --previous for details.",
    }
    print(f"Suggested action: {suggestions[cause]}")  # noqa: T201


if __name__ == "__main__":
    main()
