"""Tests for network debugging utilities."""

from __future__ import annotations

from guides.network_issues.network_debug import (
    check_dns_resolution,
    check_http_connectivity,
    check_tcp_port,
    run_full_network_diagnostic,
)
from guides.network_issues.networkpolicy_checker import (
    check_network_policies,
    parse_network_policy,
)

# ---------------------------------------------------------------------------
# DNS resolution tests
# ---------------------------------------------------------------------------

def test_dns_resolution_success() -> None:
    def mock_runner(cmd: str) -> tuple[str, str, int]:
        assert "nslookup" in cmd
        assert "kubernetes.default" in cmd
        return "Server: 10.96.0.10\nAddress: 10.96.0.1", "", 0

    result = check_dns_resolution("my-pod", "default", runner=mock_runner)
    assert result.success is True
    assert "DNS resolution" in result.test_name


def test_dns_resolution_failure() -> None:
    def mock_runner(_cmd: str) -> tuple[str, str, int]:
        return "", "server can't find broken.svc: NXDOMAIN", 1

    result = check_dns_resolution("my-pod", "default", hostname="broken.svc", runner=mock_runner)
    assert result.success is False


# ---------------------------------------------------------------------------
# HTTP connectivity tests
# ---------------------------------------------------------------------------

def test_http_connectivity_success() -> None:
    def mock_runner(cmd: str) -> tuple[str, str, int]:
        assert "curl" in cmd
        return "HTTP/1.1 200 OK", "", 0

    result = check_http_connectivity(
        "my-pod", "default", url="http://my-service/health", runner=mock_runner
    )
    assert result.success is True


def test_http_connectivity_failure() -> None:
    def mock_runner(_cmd: str) -> tuple[str, str, int]:
        return "", "Connection refused", 7

    result = check_http_connectivity(
        "my-pod", "default", url="http://unreachable/", runner=mock_runner
    )
    assert result.success is False
    assert result.error != ""


# ---------------------------------------------------------------------------
# TCP port test
# ---------------------------------------------------------------------------

def test_tcp_port_open() -> None:
    def mock_runner(_cmd: str) -> tuple[str, str, int]:
        return "Connection to redis 6379 port [tcp/*] succeeded!", "", 0

    result = check_tcp_port("my-pod", "default", host="redis", port=6379, runner=mock_runner)
    assert result.success is True


def test_tcp_port_closed() -> None:
    def mock_runner(_cmd: str) -> tuple[str, str, int]:
        return "", "nc: Connection refused", 1

    result = check_tcp_port("my-pod", "default", host="ghost", port=9999, runner=mock_runner)
    assert result.success is False


# ---------------------------------------------------------------------------
# Full diagnostic suite
# ---------------------------------------------------------------------------

def test_run_full_diagnostic_dns_only() -> None:
    def mock_runner(_cmd: str) -> tuple[str, str, int]:
        return "Address: 10.0.0.1", "", 0

    results = run_full_network_diagnostic("pod", "ns", runner=mock_runner)
    # Only kubernetes.default DNS test without optional params
    assert len(results) == 1
    assert results[0].success is True


def test_run_full_diagnostic_all_tests() -> None:
    call_count = [0]

    def mock_runner(_cmd: str) -> tuple[str, str, int]:
        call_count[0] += 1
        return "OK", "", 0

    results = run_full_network_diagnostic(
        "pod", "ns", target_service="my-svc", target_url="http://svc/health",
        runner=mock_runner,
    )
    assert len(results) == 3  # default DNS + service DNS + HTTP


# ---------------------------------------------------------------------------
# NetworkPolicy checker tests
# ---------------------------------------------------------------------------

SAMPLE_POLICY = {
    "metadata": {"name": "block-all", "namespace": "production"},
    "spec": {
        "podSelector": {"matchLabels": {"app": "web"}},
        "policyTypes": ["Ingress", "Egress"],
        "ingress": [],   # blocks all ingress
        "egress": [],    # blocks all egress
    },
}


def test_parse_network_policy_blocks_all() -> None:
    analysis = parse_network_policy(SAMPLE_POLICY)
    assert analysis.name == "block-all"
    assert analysis.blocks_all_ingress is True
    assert analysis.blocks_all_egress is True


def test_parse_network_policy_with_rules() -> None:
    policy = {
        "metadata": {"name": "allow-web", "namespace": "default"},
        "spec": {
            "podSelector": {},
            "policyTypes": ["Ingress"],
            "ingress": [
                {"ports": [{"protocol": "TCP", "port": 80}], "from": [{"podSelector": {}}]}
            ],
        },
    }
    analysis = parse_network_policy(policy)
    assert analysis.blocks_all_ingress is False
    assert len(analysis.ingress_rules) == 1
    assert "TCP/80" in analysis.ingress_rules[0].ports


def test_check_network_policies_empty() -> None:
    def mock_runner(_cmd: str) -> str:
        return '{"items": []}'

    result = check_network_policies("default", runner=mock_runner)
    assert result == []
