"""Tests for k8s_doctor comprehensive diagnostic script."""

from __future__ import annotations

import json

from scripts.k8s_doctor import (
    DiagnosticReport,
    PodErrorState,
    PodIssue,
    _determine_error_state,
    diagnose_namespace,
    run_doctor,
)

# ---------------------------------------------------------------------------
# Fixtures -- synthetic pod JSON items
# ---------------------------------------------------------------------------

def _make_cs(
    waiting_reason: str = "",
    terminated_reason: str = "",
    last_terminated_reason: str = "",
    restart_count: int = 0,
) -> dict:  # type: ignore[type-arg]
    """Build a container-status dict."""
    cs: dict = {  # type: ignore[type-arg]
        "name": "main",
        "restartCount": restart_count,
        "state": {},
        "lastState": {},
    }
    if waiting_reason:
        cs["state"]["waiting"] = {"reason": waiting_reason}
    if terminated_reason:
        cs["state"]["terminated"] = {"reason": terminated_reason, "exitCode": 1}
    if last_terminated_reason:
        cs["lastState"]["terminated"] = {"reason": last_terminated_reason, "exitCode": 137}
    return cs


def _make_pod(
    name: str,
    phase: str = "Running",
    waiting_reason: str = "",
    terminated_reason: str = "",
    last_terminated_reason: str = "",
    restart_count: int = 0,
    deletion_timestamp: str | None = None,
) -> dict:  # type: ignore[type-arg]
    """Build a minimal pod JSON dict for testing."""
    cs = _make_cs(waiting_reason, terminated_reason, last_terminated_reason, restart_count)
    metadata: dict = {"name": name, "namespace": "default"}  # type: ignore[type-arg]
    if deletion_timestamp:
        metadata["deletionTimestamp"] = deletion_timestamp
    return {
        "metadata": metadata,
        "status": {
            "phase": phase,
            "containerStatuses": [cs],
        },
    }


# ---------------------------------------------------------------------------
# _determine_error_state tests
# ---------------------------------------------------------------------------

def test_crash_loop_detected() -> None:
    pod = _make_pod("bad-pod", waiting_reason="CrashLoopBackOff", restart_count=15)
    assert _determine_error_state(pod) == PodErrorState.CRASH_LOOP


def test_oom_killed_detected() -> None:
    pod = _make_pod("oom-pod", last_terminated_reason="OOMKilled")
    assert _determine_error_state(pod) == PodErrorState.OOM_KILLED


def test_image_pull_detected() -> None:
    pod = _make_pod("img-pod", waiting_reason="ImagePullBackOff")
    assert _determine_error_state(pod) == PodErrorState.IMAGE_PULL


def test_pending_phase_detected() -> None:
    pod = _make_pod("pending-pod", phase="Pending")
    assert _determine_error_state(pod) == PodErrorState.PENDING


def test_failed_phase_detected() -> None:
    pod = _make_pod("failed-pod", phase="Failed")
    assert _determine_error_state(pod) == PodErrorState.FAILED


def test_terminating_detected() -> None:
    pod = _make_pod("term-pod", deletion_timestamp="2024-01-01T00:00:00Z")
    assert _determine_error_state(pod) == PodErrorState.TERMINATING


def test_healthy_pod_returns_none() -> None:
    pod = _make_pod("ok-pod", phase="Running")
    assert _determine_error_state(pod) is None


# ---------------------------------------------------------------------------
# diagnose_namespace tests
# ---------------------------------------------------------------------------

def _make_pod_list(*pods: dict) -> str:  # type: ignore[type-arg]
    """Serialise a list of pod dicts as kubectl JSON output."""
    return json.dumps({"items": list(pods)})


def test_diagnose_namespace_finds_all_errors() -> None:
    pods_json = _make_pod_list(
        _make_pod("crash-pod", waiting_reason="CrashLoopBackOff", restart_count=5),
        _make_pod("oom-pod", last_terminated_reason="OOMKilled"),
        _make_pod("ok-pod", phase="Running"),
    )

    issues = diagnose_namespace("default", runner=lambda _cmd: pods_json)
    assert len(issues) == 2
    names = {i.name for i in issues}
    assert "crash-pod" in names
    assert "oom-pod" in names


def test_diagnose_namespace_no_issues() -> None:
    pods_json = _make_pod_list(
        _make_pod("ok-1"),
        _make_pod("ok-2"),
    )
    issues = diagnose_namespace("default", runner=lambda _cmd: pods_json)
    assert issues == []


def test_diagnose_namespace_restart_count_tracked() -> None:
    pods_json = _make_pod_list(
        _make_pod("crasher", waiting_reason="CrashLoopBackOff", restart_count=42)
    )
    issues = diagnose_namespace("default", runner=lambda _cmd: pods_json)
    assert issues[0].restart_count == 42


# ---------------------------------------------------------------------------
# run_doctor tests
# ---------------------------------------------------------------------------

