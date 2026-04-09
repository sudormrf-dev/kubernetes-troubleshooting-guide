"""Tests for memory analysis and limits calculator."""

from __future__ import annotations

import pytest

from guides.oomkilled.limits_calculator import (
    calculate_limits,
    suggest_limits_table,
)
from guides.oomkilled.memory_analysis import (
    PodMemoryInfo,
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
