"""Tests for CrashLoopBackOff diagnosis script."""

from __future__ import annotations

from guides.crashloopbackoff.diagnosis_script import (
    CrashCause,
    diagnose_crash,
    parse_crash_cause,
)

# ---------------------------------------------------------------------------
# parse_crash_cause unit tests
# ---------------------------------------------------------------------------

def test_oom_killed_by_reason() -> None:
    output = """
    State:          Waiting
      Reason:       CrashLoopBackOff
    Last State:     Terminated
      Reason:       OOMKilled
      Exit Code:    137
    """
    assert parse_crash_cause(output) == CrashCause.OOM_KILLED


def test_oom_killed_by_exit_code() -> None:
    output = "Exit Code: 137\nSome other text"
    assert parse_crash_cause(output) == CrashCause.OOM_KILLED


def test_image_pull_backoff() -> None:
    output = "Reason: ImagePullBackOff\nMessage: Back-off pulling image myrepo/app:v1.2.3"
    assert parse_crash_cause(output) == CrashCause.IMAGE_PULL


def test_err_image_pull() -> None:
    output = "Failed to pull image: ErrImagePull rpc error..."
    assert parse_crash_cause(output) == CrashCause.IMAGE_PULL


def test_missing_secret() -> None:
    output = """
    Warning  Failed  42s  kubelet  Error: secret "db-password" not found
    """
    assert parse_crash_cause(output) == CrashCause.MISSING_SECRET


def test_liveness_probe_failure() -> None:
    output = "Liveness probe failed: HTTP probe failed with statuscode: 500"
    assert parse_crash_cause(output) == CrashCause.LIVENESS_PROBE


def test_permission_denied() -> None:
    output = "Error: permission denied: /app/server\nExit Code: 1"
    assert parse_crash_cause(output) == CrashCause.PERMISSION_ERROR


def test_app_error_generic() -> None:
    output = "Container exited with Exit Code: 1 - application startup failed"
    assert parse_crash_cause(output) == CrashCause.APP_ERROR


def test_unknown_cause() -> None:
    output = "Pod is running normally. No issues detected."
    assert parse_crash_cause(output) == CrashCause.UNKNOWN


# ---------------------------------------------------------------------------
# diagnose_crash integration with mocked runner
# ---------------------------------------------------------------------------

def test_diagnose_crash_uses_runner() -> None:
    """diagnose_crash should pass pod/namespace to runner and return parsed result."""
    captured_cmd: list[str] = []

    def mock_runner(cmd: str) -> str:
        captured_cmd.append(cmd)
        return "Last State: Terminated\nReason: OOMKilled\nExit Code: 137"

    result = diagnose_crash("my-pod", namespace="production", runner=mock_runner)

    assert result == CrashCause.OOM_KILLED
    assert len(captured_cmd) == 1
    assert "my-pod" in captured_cmd[0]
    assert "production" in captured_cmd[0]


def test_diagnose_crash_default_namespace() -> None:
    def mock_runner(cmd: str) -> str:
        assert "-n default" in cmd
        return "Exit Code: 1"

    diagnose_crash("pod-xyz", runner=mock_runner)


def test_diagnose_crash_image_pull() -> None:
    def mock_runner(_cmd: str) -> str:
        return "Reason: ErrImagePull\nFailed to pull image nginx:broken"

    result = diagnose_crash("bad-image-pod", runner=mock_runner)
    assert result == CrashCause.IMAGE_PULL


def test_config_error_env_var() -> None:
    output = "Error: invalid configuration\nCould not load config"
    assert parse_crash_cause(output) == CrashCause.CONFIG_ERROR


def test_config_error_environment_variable() -> None:
    output = "Error: environment variable DATABASE_URL is not set"
    assert parse_crash_cause(output) == CrashCause.CONFIG_ERROR


def test_permission_error_exit_126() -> None:
    output = "Exit Code: 126\n/app/start.sh: Permission denied"
    assert parse_crash_cause(output) == CrashCause.PERMISSION_ERROR


def test_image_pull_back_off_pulling() -> None:
    output = "Back-off pulling image myrepo/app:latest"
    assert parse_crash_cause(output) == CrashCause.IMAGE_PULL


def test_app_error_exit_code_space_separator() -> None:
    """exit code with space separator should match APP_ERROR regex."""
    output = "Container terminated with exit code 2"
    assert parse_crash_cause(output) == CrashCause.APP_ERROR
