# kubectl Debug Cheatsheet

> Print this. Put it next to your keyboard. You'll need it at 3am.

## Pod Lifecycle

```bash
# What's wrong with this pod?
kubectl describe pod <pod> -n <ns>

# Logs from crashed container
kubectl logs <pod> -n <ns> --previous

# Follow live logs
kubectl logs <pod> -n <ns> -f

# Events in namespace (sorted by time)
kubectl get events -n <ns> --sort-by='.lastTimestamp'

# All pods with status
kubectl get pods -A -o wide
```

## Resource Usage

```bash
# Live CPU/memory (needs metrics-server)
kubectl top pod -n <ns>
kubectl top pod -n <ns> --sort-by=memory
kubectl top node

# Resource requests/limits for all pods
kubectl get pods -n <ns> -o custom-columns=\
"NAME:.metadata.name,\
CPU-REQ:.spec.containers[*].resources.requests.cpu,\
MEM-REQ:.spec.containers[*].resources.requests.memory,\
CPU-LIM:.spec.containers[*].resources.limits.cpu,\
MEM-LIM:.spec.containers[*].resources.limits.memory"
```

## Exec & Debug

```bash
# Shell into running pod
kubectl exec -it <pod> -n <ns> -- /bin/sh

# Run one-off command
kubectl exec <pod> -n <ns> -- cat /etc/config

# Debug with ephemeral container (K8s 1.23+)
kubectl debug -it <pod> -n <ns> --image=busybox --target=<container>

# Copy file from pod
kubectl cp <ns>/<pod>:/path/to/file ./local-file

# Port-forward
kubectl port-forward <pod> 8080:8080 -n <ns>
```

## Networking

```bash
# DNS test
kubectl exec -it <pod> -- nslookup kubernetes.default

# HTTP test
kubectl exec -it <pod> -- curl -sv http://service-name/health

# Check service endpoints
kubectl get endpoints <service> -n <ns>

# Describe service
kubectl describe svc <service> -n <ns>

# Check NetworkPolicies
kubectl get networkpolicy -n <ns>
```

## Storage

```bash
# PVC status
kubectl get pvc -n <ns>
kubectl describe pvc <pvc> -n <ns>

# PV status
kubectl get pv -o wide

# StorageClasses
kubectl get sc
```

## Node Debugging

```bash
# Node resource pressure
kubectl describe node <node> | grep -A5 "Conditions:"

# Node allocatable resources
kubectl describe node <node> | grep -A5 "Allocatable:"

# Pods on a specific node
kubectl get pods --all-namespaces --field-selector spec.nodeName=<node>

# Cordon/uncordon
kubectl cordon <node>     # stop scheduling new pods
kubectl uncordon <node>   # resume scheduling

# Drain (evict pods for maintenance)
kubectl drain <node> --ignore-daemonsets --delete-emptydir-data
```

## RBAC

```bash
# What can this service account do?
kubectl auth can-i --list --as=system:serviceaccount:<ns>:<sa>

# Can I do X?
kubectl auth can-i get pods -n <ns>
kubectl auth can-i create deployments -n <ns>

# Who can do X?
kubectl who-can get secrets -n <ns>   # needs kubectl-who-can plugin
```

## Rollouts

```bash
# Rollout history
kubectl rollout history deploy/<name> -n <ns>

# Rollback
kubectl rollout undo deploy/<name> -n <ns>

# Rollback to specific revision
kubectl rollout undo deploy/<name> -n <ns> --to-revision=2

# Status
kubectl rollout status deploy/<name> -n <ns>
```

## Useful Aliases

Add to `~/.bashrc` or `~/.zshrc`:

```bash
alias k='kubectl'
alias kgp='kubectl get pods'
alias kgpa='kubectl get pods -A'
alias kdp='kubectl describe pod'
alias klp='kubectl logs'
alias kex='kubectl exec -it'
alias kpf='kubectl port-forward'
alias kns='kubectl config set-context --current --namespace'
```

## One-liners

```bash
# Watch pods refresh
watch kubectl get pods -n <ns>

# All non-running pods
kubectl get pods -A | grep -v Running | grep -v Completed

# Force delete stuck terminating pod
kubectl delete pod <pod> -n <ns> --grace-period=0 --force

# Get all resources in a namespace
kubectl api-resources --verbs=list --namespaced | awk '{print $1}' | \
  xargs -I{} kubectl get {} -n <ns> --ignore-not-found 2>/dev/null

# Top 5 pods by memory (all namespaces)
kubectl top pod -A --sort-by=memory | head -6
```
