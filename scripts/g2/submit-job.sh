#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${G2_IMAGE:?Set G2_IMAGE to the pushed immutable ECR image}"
: "${G2_BUCKET:?Set G2_BUCKET to the existing dataset bucket}"
run=${1:?run ID required}
batch=${2:-32}
epochs=${3:-3}
if [[ "${G2_ON:-}" != YES ]]; then
  python3 scripts/g2/render-job.py --run-id "$run" --image "$G2_IMAGE" --bucket "$G2_BUCKET" --batch "$batch" --epochs "$epochs"
  exit 0
fi
: "${G2_CONTEXT:?Set G2_CONTEXT to the verified G2 kubeconfig context}"
[[ "$(kubectl config current-context)" == "$G2_CONTEXT" && "$G2_CONTEXT" == arn:aws:eks:ap-northeast-2:*:cluster/shared-gpu-g2-eks ]] || { echo "Wrong cluster context" >&2; exit 1; }
python3 scripts/g2/render-job.py --run-id "$run" --image "$G2_IMAGE" --bucket "$G2_BUCKET" --batch "$batch" --epochs "$epochs" | kubectl --context "$G2_CONTEXT" create -f -
