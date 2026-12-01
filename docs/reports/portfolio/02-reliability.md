# EKS 기반 GPU 학습 환경 구축 및 운영 자동화

> 초안 | AWS · Terraform · Amazon EKS · NVIDIA L4 · Amazon S3

## 1. 시스템 아키텍처

```mermaid
flowchart TB
    Admin["Administrator<br/>Terraform · kubectl · Helm"]
    subgraph AWS["AWS · ap-northeast-2"]
        EKS["Amazon EKS Control Plane<br/>API Server · Scheduler · Job Controller"]
        subgraph VPC["VPC · 10.42.0.0/16"]
            IGW["Internet Gateway"]
            subgraph AZA["ap-northeast-2a"]
                subgraph PA["Public Subnet · 10.42.0.0/24"]
                    NAT["NAT Gateway"]
                end
                subgraph PRA["Private Subnet · 10.42.10.0/24"]
                    GA["GPU Worker · g6.xlarge · NVIDIA L4<br/>Training Pod · Device Plugin<br/>DCGM Exporter · Node Exporter"]
                end
            end
            subgraph AZC["ap-northeast-2c"]
                subgraph PC["Public Subnet · 10.42.1.0/24"]
                    PublicC["Public Subnet"]
                end
                subgraph PRC["Private Subnet · 10.42.11.0/24"]
                    GB["GPU Worker · g6.xlarge · NVIDIA L4<br/>Training Pod · Device Plugin<br/>DCGM Exporter · Node Exporter"]
                    CPU["CPU Worker · m6i.large<br/>CoreDNS · Prometheus · Grafana<br/>kube-state-metrics · Node Exporter"]
                end
            end
            EP["S3 Gateway Endpoint"]
        end
        S3[("Amazon S3<br/>Dataset · Checkpoint · Results")]
        ECR["Amazon ECR<br/>Training Container Image"]
        ASG["GPU Node Group / ASG<br/>Desired capacity: 2"]
    end
    Admin -->|"kubectl / Helm"| EKS
    Admin -. "Terraform / AWS API" .-> ASG
    EKS ---|"Private API"| GA
    EKS --- GB
    EKS --- CPU
    ASG -. "Instance management" .-> GA
    ASG -.-> GB
    GA --> NAT
    GB --> NAT
    CPU --> NAT
    NAT --> IGW
    IGW -->|"ECR API / registry"| ECR
    GA --> EP
    GB --> EP
    EP --> S3
    CPU -. "Metrics scrape" .-> GA
    CPU -. "Metrics scrape" .-> GB
```

*실험 초기 Worker 배치를 기준으로 표현하였다. Node Group은 두 Private Subnet을 사용하며, 실제 Node 배치는 변경될 수 있다. 일부 공통 시스템 DaemonSet과 세부 AWS API 경로는 생략하였다.*

| 설계 항목 | 구성 및 역할 |
|---|---|
| 네트워크 | 두 Availability Zone의 Private Subnet에 Worker 배치 |
| 외부 통신 | NAT Gateway를 통한 외부 서비스 및 ECR 접근 |
| 데이터 접근 | S3 Gateway Endpoint를 통한 데이터셋 및 Checkpoint 접근 |
| CPU Node Group | m6i.large 1대, 시스템 및 모니터링 워크로드 실행 |
| GPU Node Group | g6.xlarge 2대, NVIDIA L4 기반 학습 작업 실행 |
| 워크로드 분리 | Node Label, Taint 및 Toleration을 활용한 CPU·GPU 워크로드 분리 |
| GPU 관리 | NVIDIA Device Plugin 기반 GPU 자원 등록 및 할당 |
| 학습 실행 | Kubernetes Job |
| 이미지 관리 | Amazon ECR |
| 권한 관리 | IAM Role 및 EKS Pod Identity |
| 모니터링 | Prometheus, Grafana, DCGM Exporter |
| 인프라 관리 | Terraform 및 Auto Scaling Group |

## 2. 구축 목적

단일 GPU 서버에서 직접 수행하던 학습 실행, GPU 자원 관리 및 장애 복구를 Kubernetes 기반으로 자동화하고 운영 안정성을 검증한다.

## 3. GPU 자원 할당 및 스케줄링

GPU 2개가 구성된 클러스터에 각각 GPU 1개를 요청하는 학습 Job 3개를 제출하였다.

가용 GPU 및 CPU 자원이 부족하여 대기 중이던 Job은 기존 Job이 완료된 이후 자동으로 배치되었다. 별도의 수동 자원 할당 없이 전체 학습 Job 3개가 정상적으로 완료되었다.

[실험 원본 데이터](evidence/02-cluster/e03-scheduling/)

## 4. 학습 장애 복구

학습 도중 장애가 발생하더라도 처음부터 학습을 다시 수행하지 않도록 매 Epoch 완료 시 Checkpoint를 Amazon S3에 저장하고, 이를 기반으로 학습을 재개하는 구조를 구현하였다.

### 4.1 단일 GPU 서버 — 프로세스 장애

Epoch 2 완료 이후 학습 프로세스를 강제 종료하고 로컬 Checkpoint를 삭제하였다. S3에서 Checkpoint를 복원한 뒤 학습을 수동으로 재시작하였다.

| 검증 항목 | 결과 |
|---|---|
| 장애 주입 | SIGKILL |
| Checkpoint 무결성 | SHA256 일치 |
| 학습 재개 | Epoch 3 |
| 최종 결과 | 5/5 Epoch 완료 |
| 복구 방식 | 수동 |

[실험 원본 데이터](evidence/02-process-recovery/)

### 4.2 Kubernetes — Pod 장애

학습 중인 Pod를 삭제하였다. Job Controller가 대체 Pod를 생성하고, 학습 코드가 S3 Checkpoint를 자동으로 복원하여 학습을 재개하였다.

| 검증 항목 | 결과 |
|---|---|
| 장애 주입 | Training Pod 삭제 |
| 학습 재개 | Epoch 5 |
| 최종 결과 | 10/10 Epoch 완료 |
| Job 상태 | Complete |
| 복구 방식 | 자동 |

[실험 원본 데이터](evidence/02-cluster/e04-pod-loss/)

### 4.3 Kubernetes — Node 장애

학습 중인 GPU EC2를 종료하였다. 대체 Pod가 기존 정상 GPU Node에 배치되어 S3 Checkpoint를 복원하고 학습을 자동으로 재개하였다.

이와 별도로 Auto Scaling Group이 손실된 GPU EC2를 자동으로 교체하였다.

| 검증 항목 | 결과 |
|---|---|
| 장애 주입 | GPU EC2 종료 |
| 학습 재개 | Epoch 7 |
| 최종 결과 | 10/10 Epoch 완료 |
| Job 상태 | Complete |
| GPU Node 복원 | 1대 → 2대 |
| 복구 방식 | 자동 |

신규 GPU Node의 생성을 기다리지 않고 기존 정상 Node에서 학습을 완료하였으며, 별도의 수동 복구 작업 없이 학습 작업과 GPU 인프라가 복구되었다.

[실험 원본 데이터](evidence/02-cluster/e05-node-loss/)
