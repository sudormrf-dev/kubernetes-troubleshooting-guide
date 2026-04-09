# kubectl Commands — CrashLoopBackOff Reference

## CrashLoopBackOff

```bash
# Full pod description — events, exit codes, resource limits
kubectl describe pod <pod> -n <ns>

# Logs from the previous (crashed) container instance
kubectl logs <pod> -n <ns> --previous

# Namespace event timeline — shows OOM kills, probe failures, scheduling events
kubectl get events -n <ns> --sort-by='.lastTimestamp'
```

## OOMKilled

```bash
# Show last known state and exit reason
kubectl describe pod <pod> | grep -A 5 "OOMKilled"

# Live CPU and memory usage (requires metrics-server)
kubectl top pod <pod> -n <ns>

# Memory limits for all containers in a pod
kubectl get pod <pod> -n <ns> -o jsonpath='{range .spec.containers[*]}{.name}{"\t"}{.resources.limits.memory}{"\n"}{end}'
```

## Network

```bash
# Test DNS resolution from inside the pod
kubectl exec -it <pod> -- nslookup kubernetes.default

# Test HTTP connectivity to a service
kubectl exec -it <pod> -- curl -v http://service-name/health

# Check if a port is reachable
kubectl exec -it <pod> -- nc -zv service-name 8080

# Capture network traffic (needs tcpdump in image)
kubectl exec -it <pod> -- tcpdump -i eth0 -w /tmp/capture.pcap
```

## Storage

```bash
# PVC status and bound volume
kubectl describe pvc <pvc-name> -n <ns>

# All persistent volumes and their status
kubectl get pv -o wide

# StorageClass details
kubectl describe storageclass <sc-name>

# Check mount paths in running pod
kubectl exec -it <pod> -- df -h
kubectl exec -it <pod> -- mount | grep <mount-path>
```

## General Debugging

```bash
# Get full pod YAML (includes computed fields, node assignment)
kubectl get pod <pod> -n <ns> -o yaml

# Check node where pod is running
kubectl get pod <pod> -n <ns> -o wide

# Node resource pressure
kubectl describe node $(kubectl get pod <pod> -n <ns> -o jsonpath='{.spec.nodeName}')

# Port-forward to test service locally
kubectl port-forward pod/<pod> 8080:8080 -n <ns>

# Run ephemeral debug container (K8s 1.23+)
kubectl debug -it <pod> --image=busybox --target=<container> -n <ns>

# Check RBAC permissions for a service account
kubectl auth can-i --list --as=system:serviceaccount:<ns>:<sa-name>
```
