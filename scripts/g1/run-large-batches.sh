#!/usr/bin/env bash
# Run as ubuntu on a bootstrapped G1 host. No EC2 creation or termination.
set -euo pipefail
cd "$(dirname "$0")/../.."
bucket=shared-gpu-cluster-351889159717-ap-northeast-2-an
region=ap-northeast-2
session="g1-large-$(date -u +%Y%m%dT%H%M%SZ)"
[[ -f /var/lib/g1-bootstrap/success ]] || { echo "Complete G1 bootstrap first" >&2; exit 1; }
source "$HOME/gpu-venv/bin/activate"
nvidia-smi
python - <<'PY'
import torch, ultralytics
assert torch.cuda.is_available()
assert torch.cuda.device_count() == 1
assert "L4" in torch.cuda.get_device_name(0)
assert torch.__version__ == "2.9.1+cu126"
assert ultralytics.__version__ == "8.4.211"
PY
mkdir -p datasets
archive=/tmp/coco2017-perf-5k.tar.gz
aws s3 cp "s3://$bucket/datasets/coco2017-perf-5k.tar.gz" "$archive" --region "$region"
echo "6c354ad5753fbc91b7016ea51ed430bcef960eeda2a7175aac30998d89c54e39  $archive" | sha256sum -c -
tar -xzf "$archive" -C datasets/
echo "aaa0050c8cf3337160f48f8a2f1c310203ca37ee2f79aa087f509a0535f14642  datasets/coco2017-perf-5k/manifest.json" | sha256sum -c -
# Preload model weights before timing, as in the original G1 measurements.
python -c 'from ultralytics import YOLO; YOLO("yolo11n.pt")'
python scripts/g1/run-performance-suite.py --session "$session" --large-batches --dry-run
echo "SESSION=$session"
python -u scripts/g1/run-performance-suite.py --session "$session" --large-batches --upload-s3
cat "artifacts/g1-comparisons/$session/comparison.csv"
echo "Evidence: s3://$bucket/results/g1-comparisons/$session/"
echo "Inspect training.log for OOM and effective batch before interpreting timings. Terminate EC2 from local admin CLI."
