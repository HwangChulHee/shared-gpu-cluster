# G1 full benchmark — local WSL controller

Run from repository root with AWS admin credentials and Terraform installed:

```bash
git pull --ff-only
bash scripts/g1/launch-full-from-wsl.sh --run
```

This is a paid run. The flag authorizes creation and automatic destruction of the dedicated stack, including cleanup on errors, interruption and timeout. Existing S3 bucket and instance profile are data sources, not deletion targets. No SSH ingress, no NAT or EKS. Do not run concurrent controllers. Keep WSL running.

The controller uses a unique UTC session and pinned Git revision, validates a seven-resource creation plan, waits for the S3 terminal marker and downloads results. It attempts to destroy the stack on exit. The host can stop itself but has no EC2 termination permissions. A two-hour polling deadline bounds normal operation; Terraform/API delays or controller death can extend it. If WSL dies or destroy fails, retain state, inspect AWS and use the original session/revision variables to destroy this stack. Do not delete state.

Results: artifacts/g1-full/<session>/ and s3://shared-gpu-cluster-351889159717-ap-northeast-2-an/results/g1-full/<session>/.

30 attempts: batches 8/16/32/64/128/256 with workers 2, and batch 32 workers 0/1/4/8, each three times. Fallback/OOM cases are excluded from exact averages. Unexpected failures abort with partial results. Sampled telemetry: GPU utilization, VRAM, temperature, power, host CPU/RAM; disk I/O and I/O wait not implemented. SVG charts, CSV, JSON and Markdown. Not a full factorial design.

Prerequisites: existing g1-gpu-ec2-role instance profile with dataset read and results write permissions, public Git clone access, G/VT quota >=4 and AZ capacity. Driver patch and Ubuntu AMI can differ from previous sessions; versions are checked for PyTorch and Ultralytics. New stack and orchestration are not yet live-tested.