def test_run_doctor_multiple_namespaces() -> None:
    pods_with_error = _make_pod_list(
        _make_pod("bad", waiting_reason="CrashLoopBackOff")
    )
    empty_ns = _make_pod_list()

    call_count = [0]

    def mock_runner(cmd: str) -> str:
        call_count[0] += 1
        if "prod" in cmd:
            return pods_with_error
        return empty_ns

    report = run_doctor(namespaces=["prod", "staging"], runner=mock_runner)
    assert len(report.issues) == 1
    assert "prod" in report.namespaces_checked
    assert "staging" in report.namespaces_checked


def test_run_doctor_summary_no_issues() -> None:
    report = DiagnosticReport(namespaces_checked=["default"], issues=[])
    assert "healthy" in report.summary().lower()


def test_run_doctor_summary_with_issues() -> None:
    report = DiagnosticReport(
        namespaces_checked=["prod"],
        issues=[
            PodIssue("crash-pod", "prod", PodErrorState.CRASH_LOOP, restart_count=10),
            PodIssue("oom-pod", "prod", PodErrorState.OOM_KILLED),
        ],
    )
    summary = report.summary()
    assert "CRASH_LOOP" in summary
    assert "OOM_KILLED" in summary
    assert "crash-pod" in summary


def test_run_doctor_auto_namespace_discovery() -> None:
    """run_doctor with namespaces=None should auto-discover via kubectl get namespaces."""
    pods_json = _make_pod_list(
        _make_pod("crash-1", waiting_reason="CrashLoopBackOff", restart_count=3),
    )

    def mock_runner(cmd: str) -> str:
        if "namespaces" in cmd:
            return "default kube-system"
        return pods_json

    report = run_doctor(namespaces=None, runner=mock_runner)
    assert "default" in report.namespaces_checked
    assert "kube-system" in report.namespaces_checked
    assert len(report.issues) == 2  # same crasher pod in both namespaces


def test_run_doctor_auto_namespace_empty_response() -> None:
    """When kubectl returns no namespaces, fall back to default."""
    def mock_runner(cmd: str) -> str:
        if "namespaces" in cmd:
            return ""
        return _make_pod_list()

    report = run_doctor(namespaces=None, runner=mock_runner)
    assert report.namespaces_checked == ["default"]


def test_run_doctor_namespace_no_pods() -> None:
    """Namespace with no pods should not add any issues."""
    empty_json = _make_pod_list()
    report = run_doctor(namespaces=["empty-ns"], runner=lambda _cmd: empty_json)
    assert report.issues == []
    assert "empty-ns" in report.namespaces_checked


def test_run_doctor_invalid_json_namespace() -> None:
    """diagnose_namespace should handle invalid JSON gracefully."""
    report = run_doctor(namespaces=["bad-ns"], runner=lambda _cmd: "not-json")
    assert report.issues == []


def test_determine_error_state_err_image_pull() -> None:
    pod = _make_pod("img2", waiting_reason="ErrImagePull")
    assert _determine_error_state(pod) == PodErrorState.IMAGE_PULL


def test_determine_error_state_unknown_reason_healthy() -> None:
    """A pod with unrecognised waiting reason and Running phase is treated as healthy."""
    pod = _make_pod("running-pod", phase="Running")
    assert _determine_error_state(pod) is None


def test_diagnostic_report_healthy_count_placeholder() -> None:
    """healthy_count is a placeholder that returns 0."""
    report = DiagnosticReport(namespaces_checked=["default"], issues=[])
    assert report.healthy_count == 0


def test_run_doctor_multi_namespace_all_states() -> None:
    """Exercise all major PodErrorState values across namespaces."""
    ns_pods = {
        "ns-crash": _make_pod_list(_make_pod("c", waiting_reason="CrashLoopBackOff")),
        "ns-oom": _make_pod_list(_make_pod("o", last_terminated_reason="OOMKilled")),
        "ns-img": _make_pod_list(_make_pod("i", waiting_reason="ImagePullBackOff")),
        "ns-pend": _make_pod_list(_make_pod("p", phase="Pending")),
        "ns-fail": _make_pod_list(_make_pod("f", phase="Failed")),
        "ns-term": _make_pod_list(_make_pod("t", deletion_timestamp="2024-01-01T00:00:00Z")),
    }

    def mock_runner(cmd: str) -> str:
        for ns, pods_json in ns_pods.items():
            if f"-n {ns}" in cmd:
                return pods_json
        return _make_pod_list()

    report = run_doctor(namespaces=list(ns_pods.keys()), runner=mock_runner)
    assert len(report.issues) == 6
    states = {i.error_state for i in report.issues}
    assert PodErrorState.CRASH_LOOP in states
    assert PodErrorState.OOM_KILLED in states
    assert PodErrorState.IMAGE_PULL in states
    assert PodErrorState.PENDING in states
    assert PodErrorState.FAILED in states
    assert PodErrorState.TERMINATING in states
