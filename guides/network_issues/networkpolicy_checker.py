"""NetworkPolicy checker for Kubernetes pods.

Fetches and analyses NetworkPolicy resources to determine which policies
apply to a given pod and summarise their ingress/egress rules.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclass
class NetworkPolicyRule:
    """A single ingress or egress rule from a NetworkPolicy."""

    direction: str  # "ingress" or "egress"
    ports: list[str]
    peers: list[str]


@dataclass
class NetworkPolicyAnalysis:
    """Analysis result for a single NetworkPolicy."""

    name: str
    namespace: str
    pod_selector: dict[str, Any]
    ingress_rules: list[NetworkPolicyRule] = field(default_factory=list)
    egress_rules: list[NetworkPolicyRule] = field(default_factory=list)
    blocks_all_ingress: bool = False
    blocks_all_egress: bool = False

    def summary(self) -> str:
        """Return a human-readable summary of this policy."""
        lines = [f"NetworkPolicy: {self.name}"]
        if self.blocks_all_ingress:
            lines.append("  ! Blocks ALL ingress (no ingress rules defined)")
        else:
            lines.append(f"  Ingress rules: {len(self.ingress_rules)}")
        if self.blocks_all_egress:
            lines.append("  ! Blocks ALL egress (no egress rules defined)")
        else:
            lines.append(f"  Egress rules: {len(self.egress_rules)}")
        return "\n".join(lines)


def _default_runner(cmd: str) -> str:
    """Run a command safely and return stdout."""
    result = subprocess.run(  # noqa: S603
        shlex.split(cmd),
        capture_output=True,
        text=True,
        shell=False,
        timeout=30,
        check=False,
    )
    return result.stdout


def _parse_ports(port_list: list[dict[str, Any]]) -> list[str]:
    """Convert port list dicts to readable strings."""
    result = []
    for p in port_list:
        proto = p.get("protocol", "TCP")
        port = p.get("port", "*")
        result.append(f"{proto}/{port}")
    return result or ["*"]


def _parse_peers(peer_list: list[dict[str, Any]]) -> list[str]:
    """Convert peer list dicts to readable strings."""
    peers = []
    for peer in peer_list:
        if "ipBlock" in peer:
            cidr = peer["ipBlock"].get("cidr", "?")
            peers.append(f"ipBlock:{cidr}")
        elif "namespaceSelector" in peer:
            sel = peer["namespaceSelector"].get("matchLabels", {})
            peers.append(f"namespaceSelector:{sel}")
        elif "podSelector" in peer:
            sel = peer["podSelector"].get("matchLabels", {})
            peers.append(f"podSelector:{sel}")
    return peers or ["<any>"]


def parse_network_policy(policy_json: dict[str, Any]) -> NetworkPolicyAnalysis:
    """Parse a NetworkPolicy JSON object into a :class:`NetworkPolicyAnalysis`.

    Args:
        policy_json: Parsed JSON dict of a single NetworkPolicy resource.

    Returns:
        A :class:`NetworkPolicyAnalysis` instance.
    """
    metadata = policy_json.get("metadata", {})
    spec = policy_json.get("spec", {})
    policy_types = spec.get("policyTypes", [])

    raw_ingress = spec.get("ingress", [])
    raw_egress = spec.get("egress", [])

    ingress_rules = [
        NetworkPolicyRule(
            direction="ingress",
            ports=_parse_ports(rule.get("ports", [])),
            peers=_parse_peers(rule.get("from", [])),
        )
        for rule in raw_ingress
    ]

    egress_rules = [
        NetworkPolicyRule(
            direction="egress",
            ports=_parse_ports(rule.get("ports", [])),
            peers=_parse_peers(rule.get("to", [])),
        )
        for rule in raw_egress
    ]

    blocks_all_ingress = "Ingress" in policy_types and not raw_ingress
    blocks_all_egress = "Egress" in policy_types and not raw_egress

    return NetworkPolicyAnalysis(
        name=metadata.get("name", "unknown"),
        namespace=metadata.get("namespace", "default"),
        pod_selector=spec.get("podSelector", {}),
        ingress_rules=ingress_rules,
        egress_rules=egress_rules,
        blocks_all_ingress=blocks_all_ingress,
        blocks_all_egress=blocks_all_egress,
    )


def check_network_policies(
    namespace: str = "default",
    runner: Callable[[str], str] | None = None,
) -> list[NetworkPolicyAnalysis]:
    """Fetch all NetworkPolicies in a namespace and parse them.

    Args:
        namespace: Kubernetes namespace to inspect.
        runner: Optional command runner for testing.

    Returns:
        List of :class:`NetworkPolicyAnalysis` objects.
    """
    if runner is None:
        runner = _default_runner

    cmd = f"kubectl get networkpolicies -n {namespace} -o json"
    raw = runner(cmd)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []

    return [parse_network_policy(item) for item in data.get("items", [])]


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Analyse NetworkPolicies in a namespace.")
    parser.add_argument("--namespace", "-n", default="default")
    args = parser.parse_args()

    policies = check_network_policies(args.namespace)
    if not policies:
        print(f"No NetworkPolicies found in namespace '{args.namespace}'.")  # noqa: T201
        return

    print(f"\nNetworkPolicies in '{args.namespace}':")  # noqa: T201
    for p in policies:
        print()  # noqa: T201
        print(p.summary())  # noqa: T201

    blocking = [p for p in policies if p.blocks_all_ingress or p.blocks_all_egress]
    if blocking:
        count = len(blocking)
        print(  # noqa: T201
            f"\n!  {count} policy/policies block all traffic on at least one direction."
        )


if __name__ == "__main__":
    main()
