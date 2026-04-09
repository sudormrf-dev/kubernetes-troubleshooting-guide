"""Tests for storage debugging utilities."""

from __future__ import annotations

import json

from guides.storage.storage_debug import (
    PVCInfo,
    PVCStatus,
    _parse_pvc_status,
    find_stuck_pvcs,
    get_pvc_list,
    parse_pvc_list,
)


def _make_pvc_json(
    name: str,
    namespace: str = "default",
    phase: str = "Bound",
    storage_class: str = "standard",
    capacity: str = "1Gi",
    volume_name: str | None = "pv-abc",
) -> dict:  # type: ignore[type-arg]
    """Build a minimal PVC JSON dict."""
    return {
        "metadata": {"name": name, "namespace": namespace},
        "spec": {
            "storageClassName": storage_class,
            "accessModes": ["ReadWriteOnce"],
            "volumeName": volume_name,
        },
        "status": {
            "phase": phase,
            "capacity": {"storage": capacity},
        },
    }


def _make_pvc_list_json(*pvcs: dict) -> str:  # type: ignore[type-arg]
    return json.dumps({"items": list(pvcs)})


# ---------------------------------------------------------------------------
# _parse_pvc_status tests
# ---------------------------------------------------------------------------

def test_parse_bound() -> None:
    assert _parse_pvc_status("Bound") == PVCStatus.BOUND


def test_parse_pending() -> None:
    assert _parse_pvc_status("Pending") == PVCStatus.PENDING


def test_parse_lost() -> None:
    assert _parse_pvc_status("Lost") == PVCStatus.LOST


def test_parse_unknown() -> None:
    assert _parse_pvc_status("SomethingElse") == PVCStatus.UNKNOWN


# ---------------------------------------------------------------------------
# parse_pvc_list tests
# ---------------------------------------------------------------------------

def test_parse_pvc_list_single() -> None:
    raw = _make_pvc_list_json(_make_pvc_json("my-pvc"))
    pvcs = parse_pvc_list(raw)
    assert len(pvcs) == 1
    assert pvcs[0].name == "my-pvc"
    assert pvcs[0].status == PVCStatus.BOUND


def test_parse_pvc_list_multiple() -> None:
    raw = _make_pvc_list_json(
        _make_pvc_json("pvc-1", phase="Bound"),
        _make_pvc_json("pvc-2", phase="Pending"),
        _make_pvc_json("pvc-3", phase="Lost"),
    )
    pvcs = parse_pvc_list(raw)
    assert len(pvcs) == 3
    statuses = {p.name: p.status for p in pvcs}
    assert statuses["pvc-1"] == PVCStatus.BOUND
    assert statuses["pvc-2"] == PVCStatus.PENDING
    assert statuses["pvc-3"] == PVCStatus.LOST


def test_parse_pvc_list_invalid_json() -> None:
    assert parse_pvc_list("not-json") == []


def test_parse_pvc_list_empty() -> None:
    assert parse_pvc_list('{"items": []}') == []


# ---------------------------------------------------------------------------
# find_stuck_pvcs tests
# ---------------------------------------------------------------------------

def test_find_stuck_pvcs_all_bound() -> None:
    pvcs = [
        PVCInfo("a", "ns", PVCStatus.BOUND, "standard", "1Gi", []),
        PVCInfo("b", "ns", PVCStatus.BOUND, "standard", "2Gi", []),
    ]
    assert find_stuck_pvcs(pvcs) == []


def test_find_stuck_pvcs_mixed() -> None:
    pvcs = [
        PVCInfo("ok", "ns", PVCStatus.BOUND, "standard", "1Gi", []),
        PVCInfo("stuck", "ns", PVCStatus.PENDING, "standard", "1Gi", []),
        PVCInfo("lost", "ns", PVCStatus.LOST, "standard", "1Gi", []),
    ]
    stuck = find_stuck_pvcs(pvcs)
    assert len(stuck) == 2
    names = {p.name for p in stuck}
    assert "stuck" in names
    assert "lost" in names


# ---------------------------------------------------------------------------
# get_pvc_list tests
# ---------------------------------------------------------------------------

def test_get_pvc_list_with_mock() -> None:
    raw = _make_pvc_list_json(
        _make_pvc_json("vol-1"),
        _make_pvc_json("vol-2", phase="Pending"),
    )

    def mock_runner(_cmd: str) -> str:
        return raw

    pvcs = get_pvc_list("default", runner=mock_runner)
    assert len(pvcs) == 2


def test_get_pvc_list_empty_namespace() -> None:
    def mock_runner(_cmd: str) -> str:
        return '{"items": []}'

    pvcs = get_pvc_list("empty-ns", runner=mock_runner)
    assert pvcs == []
