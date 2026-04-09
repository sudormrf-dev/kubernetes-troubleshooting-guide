"""Storage debugging utilities for Kubernetes PVCs and PVs.

Diagnoses PersistentVolumeClaim binding issues, StorageClass problems,
and mount failures.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
from dataclasses import dataclass
from enum import Enum, auto
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


class PVCStatus(Enum):
    """PVC binding status."""

    BOUND = auto()
    PENDING = auto()
    LOST = auto()
    UNKNOWN = auto()


@dataclass
class PVCInfo:
    """Information about a PersistentVolumeClaim."""

    name: str
    namespace: str
    status: PVCStatus
    storage_class: str
    capacity: str
    access_modes: list[str]
    volume_name: str | None = None
    reason: str = ""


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


def _parse_pvc_status(phase: str) -> PVCStatus:
    """Map a PVC phase string to a PVCStatus enum."""
    mapping = {
        "Bound": PVCStatus.BOUND,
        "Pending": PVCStatus.PENDING,
        "Lost": PVCStatus.LOST,
    }
    return mapping.get(phase, PVCStatus.UNKNOWN)


def parse_pvc_list(raw_json: str) -> list[PVCInfo]:
    """Parse the JSON output of ``kubectl get pvc -o json``.

    Args:
        raw_json: JSON string from kubectl.

    Returns:
        List of :class:`PVCInfo` objects.
    """
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError:
        return []

    pvcs = []
    for item in data.get("items", []):
        meta = item.get("metadata", {})
        spec = item.get("spec", {})
        status_obj = item.get("status", {})

        phase = status_obj.get("phase", "Unknown")
        capacity = status_obj.get("capacity", {}).get("storage", "?")
        access_modes = spec.get("accessModes", [])
        storage_class = spec.get("storageClassName", "")
        volume_name = spec.get("volumeName")

        pvcs.append(
            PVCInfo(
                name=meta.get("name", "unknown"),
                namespace=meta.get("namespace", "default"),
                status=_parse_pvc_status(phase),
                storage_class=storage_class,
                capacity=capacity,
                access_modes=access_modes,
                volume_name=volume_name,
            )
        )

    return pvcs


def get_pvc_list(
    namespace: str = "default",
    runner: Callable[[str], str] | None = None,
) -> list[PVCInfo]:
    """Fetch all PVCs in a namespace.

    Args:
        namespace: Kubernetes namespace.
        runner: Optional command runner for testing.

    Returns:
        List of :class:`PVCInfo` objects.
    """
    if runner is None:
        runner = _default_runner

    cmd = f"kubectl get pvc -n {namespace} -o json"
    raw = runner(cmd)
    return parse_pvc_list(raw)


def find_stuck_pvcs(pvcs: list[PVCInfo]) -> list[PVCInfo]:
    """Return PVCs that are not in Bound state.

    Args:
        pvcs: List of PVCInfo objects.

    Returns:
        Filtered list of non-Bound PVCs.
    """
    return [p for p in pvcs if p.status != PVCStatus.BOUND]


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Debug PVC/storage issues in a namespace.")
    parser.add_argument("--namespace", "-n", default="default")
    args = parser.parse_args()

    pvcs = get_pvc_list(args.namespace)
    if not pvcs:
        print(f"No PVCs found in namespace '{args.namespace}'.")  # noqa: T201
        return

    print(f"\nPVCs in '{args.namespace}':")  # noqa: T201
    header = f"{'NAME':<40} {'STATUS':<10} {'CAPACITY':<10} {'STORAGE CLASS':<25} {'VOLUME'}"
    print(header)  # noqa: T201
    print("-" * 110)  # noqa: T201
    for p in pvcs:
        vol = p.volume_name or "-"
        print(  # noqa: T201
            f"{p.name:<40} {p.status.name:<10} {p.capacity:<10} {p.storage_class:<25} {vol}"
        )

    stuck = find_stuck_pvcs(pvcs)
    if stuck:
        print(f"\n{len(stuck)} PVC(s) not in Bound state:")  # noqa: T201
        for p in stuck:
            print(f"  {p.name} ({p.status.name})")  # noqa: T201
        print("\nTroubleshooting:")  # noqa: T201
        print("  kubectl describe pvc <name> -n <ns>   # Check events")  # noqa: T201
        print("  kubectl get sc                         # Check StorageClasses")  # noqa: T201
        print("  kubectl get pv -o wide                 # Check available PVs")  # noqa: T201
    else:
        print("\nAll PVCs are Bound.")  # noqa: T201


if __name__ == "__main__":
    main()
