# DNS Debugging in Kubernetes

DNS issues are a leading cause of mysterious service connectivity failures.
This guide covers CoreDNS troubleshooting from pod-level to cluster-level.

## Quick Checks

```bash
# Is CoreDNS running?
kubectl get pods -n kube-system -l k8s-app=kube-dns

# Is the CoreDNS service healthy?
kubectl get svc -n kube-system kube-dns

# CoreDNS logs (recent errors)
kubectl logs -n kube-system -l k8s-app=kube-dns --tail=50
```

## Test DNS from Inside a Pod

```bash
# Full DNS lookup
kubectl exec -it <pod> -n <ns> -- nslookup kubernetes.default

# Test service DNS (FQDN)
kubectl exec -it <pod> -n <ns> -- nslookup my-service.my-namespace.svc.cluster.local

# Check /etc/resolv.conf inside the pod
kubectl exec -it <pod> -n <ns> -- cat /etc/resolv.conf
```

Expected `/etc/resolv.conf`:
```
nameserver 10.96.0.10          # CoreDNS cluster IP
search default.svc.cluster.local svc.cluster.local cluster.local
options ndots:5
```

## Common DNS Failure Patterns

### NXDOMAIN (Name not found)

```bash
# Check the service exists
kubectl get svc my-service -n my-namespace

# Verify the service has endpoints
kubectl get endpoints my-service -n my-namespace

# Check the pod's namespace — DNS search path is namespace-relative
kubectl exec -it <pod> -- nslookup my-service               # short name
kubectl exec -it <pod> -- nslookup my-service.other-namespace.svc.cluster.local
```

### Timeout / No Response

```bash
# Check CoreDNS resource limits — OOMKilled CoreDNS = cluster-wide DNS outage
kubectl describe pod -n kube-system -l k8s-app=kube-dns | grep -A5 "OOMKilled"

# Test direct connectivity to CoreDNS
kubectl exec -it <pod> -- nc -zuv 10.96.0.10 53

# Check if NetworkPolicy is blocking CoreDNS access
kubectl get networkpolicy -A | grep -v "^NAMESPACE"
```

### ndots:5 Causing Slow Lookups

With `ndots:5`, short names trigger 5 search path iterations before the absolute
lookup. This adds latency.

**Fix:** Override in your pod spec:
```yaml
dnsConfig:
  options:
    - name: ndots
      value: "2"
```

## CoreDNS ConfigMap

```bash
# View CoreDNS config
kubectl get configmap coredns -n kube-system -o yaml
```

Common additions to the Corefile:
```
.:53 {
    errors
    health
    ready
    kubernetes cluster.local in-addr.arpa ip6.arpa {
      pods insecure
      fallthrough in-addr.arpa ip6.arpa
    }
    forward . /etc/resolv.conf        # upstream DNS
    cache 30
    loop
    reload
    loadbalance
}
```

## Restart CoreDNS

```bash
kubectl rollout restart deployment/coredns -n kube-system
kubectl rollout status deployment/coredns -n kube-system
```
