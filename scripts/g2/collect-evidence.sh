#!/usr/bin/env bash
set -euo pipefail
: "${G2_ON:?Set G2_ON=YES only for the live lab}"
[[ "$G2_ON" == YES ]] || exit 1
: "${G2_CONTEXT:?Set verified G2 context}"
[[ "$(kubectl config current-context)" == "$G2_CONTEXT" && "$G2_CONTEXT" == arn:aws:eks:ap-northeast-2:*:cluster/shared-gpu-g2-eks ]] || exit 1
: "${G2_START:?Set experiment start Unix seconds}"
: "${G2_END:?Set experiment end Unix seconds}"
[[ "$G2_START" =~ ^[0-9]+$ && "$G2_END" =~ ^[0-9]+$ ]] && (( G2_END > G2_START )) || exit 1
cd "$(dirname "$0")/../.."
out="artifacts/g2/$(date -u +%Y%m%dT%H%M%SZ)-$$"
mkdir -p "$out"
k=(kubectl --context "$G2_CONTEXT")
"${k[@]}" get nodes -o json > "$out/nodes.json"
"${k[@]}" -n gpu-training get jobs,pods -o json > "$out/workloads.json"
"${k[@]}" -n gpu-training get events -o json > "$out/events.json"
"${k[@]}" -n monitoring get pods,svc -o wide > "$out/monitoring.txt"
while read -r pod; do
  [[ -n "$pod" ]] || continue
  "${k[@]}" -n gpu-training logs "$pod" --timestamps > "$out/${pod##*/}.log" 2>&1 || echo "Log unavailable: $pod" >&2
done < <("${k[@]}" -n gpu-training get pods -o name)
python3 - "$out" "$G2_START" "$G2_END" <<'PY'
import json, sys, urllib.request, urllib.parse
from pathlib import Path
out, start, end = sys.argv[1:]
base = "http://127.0.0.1:9090/api/v1/"
queries = {
    "gpu-util": "DCGM_FI_DEV_GPU_UTIL",
    "gpu-vram": "DCGM_FI_DEV_FB_USED",
    "gpu-power": "DCGM_FI_DEV_POWER_USAGE",
    "gpu-temp": "DCGM_FI_DEV_GPU_TEMP",
    "node-cpu": '100*(1-avg by(instance)(rate(node_cpu_seconds_total{mode="idle"}[2m])))',
    "node-memory": "node_memory_MemAvailable_bytes",
    "pod-phase": 'kube_pod_status_phase{namespace="gpu-training"}',
    "job-success": 'kube_job_status_succeeded{namespace="gpu-training"}',
    "job-failed": 'kube_job_status_failed{namespace="gpu-training"}',
    "gpu-allocatable": 'kube_node_status_allocatable{resource="nvidia_com_gpu"}',
    "targets-up": "up",
}
for name, query in queries.items():
    params = urllib.parse.urlencode(dict(query=query,start=start,end=end,step=15))
    with urllib.request.urlopen(base+"query_range?"+params,timeout=60) as response:
        data = json.load(response)
    if data.get("status") != "success":
        raise RuntimeError(name)
    if not data["data"]["result"]:
        print("WARNING: empty series",name,file=sys.stderr)
    Path(out,name+".json").write_text(json.dumps(data,indent=2))
print(out)
PY
