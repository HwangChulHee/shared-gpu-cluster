#!/usr/bin/env bash
# Run on the dedicated G1 EC2 as ubuntu, after bootstrap. No self-termination privileges.
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONUNBUFFERED=1
source "$HOME/gpu-venv/bin/activate"
[[ -f /var/lib/g1-bootstrap/success ]] || { echo "Bootstrap incomplete"; exit 1; }
bucket=shared-gpu-cluster-351889159717-ap-northeast-2-an
session="${G1_SESSION:-g1-full-$(date -u +%Y%m%dT%H%M%SZ)}"
nvidia-smi
python - <<'PY'
import torch, ultralytics
assert torch.cuda.is_available() and torch.cuda.device_count()==1
assert "L4" in torch.cuda.get_device_name(0)
assert torch.__version__=="2.9.1+cu126"
assert ultralytics.__version__=="8.4.211"
PY
mkdir -p datasets
archive=/tmp/coco2017-perf-5k.tar.gz
aws s3 cp "s3://$bucket/datasets/coco2017-perf-5k.tar.gz" "$archive" --region ap-northeast-2 --no-progress
echo "6c354ad5753fbc91b7016ea51ed430bcef960eeda2a7175aac30998d89c54e39  $archive" | sha256sum -c -
tar -xzf "$archive" -C datasets/
echo "aaa0050c8cf3337160f48f8a2f1c310203ca37ee2f79aa087f509a0535f14642  datasets/coco2017-perf-5k/manifest.json" | sha256sum -c -
python -c 'from ultralytics import YOLO; YOLO("yolo11n.pt")'
python scripts/run-yolo-benchmark.py --dataset datasets/coco2017-perf-5k --dry-run
echo "SESSION=$session"
python scripts/g1/full-benchmark.py --session "$session"
cat "artifacts/g1-full/$session/report.md"
