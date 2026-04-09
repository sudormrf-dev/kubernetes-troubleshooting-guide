"""Network debugging utilities for Kubernetes pods.

Wraps ``kubectl exec`` commands to run common network diagnostics
(ping, nslookup, curl) inside a pod without shell injection.
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclass
class NetworkTestResult:
    """Result of a network diagnostic command."""

    test_name: str
    command: str
    success: bool
    output: str
    error: str = ""

    def __str__(self) -> str:
        status = "PASS" if self.success else "FAIL"
        return f"[{status}] {self.test_name}: {self.output[:200]}"


def _default_runner(cmd: str) -> tuple[str, str, int]:
    """Run a command and return (stdout, stderr, returncode).

    Args:
        cmd: Command string to execute safely.

    Returns:
        Tuple of (stdout, stderr, returncode).
    """
    result = subprocess.run(  # noqa: S603
        shlex.split(cmd),
        capture_output=True,
        text=True,
        shell=False,
        timeout=60,
        check=False,
    )
    return result.stdout, result.stderr, result.returncode


def _build_exec_cmd(
    pod: str,
    namespace: str,
    container_cmd: list[str],
    container: str | None = None,
) -> str:
    """Build a kubectl exec command string.

    Args:
        pod: Pod name.
        namespace: Kubernetes namespace.
        container_cmd: List of command tokens to run inside the pod.
        container: Optional container name within the pod.

    Returns:
        Full kubectl exec command string.
    """
    parts = ["kubectl", "exec", pod, "-n", namespace, "--"]
    if container:
        parts = ["kubectl", "exec", pod, "-n", namespace, "-c", container, "--"]
    return " ".join(parts + container_cmd)


def check_dns_resolution(
    pod: str,
    namespace: str,
    hostname: str = "kubernetes.default",
    runner: Callable[[str], tuple[str, str, int]] | None = None,
) -> NetworkTestResult:
    """Test DNS resolution from inside a pod using nslookup.

    Args:
        pod: Pod name.
        namespace: Kubernetes namespace.
        hostname: Hostname to resolve (default: ``kubernetes.default``).
        runner: Optional command runner for testing.

    Returns:
        :class:`NetworkTestResult` with DNS lookup outcome.
    """
    if runner is None:
        runner = _default_runner

    cmd = _build_exec_cmd(pod, namespace, ["nslookup", hostname])
    stdout, stderr, rc = runner(cmd)

    return NetworkTestResult(
        test_name=f"DNS resolution: {hostname}",
        command=cmd,
        success=rc == 0 and "Address" in stdout,
        output=stdout,
        error=stderr,
    )


def check_http_connectivity(
    pod: str,
    namespace: str,
    url: str,
    timeout_seconds: int = 5,
    runner: Callable[[str], tuple[str, str, int]] | None = None,
) -> NetworkTestResult:
    """Test HTTP connectivity from inside a pod using curl.

    Args:
        pod: Pod name.
        namespace: Kubernetes namespace.
        url: URL to test (e.g. ``http://my-service/health``).
        timeout_seconds: curl connect timeout.
        runner: Optional command runner for testing.

    Returns:
        :class:`NetworkTestResult` with HTTP connectivity outcome.
    """
    if runner is None:
        runner = _default_runner

    cmd = _build_exec_cmd(
        pod,
        namespace,
        ["curl", "-sv", "--connect-timeout", str(timeout_seconds), url],
    )
    stdout, stderr, rc = runner(cmd)

    return NetworkTestResult(
        test_name=f"HTTP connectivity: {url}",
        command=cmd,
        success=rc == 0,
        output=stdout + stderr,
        error=stderr if rc != 0 else "",
    )


def check_tcp_port(
    pod: str,
    namespace: str,
    host: str,
    port: int,
    runner: Callable[[str], tuple[str, str, int]] | None = None,
) -> NetworkTestResult:
    """Test TCP port reachability using nc (netcat) from inside a pod.

    Args:
        pod: Pod name.
        namespace: Kubernetes namespace.
        host: Target hostname or IP.
        port: Target port number.
        runner: Optional command runner for testing.

    Returns:
        :class:`NetworkTestResult` indicating whether the port is open.
    """
    if runner is None:
        runner = _default_runner

    cmd = _build_exec_cmd(pod, namespace, ["nc", "-zv", "-w", "3", host, str(port)])
    stdout, stderr, rc = runner(cmd)

    return NetworkTestResult(
        test_name=f"TCP port {host}:{port}",
        command=cmd,
        success=rc == 0,
        output=stdout + stderr,
        error=stderr if rc != 0 else "",
    )


def run_full_network_diagnostic(
    pod: str,
    namespace: str,
    target_service: str | None = None,
    target_url: str | None = None,
    runner: Callable[[str], tuple[str, str, int]] | None = None,
) -> list[NetworkTestResult]:
    """Run a full suite of network diagnostics for a pod.

    Tests in order:
    1. DNS: resolve ``kubernetes.default``
    2. DNS: resolve the target service (if provided)
    3. HTTP: GET the target URL (if provided)

    Args:
        pod: Pod name.
        namespace: Kubernetes namespace.
        target_service: Optional service name to resolve.
        target_url: Optional URL to curl.
        runner: Optional command runner for testing.

    Returns:
        List of :class:`NetworkTestResult` objects.
    """
    results: list[NetworkTestResult] = []

    results.append(check_dns_resolution(pod, namespace, runner=runner))

    if target_service:
        results.append(
            check_dns_resolution(pod, namespace, hostname=target_service, runner=runner)
        )

    if target_url:
        results.append(
            check_http_connectivity(pod, namespace, url=target_url, runner=runner)
        )

    return results


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Run network diagnostics for a pod.")
    parser.add_argument("--pod", required=True)
    parser.add_argument("--namespace", "-n", default="default")
    parser.add_argument("--service", help="Service name to resolve")
    parser.add_argument("--url", help="URL to curl")
    args = parser.parse_args()

    results = run_full_network_diagnostic(
        args.pod,
        args.namespace,
        target_service=args.service,
        target_url=args.url,
    )

    print(f"\nNetwork diagnostic for pod '{args.pod}' in '{args.namespace}':")  # noqa: T201
    for r in results:
        print(f"  {r}")  # noqa: T201

    failed = [r for r in results if not r.success]
    if failed:
        print(  # noqa: T201
            f"\n{len(failed)} test(s) failed. Check NetworkPolicies and service endpoints."
        )
    else:
        print("\nAll network tests passed.")  # noqa: T201


if __name__ == "__main__":
    main()
