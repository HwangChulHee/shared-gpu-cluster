# G2 NVIDIA Device Plugin

OFF-1: manifests only. Do not install until G2 ON and the intended EKS context has been verified.

Chart baseline: NVIDIA 0.17.1 (pinned, not a claim of latest). Default affinity is cleared because the Terraform workload=gpu label is the placement contract. No GPU sharing.

## Offline render (no AWS resources)

Run from repository root:

```bash
helm repo add nvdp https://nvidia.github.io/k8s-device-plugin
helm repo update
helm template nvdp nvdp/nvidia-device-plugin --version 0.17.1 --namespace kube-system -f k8s/g2/device-plugin/values.yaml > /tmp/g2-device-plugin.yaml
```

Inspect rendered DaemonSet selector, affinity, tolerations and image. Confirm driver/runtime compatibility and chart version before ON.

## ON only

Verify kubectl context points to the G2 EKS cluster and system add-ons are healthy first.

```bash
helm upgrade --install nvdp nvdp/nvidia-device-plugin --version 0.17.1 --namespace kube-system -f k8s/g2/device-plugin/values.yaml --wait --timeout 5m
kubectl -n kube-system get ds,pods -o wide
kubectl get nodes -l workload=gpu -o 'custom-columns=NAME:.metadata.name,GPU:.status.allocatable.nvidia\.com/gpu'
kubectl apply -f k8s/g2/device-plugin/smoke-test.yaml
kubectl wait --for=jsonpath='{.status.phase}'=Succeeded pod/gpu-smoke-test --timeout=180s
kubectl logs gpu-smoke-test
kubectl delete pod gpu-smoke-test
```

Expected: two GPU nodes each advertise one GPU, two plugin pods ready, smoke test prints L4. If smoke test fails, inspect pod events and plugin logs before cleanup. No resources deployed or runtime verified during OFF-1.
