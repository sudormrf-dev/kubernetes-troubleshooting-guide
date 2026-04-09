"""Tests for memory analysis and limits calculator."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from guides.oomkilled.limits_calculator import (
    calculate_limits,
    suggest_limits_table,
)
from guides.oomkilled.memory_analysis import (
    PodMemoryInfo,
    fetch_memory_usage,
    parse_kubectl_top_output,
    parse_memory_value,
    report_high_memory_pods,
)

# ---------------------------------------------------------------------------
# parse_memory_value tests
# ---------------------------------------------------------------------------

def test_parse_mi() -> None:
    assert parse_memory_value("256Mi") == 256.0


def test_parse_gi() -> None:
    assert parse_memory_value("2Gi") == 2048.0


def test_parse_ki() -> None:
    assert abs(parse_memory_value("1024Ki") - 1.0) < 0.001


def test_parse_gi_large() -> None:
    assert parse_memory_value("4Gi") == 4096.0


def test_parse_g_si() -> None:
    """SI Gigabyte (G = 10^9 bytes)."""
    result = parse_memory_value("1G")
    assert abs(result - 953.674) < 0.01


def test_parse_m_si() -> None:
    """SI Megabyte (M = 10^6 bytes)."""
    result = parse_memory_value("1M")
    assert abs(result - 0.953674) < 0.0001


def test_parse_k_si() -> None:
    """SI Kilobyte (K = 10^3 bytes) should give ~0.000953674 MiB."""
    result = parse_memory_value("1K")
    assert abs(result - (1000.0 / (1024 * 1024))) < 1e-9


def test_parse_bare_bytes_int() -> None:
    """Bare integer byte count."""
    result = parse_memory_value("1048576")
    assert abs(result - 1.0) < 0.001


def test_parse_bare_bytes_zero() -> None:
    """Zero bytes should give 0.0 MiB (kubectl top can emit '0')."""
    assert parse_memory_value("0") == 0.0


def test_parse_bare_bytes_float_string() -> None:
    """Float byte string e.g. '2097152.0' should convert to MiB."""
    result = parse_memory_value("2097152.0")
    assert abs(result - 2.0) < 0.001


def test_parse_invalid_unit() -> None:
    with pytest.raises(ValueError, match="Unrecognised memory unit"):
        parse_memory_value("100Zi")


# ---------------------------------------------------------------------------
# parse_kubectl_top_output tests
# ---------------------------------------------------------------------------

SAMPLE_TOP_OUTPUT = """\
NAME                          CPU(cores)   MEMORY(bytes)
my-app-7d9f8b-xkr2p           15m          128Mi
redis-5c6f7b-9abc1             3m           64Mi
worker-6d9c8f-zp2qr            250m         512Mi
"""


def test_parse_top_output_count() -> None:
    pods = parse_kubectl_top_output(SAMPLE_TOP_OUTPUT, namespace="test")
    assert len(pods) == 3


def test_parse_top_output_values() -> None:
    pods = parse_kubectl_top_output(SAMPLE_TOP_OUTPUT, namespace="test")
    app_pod = next(p for p in pods if "my-app" in p.pod_name)
    assert app_pod.memory_usage_mi == 128.0
    assert app_pod.cpu_usage == "15m"


def test_parse_top_skips_header() -> None:
    pods = parse_kubectl_top_output(SAMPLE_TOP_OUTPUT, "ns")
    assert not any(p.pod_name == "NAME" for p in pods)


def test_report_high_memory_pods_filters() -> None:
    pods = [
        PodMemoryInfo("pod-a", "ns", "10m", 400.0, memory_limit_mi=512.0),  # 78%
        PodMemoryInfo("pod-b", "ns", "20m", 460.0, memory_limit_mi=512.0),  # 89%
        PodMemoryInfo("pod-c", "ns", "5m", 100.0, memory_limit_mi=512.0),   # 19%
    ]
    high = report_high_memory_pods(pods, threshold=0.8)
    assert len(high) == 1
    assert high[0].pod_name == "pod-b"


# ---------------------------------------------------------------------------
# calculate_limits tests
# ---------------------------------------------------------------------------

def test_calculate_limits_basic() -> None:
    rec = calculate_limits(256.0)
    assert rec.recommended_limit_mi >= 256.0 * 1.33
    assert rec.recommended_request_mi < rec.recommended_limit_mi


def test_calculate_limits_rounds_to_nice_boundary() -> None:
    rec = calculate_limits(300.0, safety_margin=0.33)
    # 300 * 1.33 = 399 -> rounds to 512 (next multiple of 128)
    assert rec.recommended_limit_mi % 128 == 0


def test_calculate_limits_small_value() -> None:
    rec = calculate_limits(50.0, safety_margin=0.5)
    # 50 * 1.5 = 75 -> < 128 Mi, should still be valid
    assert rec.recommended_limit_mi >= 75


def test_calculate_limits_yaml_output() -> None:
    rec = calculate_limits(512.0)
    yaml_str = rec.as_yaml()
    assert "requests:" in yaml_str
    assert "limits:" in yaml_str
    assert "memory:" in yaml_str


def test_calculate_limits_invalid_input() -> None:
    with pytest.raises(ValueError, match="observed_mi must be positive"):
        calculate_limits(-10.0)

    with pytest.raises(ValueError, match="observed_mi must be positive"):
        calculate_limits(0.0)


def test_suggest_limits_table() -> None:
    usages = [128.0, 256.0, 512.0]
    recs = suggest_limits_table(usages)
    assert len(recs) == 3
    for rec, usage in zip(recs, usages, strict=True):
        assert rec.observed_mi == usage
        assert rec.recommended_limit_mi > usage


def test_memory_recommendation_strings() -> None:
    rec = calculate_limits(200.0)
    assert rec.recommended_limit_str.endswith("Mi")
    assert rec.recommended_request_str.endswith("Mi")


def test_calculate_limits_invalid_safety_margin_zero() -> None:
    with pytest.raises(ValueError, match="safety_margin must be between"):
        calculate_limits(100.0, safety_margin=0.0)


def test_calculate_limits_invalid_safety_margin_negative() -> None:
    with pytest.raises(ValueError, match="safety_margin must be between"):
        calculate_limits(100.0, safety_margin=-0.1)


def test_calculate_limits_invalid_safety_margin_over_max() -> None:
    with pytest.raises(ValueError, match="safety_margin must be between"):
        calculate_limits(100.0, safety_margin=11.0)


def test_calculate_limits_invalid_request_ratio_zero() -> None:
    with pytest.raises(ValueError, match="request_ratio must be between"):
        calculate_limits(100.0, request_ratio=0.0)


def test_calculate_limits_invalid_request_ratio_over_one() -> None:
    with pytest.raises(ValueError, match="request_ratio must be between"):
        calculate_limits(100.0, request_ratio=1.1)


def test_calculate_limits_request_ratio_exactly_one() -> None:
    rec = calculate_limits(100.0, request_ratio=1.0)
    assert rec.recommended_request_mi == rec.recommended_limit_mi


def test_parse_top_output_empty_string() -> None:
    pods = parse_kubectl_top_output("", "default")
    assert pods == []


def test_parse_top_output_only_header() -> None:
    pods = parse_kubectl_top_output("NAME  CPU(cores)  MEMORY(bytes)\n", "default")
    assert pods == []


def test_parse_top_output_ignores_invalid_lines() -> None:
    raw = "NAME  CPU(cores)  MEMORY(bytes)\nbadline\n"
    pods = parse_kubectl_top_output(raw, "default")
    assert pods == []


def test_parse_top_output_gi_unit() -> None:
    raw = "NAME  CPU(cores)  MEMORY(bytes)\nbig-pod  500m  2Gi\n"
    pods = parse_kubectl_top_output(raw, "default")
    assert len(pods) == 1
    assert pods[0].memory_usage_mi == 2048.0


def test_pod_memory_info_usage_ratio_no_limit() -> None:
    pod = PodMemoryInfo("p", "ns", "10m", 256.0, memory_limit_mi=None)
    assert pod.usage_ratio is None
    assert pod.is_near_limit is False


def test_pod_memory_info_usage_ratio_zero_limit() -> None:
    pod = PodMemoryInfo("p", "ns", "10m", 256.0, memory_limit_mi=0.0)
    assert pod.usage_ratio is None


def test_report_high_memory_pods_no_limits() -> None:
    pods = [PodMemoryInfo("p", "ns", "10m", 500.0, memory_limit_mi=None)]
    assert report_high_memory_pods(pods, threshold=0.8) == []


def test_fetch_memory_usage_with_mock() -> None:
    raw = "NAME  CPU(cores)  MEMORY(bytes)\nmy-pod  10m  128Mi\n"
    result = fetch_memory_usage("test", runner=lambda _cmd: raw)
    assert len(result) == 1
    assert result[0].pod_name == "my-pod"


def test_parse_top_output_skips_invalid_memory_unit() -> None:
    """Lines with unrecognised memory units should be silently skipped."""
    raw = (
        "NAME  CPU(cores)  MEMORY(bytes)\n"
        "good-pod  10m  128Mi\n"
        "bad-pod   5m   100Zi\n"  # Zi = unrecognised
    )
    pods = parse_kubectl_top_output(raw, "default")
    assert len(pods) == 1
    assert pods[0].pod_name == "good-pod"


def test_fetch_memory_usage_uses_default_runner() -> None:
    """fetch_memory_usage with no runner invokes subprocess via _default_runner."""
    mock_result = MagicMock()
    mock_result.stdout = "NAME  CPU(cores)  MEMORY(bytes)\npod-x  20m  256Mi\n"
    mock_result.stderr = ""
    with patch("subprocess.run", return_value=mock_result):
        pods = fetch_memory_usage("default")
    assert len(pods) == 1
    assert pods[0].pod_name == "pod-x"
    assert pods[0].memory_usage_mi == 256.0
