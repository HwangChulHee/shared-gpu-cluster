# G2 monitoring — OFF-1
Pinned baseline charts: kube-prometheus-stack 69.8.2 and dcgm-exporter 3.7.0. These are not latest-version claims. Verify EKS version, driver compatibility, rendered manifests and actual GPU visibility before ON. DCGM uses NVIDIA runtime device injection without requesting scheduler GPU resources; verify this works with the EKS NVIDIA AMI. SYS_ADMIN is a lab security trade-off. No public Grafana endpoint.

## OFF: render only
```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo add gpu-helm-charts https://nvidia.github.io/dcgm-exporter/helm-charts
helm repo update
helm template mon prometheus-community/kube-prometheus-stack --version 69.8.2 -n monitoring -f monitoring/g2/stack-values.yaml > /tmp/g2-stack.yaml
helm template dcgm gpu-helm-charts/dcgm-exporter --version 3.7.0 -n monitoring -f monitoring/g2/dcgm-values.yaml > /tmp/g2-dcgm.yaml
```
Inspect selectors, tolerations, resource requests, monitor selectors and datasource UID. No deployment.

## ON only
Verify intended cluster context. Install stack before DCGM (ServiceMonitor CRD). Use the same pinned chart versions and values with helm upgrade --install; create namespace monitoring. Apply dashboard.yaml. Check all targets and confirm GPU allocatable is still 2. Discover Grafana and Prometheus service names with kubectl get svc -n monitoring; port-forward locally. Export Prometheus query_range results and dashboard screenshots before destroy; ephemeral TSDB is lost on Pod replacement. Export automation and runtime tests are pending.
