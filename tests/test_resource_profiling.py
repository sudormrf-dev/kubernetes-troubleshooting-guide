"""Tests for resource profiling utilities."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from guides.performance.resource_profiling import (
    NamespaceResourceSummary,
    PodResourceUsage,
    _parse_cpu,
    _parse_memory_mi,
    parse_top_output,
    profile_namespace,
)

SAMPLE_TOP_OUTPUT = """\
NAME                          CPU(cores)   MEMORY(bytes)
api-server-abc123             250m         512Mi
worker-def456                 50m          256Mi
cache-ghi789                  10m          128Mi
"""


def test_parse_cpu_millicores() -> None:
    assert _parse_cpu("150m") == 150.0


def test_parse_cpu_cores() -> None:
    assert _parse_cpu("2") == 2000.0


def test_parse_memory_mi() -> None:
    assert _parse_memory_mi("256Mi") == 256.0


def test_parse_memory_gi() -> None:
    assert _parse_memory_mi("1Gi") == 1024.0


def test_parse_memory_ki() -> None:
    assert _parse_memory_mi("1024Ki") == 1.0


def test_parse_memory_bare_bytes() -> None:
    result = _parse_memory_mi("1048576")
    assert abs(result - 1.0) < 0.001


def test_parse_top_output_count() -> None:
    pods = parse_top_output(SAMPLE_TOP_OUTPUT, "test")
    assert len(pods) == 3


def test_parse_top_output_values() -> None:
    pods = parse_top_output(SAMPLE_TOP_OUTPUT, "test")
    api = next(p for p in pods if "api-server" in p.pod_name)
    assert api.cpu_millicores == 250.0
    assert api.memory_mi == 512.0


def test_parse_top_skips_header() -> None:
    pods = parse_top_output(SAMPLE_TOP_OUTPUT, "test")
    assert not any(p.pod_name == "NAME" for p in pods)


def test_parse_top_empty() -> None:
    pods = parse_top_output("", "test")
    assert pods == []


def test_namespace_summary_totals() -> None:
    pods = [
        PodResourceUsage("a", "ns", 100.0, 256.0),
        PodResourceUsage("b", "ns", 200.0, 512.0),
    ]
    summary = NamespaceResourceSummary(namespace="ns", pods=pods)
    assert summary.total_cpu_millicores == 300.0
    assert summary.total_memory_mi == 768.0


def test_namespace_summary_top_cpu() -> None:
    pods = [
        PodResourceUsage("low", "ns", 10.0, 64.0),
        PodResourceUsage("high", "ns", 500.0, 128.0),
    ]
    summary = NamespaceResourceSummary(namespace="ns", pods=pods)
    assert summary.top_cpu_consumers[0].pod_name == "high"


def test_namespace_summary_top_memory() -> None:
    pods = [
        PodResourceUsage("small", "ns", 10.0, 64.0),
        PodResourceUsage("large", "ns", 10.0, 1024.0),
    ]
    summary = NamespaceResourceSummary(namespace="ns", pods=pods)
    assert summary.top_memory_consumers[0].pod_name == "large"


def test_profile_namespace_with_mock() -> None:
    def mock_runner(_cmd: str) -> str:
        return SAMPLE_TOP_OUTPUT

    summary = profile_namespace("test", runner=mock_runner)
    assert summary.namespace == "test"
    assert len(summary.pods) == 3


def test_profile_namespace_empty() -> None:
    def mock_runner(_cmd: str) -> str:
        return "NAME  CPU(cores)  MEMORY(bytes)\n"

    summary = profile_namespace("empty-ns", runner=mock_runner)
    assert summary.pods == []


def test_parse_memory_g_si() -> None:
    """SI Gigabyte (G = 10^9 bytes) in resource_profiling."""
    result = _parse_memory_mi("1G")
    assert abs(result - 953.674) < 0.01


def test_parse_memory_m_si() -> None:
    """SI Megabyte (M = 10^6 bytes) in resource_profiling."""
    result = _parse_memory_mi("1M")
    assert abs(result - 0.953674) < 0.0001


def test_parse_memory_bare_number() -> None:
    """Bare number falls through to bytes conversion."""
    result = _parse_memory_mi("1048576")
    assert abs(result - 1.0) < 0.001


def test_parse_top_output_skips_bad_lines() -> None:
    """Lines that fail value parsing should be silently skipped."""
    raw = (
        "NAME  CPU(cores)  MEMORY(bytes)\n"
        "good  100m  256Mi\n"
        "bad   notacpu  notamem\n"
    )
    pods = parse_top_output(raw, "test")
    assert len(pods) == 1
    assert pods[0].pod_name == "good"


def test_namespace_summary_empty_pods() -> None:
    summary = NamespaceResourceSummary(namespace="empty", pods=[])
    assert summary.total_cpu_millicores == 0.0
    assert summary.total_memory_mi == 0.0
    assert summary.top_cpu_consumers == []
    assert summary.top_memory_consumers == []


def test_parse_top_output_short_line_skipped() -> None:
    """Lines with fewer than 3 columns should be silently skipped."""
    raw = "NAME  CPU(cores)  MEMORY(bytes)\nshort-line\n"
    pods = parse_top_output(raw, "test")
    assert pods == []


def test_profile_namespace_uses_default_runner() -> None:
    """profile_namespace with no runner invokes subprocess via _default_runner."""
    mock_result = MagicMock()
    mock_result.stdout = SAMPLE_TOP_OUTPUT
    with patch("subprocess.run", return_value=mock_result):
        summary = profile_namespace("default")
    assert len(summary.pods) == 3
    assert summary.namespace == "default"
