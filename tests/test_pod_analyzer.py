"""Tests for pod_analyzer batch categorisation."""

from __future__ import annotations

import json

from scripts.pod_analyzer import PodAnalysisResult, analyze_pods


def _make_pod(
    name: str,
    phase: str = "Running",
    waiting_reason: str = "",
    last_terminated_reason: str = "",
    restart_count: int = 0,
) -> dict:  # type: ignore[type-arg]
    cs: dict = {  # type: ignore[type-arg]
        "name": "main",
        "restartCount": restart_count,
        "state": {},
        "lastState": {},
    }
    if waiting_reason:
        cs["state"]["waiting"] = {"reason": waiting_reason}
    if last_terminated_reason:
        cs["lastState"]["terminated"] = {"reason": last_terminated_reason, "exitCode": 137}

    return {
        "metadata": {"name": name, "namespace": "default"},
        "status": {"phase": phase, "containerStatuses": [cs]},
    }


def _pods_json(*pods: dict) -> str:  # type: ignore[type-arg]
    return json.dumps({"items": list(pods)})


def test_analyze_pods_all_healthy() -> None:
    raw = _pods_json(_make_pod("ok-1"), _make_pod("ok-2"))

    def mock_runner(_cmd: str) -> str:
        return raw

    result = analyze_pods("default", runner=mock_runner)
    assert result.total_pods == 2
    assert result.healthy_pods == 2
    assert result.total_issues == 0
    assert result.issues_by_type == {}


def test_analyze_pods_with_crash_loop() -> None:
    raw = _pods_json(
        _make_pod("crasher", waiting_reason="CrashLoopBackOff", restart_count=5),
        _make_pod("healthy"),
    )

    def mock_runner(_cmd: str) -> str:
        return raw

    result = analyze_pods("default", runner=mock_runner)
    assert result.total_pods == 2
    assert result.healthy_pods == 1
    assert result.total_issues == 1
    assert "CRASH_LOOP" in result.issues_by_type


def test_analyze_pods_mixed_errors() -> None:
    raw = _pods_json(
        _make_pod("crash-1", waiting_reason="CrashLoopBackOff"),
        _make_pod("oom-1", last_terminated_reason="OOMKilled"),
        _make_pod("ok-1"),
    )

    def mock_runner(_cmd: str) -> str:
        return raw

    result = analyze_pods("default", runner=mock_runner)
    assert result.total_issues == 2
    assert "CRASH_LOOP" in result.issues_by_type
    assert "OOM_KILLED" in result.issues_by_type


def test_analyze_pods_invalid_json() -> None:
    def mock_runner(_cmd: str) -> str:
        return "not-json"

    result = analyze_pods("default", runner=mock_runner)
    assert result.total_pods == 0
    assert result.healthy_pods == 0


def test_pod_analysis_result_report_healthy() -> None:
    result = PodAnalysisResult(
        namespace="ns", total_pods=2, healthy_pods=2, issues_by_type={}
    )
    report = result.report()
    assert "All pods are healthy" in report


def test_pod_analysis_result_report_with_issues() -> None:
    raw = _pods_json(
        _make_pod("bad", waiting_reason="CrashLoopBackOff", restart_count=3),
    )

    def mock_runner(_cmd: str) -> str:
        return raw

    result = analyze_pods("prod", runner=mock_runner)
    report = result.report()
    assert "CRASH_LOOP" in report
    assert "bad" in report
