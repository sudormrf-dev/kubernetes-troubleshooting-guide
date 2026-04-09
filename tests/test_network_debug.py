"""Tests for network debugging utilities."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

from guides.network_issues.network_debug import (
    NetworkTestResult,
    _build_exec_cmd,
    check_dns_resolution,
    check_http_connectivity,
    check_tcp_port,
    run_full_network_diagnostic,
)
from guides.network_issues.networkpolicy_checker import (
    _parse_peers,
    _parse_ports,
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


def test_check_network_policies_invalid_json() -> None:
    result = check_network_policies("default", runner=lambda _cmd: "not-json")
    assert result == []


def test_check_network_policies_with_policy() -> None:
    policy_json = {
        "items": [
            {
                "metadata": {"name": "deny-all", "namespace": "prod"},
                "spec": {
                    "podSelector": {},
                    "policyTypes": ["Ingress"],
                    # no ingress rules = blocks all ingress
                },
            }
        ]
    }
    result = check_network_policies("prod", runner=lambda _cmd: json.dumps(policy_json))
    assert len(result) == 1
    assert result[0].name == "deny-all"
    assert result[0].blocks_all_ingress is True


def test_parse_network_policy_summary_blocking() -> None:
    analysis = parse_network_policy(SAMPLE_POLICY)
    summary = analysis.summary()
    assert "Blocks ALL ingress" in summary
    assert "Blocks ALL egress" in summary


def test_parse_network_policy_summary_with_rules() -> None:
    policy = {
        "metadata": {"name": "allow-http", "namespace": "default"},
        "spec": {
            "podSelector": {},
            "policyTypes": ["Ingress"],
            "ingress": [{"ports": [{"protocol": "TCP", "port": 80}], "from": []}],
        },
    }
    analysis = parse_network_policy(policy)
    assert "Ingress rules: 1" in analysis.summary()


def test_parse_network_policy_no_policy_types() -> None:
    """Policy without policyTypes should not block all traffic."""
    policy = {
        "metadata": {"name": "open", "namespace": "default"},
        "spec": {"podSelector": {}},
    }
    analysis = parse_network_policy(policy)
    assert analysis.blocks_all_ingress is False
    assert analysis.blocks_all_egress is False


def test_parse_network_policy_ip_block_peer() -> None:
    policy = {
        "metadata": {"name": "allow-cidr", "namespace": "default"},
        "spec": {
            "podSelector": {},
            "policyTypes": ["Ingress"],
            "ingress": [
                {
                    "ports": [{"protocol": "TCP", "port": 443}],
                    "from": [{"ipBlock": {"cidr": "10.0.0.0/8"}}],
                }
            ],
        },
    }
    analysis = parse_network_policy(policy)
    assert len(analysis.ingress_rules) == 1
    assert "ipBlock:10.0.0.0/8" in analysis.ingress_rules[0].peers


def test_parse_network_policy_namespace_selector_peer() -> None:
    policy = {
        "metadata": {"name": "allow-ns", "namespace": "default"},
        "spec": {
            "podSelector": {},
            "policyTypes": ["Ingress"],
            "ingress": [
                {
                    "from": [
                        {"namespaceSelector": {"matchLabels": {"env": "prod"}}}
                    ]
                }
            ],
        },
    }
    analysis = parse_network_policy(policy)
    assert any("namespaceSelector" in p for p in analysis.ingress_rules[0].peers)


def test_parse_ports_empty_list() -> None:
    assert _parse_ports([]) == ["*"]


def test_parse_peers_empty_list() -> None:
    assert _parse_peers([]) == ["<any>"]


def test_network_test_result_str_pass() -> None:
    r = NetworkTestResult("DNS", "nslookup foo", success=True, output="Address: 1.2.3.4")
    assert "[PASS]" in str(r)


def test_network_test_result_str_fail() -> None:
    r = NetworkTestResult("DNS", "nslookup foo", success=False, output="", error="NXDOMAIN")
    assert "[FAIL]" in str(r)


def test_build_exec_cmd_with_container() -> None:
    cmd = _build_exec_cmd("my-pod", "default", ["nslookup", "foo"], container="sidecar")
    assert "-c sidecar" in cmd
    assert "nslookup" in cmd


def test_build_exec_cmd_without_container() -> None:
    cmd = _build_exec_cmd("my-pod", "default", ["nslookup", "foo"])
    assert "-c" not in cmd
    assert "my-pod" in cmd


def test_check_dns_resolution_no_address_in_output() -> None:
    """DNS success requires rc=0 AND 'Address' in stdout; missing 'Address' means fail."""

    def mock_runner(_cmd: str) -> tuple[str, str, int]:
        return "nslookup: can't resolve hostname", "", 0

    result = check_dns_resolution("pod", "ns", runner=mock_runner)
    assert result.success is False


def test_check_dns_resolution_uses_default_runner() -> None:
    """check_dns_resolution with no runner invokes subprocess via _default_runner."""
    mock_result = MagicMock()
    mock_result.stdout = "Server: 10.0.0.10\nAddress: 10.0.0.1"
    mock_result.stderr = ""
    mock_result.returncode = 0
    with patch("subprocess.run", return_value=mock_result):
        result = check_dns_resolution("pod", "ns")
    assert result.success is True


def test_check_http_connectivity_uses_default_runner() -> None:
    """check_http_connectivity with no runner invokes subprocess via _default_runner."""
    mock_result = MagicMock()
    mock_result.stdout = "HTTP/1.1 200 OK"
    mock_result.stderr = ""
    mock_result.returncode = 0
    with patch("subprocess.run", return_value=mock_result):
        result = check_http_connectivity("pod", "ns", url="http://svc/health")
    assert result.success is True


def test_check_tcp_port_uses_default_runner() -> None:
    """check_tcp_port with no runner invokes subprocess via _default_runner."""
    mock_result = MagicMock()
    mock_result.stdout = "Connection succeeded"
    mock_result.stderr = ""
    mock_result.returncode = 0
    with patch("subprocess.run", return_value=mock_result):
        result = check_tcp_port("pod", "ns", host="redis", port=6379)
    assert result.success is True


def test_check_network_policies_uses_default_runner() -> None:
    """check_network_policies with no runner invokes subprocess via _default_runner."""
    policy_data = {
        "items": [
            {
                "metadata": {"name": "test-pol", "namespace": "default"},
                "spec": {"podSelector": {}, "policyTypes": ["Ingress"], "ingress": []},
            }
        ]
    }
    mock_result = MagicMock()
    mock_result.stdout = json.dumps(policy_data)
    with patch("subprocess.run", return_value=mock_result):
        policies = check_network_policies("default")
    assert len(policies) == 1
    assert policies[0].name == "test-pol"
    assert policies[0].blocks_all_ingress is True
