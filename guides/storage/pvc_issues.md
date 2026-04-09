# PVC Issues — Troubleshooting Guide

## Quick Status Check

```bash
# All PVCs across all namespaces
kubectl get pvc -A

# Detailed PVC info
kubectl describe pvc <pvc-name> -n <ns>

# All persistent volumes
kubectl get pv -o wide
```

## Common PVC Failure Patterns

### 1. PVC Stuck in Pending

**Cause A:** No PersistentVolume matches the PVC's requirements.

```bash
kubectl describe pvc <pvc-name> -n <ns>
# Look for: "no persistent volumes available for this claim"

kubectl get pv -o wide
# Check if any PV has matching capacity, accessModes, storageClass
```

**Fix:** Create a matching PV or verify the StorageClass has a provisioner.

---

**Cause B:** StorageClass doesn't exist or has no provisioner.

```bash
kubectl get sc                        # list StorageClasses
kubectl describe sc <sc-name>         # check provisioner field
kubectl get pods -n kube-system | grep -i provisioner  # check provisioner is running
```

**Fix:** Install the CSI driver / provisioner for your storage backend.

---

**Cause C:** Volume topology mismatch (e.g., EBS volumes are AZ-specific).

```bash
kubectl describe pvc <pvc-name> -n <ns> | grep -A5 "topology"
kubectl get node -o yaml | grep topology
```

**Fix:** Set `volumeBindingMode: WaitForFirstConsumer` in the StorageClass so the
volume is provisioned in the same AZ as the pod.

---

### 2. PVC in Lost State

The backing PV was deleted while the PVC was still bound.

```bash
kubectl describe pvc <pvc-name> -n <ns>
# reason: "Lost"
```

**Fix:** Recreate the PV manually pointing to the same storage backend, then
patch the PVC to re-bind it. Or delete the PVC and redeploy.

---

### 3. ReadWriteOnce (RWO) Contention

RWO volumes can only be mounted by one node at a time. Multi-replica deployments
using RWO PVCs will have pods stuck in Pending on different nodes.

```bash
kubectl describe pod <pod> -n <ns>
# Event: "Volume is already exclusively attached to one node"
```

**Fix:** Use `ReadWriteMany` (RWX) storage (NFS, EFS, Longhorn) or switch to a
StatefulSet with per-pod PVCs.

---

### 4. Mount Failure in Running Pod

```bash
kubectl describe pod <pod> -n <ns> | grep -A5 "MountVolume"
# "Unable to attach or mount volumes"

# Check CSI driver pods
kubectl get pods -n kube-system | grep csi
kubectl logs <csi-driver-pod> -n kube-system
```

---

## StorageClass Reference

```bash
# Default StorageClass (has "default" annotation)
kubectl get sc -o jsonpath='{range .items[?(@.metadata.annotations.storageclass\.kubernetes\.io/is-default-class=="true")]}{.metadata.name}{"\n"}{end}'

# Change default StorageClass
kubectl patch sc <old-default> -p '{"metadata": {"annotations":{"storageclass.kubernetes.io/is-default-class":"false"}}}'
kubectl patch sc <new-default> -p '{"metadata": {"annotations":{"storageclass.kubernetes.io/is-default-class":"true"}}}'
```

## Reclaim Policy

| Policy | What happens when PVC is deleted |
|--------|----------------------------------|
| `Retain` | PV stays; data preserved; must be manually reclaimed |
| `Delete` | PV and underlying storage deleted automatically |
| `Recycle` | (Deprecated) Basic scrub then made available again |

```bash
# Check reclaim policy
kubectl get pv <pv-name> -o jsonpath='{.spec.persistentVolumeReclaimPolicy}'
```
