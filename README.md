# Kubernetes Troubleshooting Guide

[![CI](https://github.com/$(gh api user --jq .login 2>/dev/null)/kubernetes-troubleshooting-guide/actions/workflows/ci.yml/badge.svg)](https://github.com/$(gh api user --jq .login 2>/dev/null)/kubernetes-troubleshooting-guide/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

> **You're on-call. A pod is CrashLoopBackOff. It's 3am. This guide is for you.**

Stop guessing. Stop Googling. This toolkit gives you executable diagnostic scripts, decision trees, and battle-tested kubectl commands to resolve the most painful Kubernetes issues within minutes — not hours.

---

## Why This Exists

Every SRE and on-call engineer has been there: paged at 3am, a pod is cycling, the logs are cryptic, and you have to figure out whether it's an OOM issue, a missing secret, a broken liveness probe, or a networking bug — all while production is on fire.

This guide fills a gap: **no single resource combines executable diagnostic scripts with structured decision trees** for the issues that cause 80% of Kubernetes on-call incidents.

---

## Decision Tree

```mermaid
flowchart TD
    A[Pod Not Running] --> B{kubectl get pod}
    B --> C[CrashLoopBackOff]
    B --> D[OOMKilled]
    B --> E[Pending]
    B --> F[ImagePullBackOff]

    C --> C1{Check exit code}
    C1 -->|exit 1| C2[App error → check logs]
    C1 -->|exit 137| C3[OOM → see 02_oomkilled]
    C1 -->|exit 126/128| C4[Permission error → check securityContext]
    C1 -->|exit 1 + liveness| C5[Probe misconfigured → adjust thresholds]
    C2 --> C6[kubectl logs pod --previous]
    C3 --> D
    C4 --> C7[Check runAsUser / capabilities]
    C5 --> C8[Increase initialDelaySeconds]

    D --> D1[kubectl top pod]
    D1 --> D2{Usage vs Limit}
    D2 -->|> 90%| D3[Increase memory limit]
    D2 -->|spike| D4[Profile app for leak]
    D2 -->|steady| D5[Rightsize with limits_calculator.py]

    E --> E1{kubectl describe pod}
    E1 -->|Insufficient resources| E2[Scale node group]
    E1 -->|Unschedulable| E3[Check node selectors / taints]
    E1 -->|PVC not bound| E4[See 05_storage guide]

    F --> F1[Check image tag exists]
    F1 --> F2[Verify imagePullSecrets]
```

---

## Quick Start

```bash
# Clone the repo
git clone https://github.com/YOUR_USERNAME/kubernetes-troubleshooting-guide
cd kubernetes-troubleshooting-guide

# Install dev dependencies
pip install -r requirements.txt

# Run the all-in-one diagnostic
python scripts/k8s_doctor.py --namespace your-namespace

# Analyze a specific pod
python scripts/pod_analyzer.py --pod your-pod --namespace your-namespace

# Diagnose a CrashLoopBackOff
python guides/01_crashloopbackoff/diagnosis_script.py --pod your-pod --namespace your-namespace

# Calculate memory limits from observed usage
python guides/02_oomkilled/limits_calculator.py --observed-mb 512
```

---

## Quick Reference Card: Top 10 kubectl Debug Commands

| # | Command | What it tells you |
|---|---------|-------------------|
| 1 | `kubectl describe pod <pod> -n <ns>` | Events, restart count, exit codes, resource limits |
| 2 | `kubectl logs <pod> -n <ns> --previous` | Logs from the **last** crashed container |
| 3 | `kubectl get events -n <ns> --sort-by='.lastTimestamp'` | Timeline of what happened in the namespace |
| 4 | `kubectl top pod <pod> -n <ns>` | Live CPU/memory usage (needs metrics-server) |
| 5 | `kubectl exec -it <pod> -- /bin/sh` | Interactive shell for manual inspection |
| 6 | `kubectl get pod <pod> -o yaml` | Full pod spec including computed fields |
| 7 | `kubectl describe node $(kubectl get pod <pod> -o jsonpath='{.spec.nodeName}')` | Node pressure, allocatable resources |
| 8 | `kubectl rollout history deploy/<name>` | Deployment history for rollbacks |
| 9 | `kubectl diff -f manifest.yaml` | What would change if you applied this |
| 10 | `kubectl auth can-i --list --as=system:serviceaccount:<ns>:<sa>` | What a service account can do |

---

## Repository Structure

```
kubernetes-troubleshooting-guide/
├── guides/
│   ├── 01_crashloopbackoff/    # CrashLoopBackOff diagnosis + fixes
│   ├── 02_oomkilled/           # OOMKilled memory analysis + rightsizing
│   ├── 03_network_issues/      # DNS, NetworkPolicy, connectivity
│   ├── 04_performance/         # CPU/memory profiling
│   └── 05_storage/             # PVC, StorageClass, mount issues
├── scripts/
│   ├── k8s_doctor.py           # One-shot cluster health diagnostic
│   └── pod_analyzer.py         # Batch pod error categorization
├── cheatsheets/
│   └── kubectl_debug_cheatsheet.md
└── tests/                      # 10+ tests with mocked kubectl
```

---

## Guides Overview

### 01 — CrashLoopBackOff

The most common Kubernetes issue. A pod starts, crashes, Kubernetes restarts it, and it crashes again.

**Root causes covered:**
- Application errors (non-zero exit code)
- Out of memory (exit code 137)
- Missing secrets or ConfigMaps
- Misconfigured liveness probes
- File permission errors
- ImagePull failures

**Tools:**
- `diagnosis_script.py` — auto-detects the cause from `kubectl describe` output
- `common_causes.md` — kubectl commands for each cause
- `kubectl_commands.md` — full command reference

### 02 — OOMKilled

Your container exceeded its memory limit and Linux killed it with SIGKILL (exit 137).

**Tools:**
- `memory_analysis.py` — parse `kubectl top pod` output, compute usage ratio
- `limits_calculator.py` — recommend limits from observed usage with safety margin
- `oom_score_explainer.md` — how the Linux OOM killer chooses victims

### 03 — Network Issues

DNS resolution failures, NetworkPolicy blocking traffic, service connectivity issues.

**Tools:**
- `network_debug.py` — wrap kubectl exec for ping/nslookup/curl inside pods
- `networkpolicy_checker.py` — analyze NetworkPolicy rules affecting a pod
- `dns_debug.md` — CoreDNS troubleshooting steps

### 04 — Performance

CPU throttling and memory pressure before things crash.

**Tools:**
- `resource_profiling.py` — baseline resource usage across a namespace

### 05 — Storage

PVC stuck in Pending, ReadWriteOnce contention, CSI driver issues.

**Tools:**
- `storage_debug.py` — diagnose PVC/PV binding issues
- `pvc_issues.md` — common storage failure patterns

---

## Running Diagnostics

### All-in-one cluster check

```bash
python scripts/k8s_doctor.py
# Checks all namespaces for pods in error states
# Output: categorized list with suggested fixes
```

### CrashLoopBackOff diagnosis

```bash
python guides/01_crashloopbackoff/diagnosis_script.py --pod my-app-xyz --namespace production
# Output: CrashCause.OOM_KILLED / CrashCause.CONFIG_ERROR / etc.
```

### Memory rightsizing

```bash
# From observed usage (MB), get recommended limit
python guides/02_oomkilled/limits_calculator.py --observed-mb 384
# Output: recommended limit: 512Mi (33% headroom)
```

---

## Running Tests

```bash
pip install pytest pytest-cov
pytest --cov=guides --cov=scripts -v
```

---

## Contributing

Issues, fixes, and new guides are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

High-value contributions:
- New crash cause patterns in `diagnosis_script.py`
- Additional network debugging scenarios
- Real-world war stories in guide markdown files

---

## License

MIT — see [LICENSE](LICENSE).
