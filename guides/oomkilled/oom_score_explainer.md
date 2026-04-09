# OOM Score Explainer — How Linux Chooses Which Process to Kill

When a Kubernetes node runs out of memory, the Linux kernel's OOM killer selects
a process to terminate. Understanding the selection algorithm helps you protect
critical workloads.

## The OOM Score

Each process has an `/proc/<pid>/oom_score` (0–1000). Higher score = more likely
to be killed. The kernel calculates it from:

- **Memory footprint** — the more RAM the process uses, the higher the score.
- **`oom_score_adj`** — an administrator-controlled adjustment (-1000 to +1000).
  Kubernetes sets this based on QoS class.

## Kubernetes QoS Classes and OOM Priority

| QoS Class | oom_score_adj | When set | Kill priority |
|-----------|--------------|----------|---------------|
| **Guaranteed** | -997 | `requests == limits` for ALL resources | Last |
| **Burstable** | 2–999 (proportional) | `requests < limits` or partial | Middle |
| **BestEffort** | 1000 | No requests or limits set | First |

## Practical Implications

### Protect Critical Pods

Set `requests == limits` to get **Guaranteed** QoS:

```yaml
resources:
  requests:
    memory: 256Mi
    cpu: 500m
  limits:
    memory: 256Mi
    cpu: 500m
```

This gives your pod `oom_score_adj = -997`, making it nearly immune to the OOM killer.

### Verify QoS Class

```bash
kubectl get pod <pod> -n <ns> -o jsonpath='{.status.qosClass}'
# Outputs: Guaranteed / Burstable / BestEffort
```

### Check OOM Score on the Node

```bash
# SSH to the node, then:
cat /proc/$(pgrep -f myapp)/oom_score
cat /proc/$(pgrep -f myapp)/oom_score_adj
```

## What Happens When a Pod is OOMKilled

1. Container exceeds its `limits.memory`.
2. Linux cgroup enforces the limit and sends **SIGKILL** to the container process.
3. Exit code is **137** (128 + signal 9).
4. Kubernetes sets `lastState.terminated.reason = OOMKilled`.
5. If `restartPolicy: Always` (default), the pod restarts → CrashLoopBackOff if it keeps OOMing.

## Diagnosis

```bash
# Confirm OOMKill
kubectl describe pod <pod> -n <ns> | grep -A5 "Last State"

# Check node memory pressure
kubectl describe node <node> | grep -A5 "MemoryPressure"

# Check node allocatable memory
kubectl describe node <node> | grep -A3 "Allocatable"
```

## Node-Level OOM Events

```bash
# On the node — recent OOM kill log entries
dmesg | grep -i "oom"
dmesg | grep -i "killed process"
journalctl -k | grep -i "oom"
```
