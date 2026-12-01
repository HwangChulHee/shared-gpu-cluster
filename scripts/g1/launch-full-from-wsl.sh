#!/usr/bin/env bash
# One dedicated EC2, bounded run, local admin owns all Terraform actions.
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
export AWS_PAGER=""
region=ap-northeast-2
bucket=shared-gpu-cluster-351889159717-ap-northeast-2-an
tf=infra/g1-full
[[ $# == 1 && $1 == --run ]] || { echo "Usage: bash $0 --run (creates paid GPU EC2; automatically destroys this dedicated stack)"; exit 2; }
for cmd in terraform aws git python3 flock; do command -v "$cmd" >/dev/null; done
exec 9>"$tf/.run.lock"
flock -n 9 || { echo "Another G1 controller is running"; exit 1; }
account=$(aws sts get-caller-identity --query Account --output text)
[[ "$account" == 351889159717 ]] || { echo "Wrong AWS account"; exit 1; }
session="g1-full-$(date -u +%Y%m%dT%H%M%SZ)"
revision=$(git rev-parse HEAD)
git diff --quiet -- "$tf" scripts/g1 scripts/run-yolo-benchmark.py
git diff --cached --quiet -- "$tf" scripts/g1 scripts/run-yolo-benchmark.py
# Ensure the exact revision is available to the instance, not just local WSL.
git fetch origin main
git merge-base --is-ancestor "$revision" origin/main || { echo "Commit must exist on origin/main"; exit 1; }
localdir="artifacts/g1-full/$session"
mkdir -p "$localdir"
dest="s3://$bucket/results/g1-full/$session/"
export TF_VAR_session="$session" TF_VAR_revision="$revision"
terraform -chdir="$tf" init -input=false
terraform -chdir="$tf" validate
existing=$(terraform -chdir="$tf" state list 2>/dev/null || true)
[[ -z "$existing" ]] || { echo "Existing state is not empty; refusing to launch or destroy"; exit 1; }
terraform -chdir="$tf" plan -input=false -out=launch.tfplan
# Automated gate: only creations in this fresh, dedicated module.
terraform -chdir="$tf" show -json launch.tfplan | python3 -c 'import json,sys; p=json.load(sys.stdin); r=[x for x in p["resource_changes"] if x["mode"]=="managed"]; assert len(r)==7 and all(x["change"]["actions"]==["create"] for x in r), "Unexpected plan"'
cleanup() {
  rc=$?
  trap - EXIT INT TERM
  set +e
  echo "[CLEANUP] Downloading any remaining evidence, then deleting dedicated resources"
  aws s3 sync "$dest" "$localdir/" --region "$region" --no-progress
  if [[ -n "$instance" ]]; then
    aws ec2 get-console-output --region "$region" --instance-id "$instance" --latest --output json > "$localdir/ec2-console.json"
  fi
  terraform -chdir="$tf" plan -destroy -input=false -out=cleanup.tfplan &&
    terraform -chdir="$tf" apply -input=false cleanup.tfplan
  cleanup_rc=$?
  terraform -chdir="$tf" state list
  if (( cleanup_rc != 0 )); then
    echo "CLEANUP FAILED: retain state; inspect $tf and rerun destroy with same TF_VAR values." >&2
    exit 1
  fi
  echo "[DONE] Evidence: $localdir ; S3: $dest"
  exit "$rc"
}
instance=""
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
terraform -chdir="$tf" apply -input=false launch.tfplan
instance=$(terraform -chdir="$tf" output -raw instance_id)
echo "[RUN] $session $instance ; revision=$revision"
deadline=$((SECONDS+7200))
while (( SECONDS < deadline )); do
  state=$(aws ec2 describe-instances --region "$region" --instance-ids "$instance" --query 'Reservations[0].Instances[0].State.Name' --output text)
  if aws s3 cp "$dest""status.json" "$localdir/status.json" --region "$region" --no-progress 2>/dev/null; then
    aws s3 sync "$dest" "$localdir/" --region "$region" --no-progress
    python3 - "$localdir" <<'PY'
import csv,json,sys
from pathlib import Path
p=Path(sys.argv[1])
s=json.loads((p/"status.json").read_text())
assert s["exit_code"]==0, s
c=json.loads((p/"complete.json").read_text())
assert c["attempts"]==c["planned"]==30, c
assert len(list(csv.DictReader((p/"runs.csv").open())))==30
print((p/"report.md").read_text())
PY
    exit 0
  fi
  echo "[$(date -Is)] EC2=$state; incremental results:"
  aws s3 ls "$dest" --region "$region" || true
  if [[ "$state" == stopped || "$state" == terminated ]]; then
    echo "Instance stopped without terminal S3 marker; preserving available evidence" >&2
    exit 1
  fi
  sleep 30
done
echo "Two-hour limit reached; preserving partial evidence and deleting lab." >&2
exit 1
