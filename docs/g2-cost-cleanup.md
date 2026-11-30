# G2 cost and cleanup gate (OFF-1, 2026-11-30)
Planning estimates, USD, Seoul on-demand Linux, before tax, credits, and variable traffic. No deployment authorized.
| Item | Unit estimate |
|---|---:|
| EKS standard support | $0.10/h |
| m6i.large | $0.118/h |
| g6.xlarge | $0.9896/h each |
| NAT gateway | $0.059/h + $0.059/GB (estimate) |
| Public IPv4 | $0.005/h |
| gp3 | $0.0912/GB-month (estimate) |
| ECR | storage and applicable transfer |
Bootstrap fixed baseline ~ $0.288/h (50 GiB); GPU phase ~ $2.292/h (250 GiB), using 730 hours/month for EBS approximation. Example: 2h bootstrap/cleanup plus 4h GPU = ~$9.74 before variable costs. Plan $15–20 as a working envelope, not a hard cap. Recheck rates before ON.
Sources: https://aws.amazon.com/eks/pricing/ ; https://aws.amazon.com/vpc/pricing/ ; https://instances.usage.ai/aws/ec2/g6.xlarge ; https://instances.usage.ai/aws/ec2/m6i.large ; https://aws-pricing.com/ap-northeast-2.html . NAT regional rate is a planning assumption.
## Cleanup order (ON only)
1. Stop submitting Jobs; export metrics, logs, dashboard evidence and verify S3 results. Do not delete existing G1 bucket.
2. Confirm current AWS account, region, Kubernetes context and Terraform state. Delete lab workloads; scale GPU desired size to zero using Terraform plan/apply with the same local variables. Verify EC2 termination and record timestamps.
3. Uninstall lab Helm releases and remove lab namespaces while the API is reachable. Avoid deleting unrelated resources.
4. ECR repository has force_delete=false. List images in the exact Terraform-managed repository and delete only experiment image digests (including image index/attestation manifests if present); verify repository empty. Never use a broad account-wide deletion command.
5. Generate terraform plan -destroy -out=g2-destroy.tfplan; inspect for only G2 resources. Apply that reviewed plan. If partial failure, retain state and troubleshoot; never delete state to hide resources.
6. Confirm terraform state list is empty and verify EKS cluster, EC2/ASGs, EBS, NAT, EIP, ECR and VPC/ENIs in Seoul are gone for G2. Existing G1 S3 data stays. Billing may lag; check Cost Explorer later.
## OFF safety
Do not run apply until runbook and bootstrap dependency checks are complete. Keep tfvars, plans, state, credentials and local backup files outside Git. Saved bootstrap plan must be regenerated after configuration changes or public IP changes.
