# CrashLoopBackOff — Common Causes & kubectl Commands

## 1. Out of Memory (OOM)

**Symptom:** Exit code 137, `OOMKilled` in `kubectl describe` output.

```bash
kubectl describe pod <pod> -n <ns> | grep -A5 "OOMKilled"
kubectl top pod <pod> -n <ns>
# See guides/02_oomkilled/ for memory rightsizing
```

**Fix:** Increase `resources.limits.memory` in the pod spec, or profile the app for memory leaks.

---

## 2. Config Error / Missing Environment Variable

**Symptom:** App exits immediately with a config parsing error.

```bash
kubectl logs <pod> -n <ns> --previous
kubectl describe pod <pod> -n <ns> | grep -A3 "Environment"
kubectl get configmap <cm-name> -n <ns> -o yaml
```

**Fix:** Verify all required environment variables are set in the Deployment/ConfigMap.

---

## 3. Missing Secret

**Symptom:** Pod fails to start with `secret "<name>" not found` or similar.

```bash
kubectl describe pod <pod> -n <ns> | grep -i secret
kubectl get secrets -n <ns>
kubectl get secret <secret-name> -n <ns> -o jsonpath='{.data}' | base64 --decode
```

**Fix:** Create the missing secret:
```bash
kubectl create secret generic <name> --from-literal=key=value -n <ns>
```

---

## 4. Liveness Probe Misconfiguration

**Symptom:** Pod restarts regularly, logs show "Liveness probe failed".

```bash
kubectl describe pod <pod> -n <ns> | grep -A5 "Liveness"
kubectl get pod <pod> -n <ns> -o jsonpath='{.spec.containers[*].livenessProbe}'
```

**Fix:** Adjust probe settings:
```yaml
livenessProbe:
  httpGet:
    path: /healthz
    port: 8080
  initialDelaySeconds: 30   # Give app time to start
  periodSeconds: 10
  failureThreshold: 3
```

---

## 5. Permission Error

**Symptom:** Exit code 126 (not executable) or 1 with "Permission denied" in logs.

```bash
kubectl logs <pod> -n <ns> --previous | grep -i permission
kubectl describe pod <pod> -n <ns> | grep -A5 "securityContext"
```

**Fix:** Check `securityContext` — if the container runs as a non-root user, verify file ownership:
```yaml
securityContext:
  runAsUser: 1000
  runAsGroup: 3000
  fsGroup: 2000
```

---

## 6. ImagePull Failure

**Symptom:** `ErrImagePull` or `ImagePullBackOff` in pod status.

```bash
kubectl describe pod <pod> -n <ns> | grep -A5 "Failed"
kubectl get pod <pod> -n <ns> -o jsonpath='{.spec.containers[*].image}'
# Check imagePullSecrets
kubectl get pod <pod> -n <ns> -o jsonpath='{.spec.imagePullSecrets}'
```

**Fix:** Verify the image tag exists in the registry and `imagePullSecrets` is correctly configured:
```bash
kubectl create secret docker-registry regcred \
  --docker-server=<registry> \
  --docker-username=<user> \
  --docker-password=<password> \
  -n <ns>
```
