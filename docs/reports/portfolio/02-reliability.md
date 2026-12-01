# GPU 학습 작업의 장애 복구 및 학습 연속성 검증

> 초안 | 2026-12-01 실험 기준 | AWS EC2 · Amazon EKS · Kubernetes Job · Amazon S3

## 1. 시스템 아키텍처

```mermaid
flowchart TB
    subgraph EKS["Amazon EKS"]
        J["Job Controller"] --> S["Scheduler"]
        S --> A
        S -. "장애 후 재배치" .-> B
        subgraph NG["GPU Managed Node Group / ASG"]
            A["GPU Worker A<br/>NVIDIA L4 · Training Pod"]
            B["GPU Worker B<br/>NVIDIA L4 · Replacement Pod"]
        end
        ASG["Auto Scaling Group"] -. "손실 EC2 교체" .-> NG
    end
    A -->|"Checkpoint 저장"| S3[("Amazon S3")]
    S3 -->|"Checkpoint 복원"| B
```

학습 상태를 S3에 영속화하고, Pod가 시작될 때 기존 Checkpoint를 확인하여 학습을 재개하도록 구현하였다. Job Controller는 실패한 Pod를 대체하고 Scheduler는 가용 GPU Node에 배치한다. ASG는 손실된 EC2를 교체한다.

## 2. 실험 목적

GPU 학습 중 프로세스, Pod 또는 Node가 손실되더라도 처음부터 학습하지 않고 마지막 Checkpoint부터 재개할 수 있는지 검증한다. 단일 GPU 서버의 복구 실험을 EKS 기반 자동 복구로 확장한다.

## 3. 실험 환경

| 항목 | 구성 |
|---|---|
| GPU | NVIDIA L4 (g6.xlarge) |
| 모델 | YOLO11n |
| 데이터셋 | COCO Train 5,000 / Validation 500 |
| 학습 조건 | Batch 32, Workers 2 |
| G1 | 단일 GPU EC2, 5 Epoch |
| G2 | EKS GPU Worker 2대, 10 Epoch |
| Checkpoint | Amazon S3 |

## 4. 장애 복구 실험

### 4.1 학습 프로세스 장애 (G1)

2 Epoch 완료 후 Checkpoint를 S3에 저장하였다. 학습 프로세스를 SIGKILL로 종료하고 로컬 중간 Checkpoint를 삭제한 뒤 S3에서 복원하여 학습을 재시작하였다.

```mermaid
flowchart LR
    A["Epoch 1–2"] --> B["S3 저장"]
    B --> C["SIGKILL / 로컬 파일 삭제"]
    C --> D["S3 복원 / 수동 재시작"]
    D --> E["Epoch 3–5 완료"]
```

| 검증 항목 | 결과 |
|---|---|
| 재개 시점 | Epoch 3 |
| Checkpoint 무결성 | SHA256 일치 |
| 최종 결과 | 5/5 Epoch 완료 |
| 복구 방식 | 수동 재시작 |

원본 기록: [G1 실측 보고서](../g1-performance-recovery-2026-11-25.md#4-장애-실험-b--학습-프로세스-kill--s3-checkpoint--resume).

### 4.2 Pod 장애 (G2)

학습 중인 Pod를 삭제하였다. Job Controller가 대체 Pod를 생성하고 학습 코드가 S3 Checkpoint를 읽어 자동으로 이어 학습하였다.

```mermaid
flowchart LR
    A["Epoch 1–4"] --> B["Pod 삭제"]
    B --> C["대체 Pod 생성 및 배치"]
    C --> D["S3 복원"]
    D --> E["Epoch 5–10 완료"]
```

| 검증 항목 | 결과 |
|---|---|
| 재개 시점 | Epoch 5 |
| 최종 결과 | 10/10 Epoch 완료, Job Complete |
| 장애 주입 이후 수동 복구 | 없음 |

증거: G2 E04, run ID `e04-pod-loss-20261201074543`, 원본 `artifacts/g2/e04-pod-loss/`.

### 4.3 Node 장애 (G2)

학습 중인 GPU EC2를 종료하였다. 대체 Pod가 기존 정상 GPU Worker에 배치되어 S3 Checkpoint부터 학습을 재개하였다. 별도로 ASG가 손실 EC2를 교체하여 GPU 자원을 복원하였다.

```mermaid
flowchart LR
    A["GPU EC2 종료"] --> B["대체 Pod / 정상 Worker"]
    B --> C["S3 복원 / Epoch 7–10 완료"]
    A --> D["ASG EC2 교체"]
    D --> E["GPU Worker 2대 복원"]
```

| 검증 항목 | 결과 |
|---|---|
| 재개 시점 | Epoch 7 |
| 최종 결과 | 10/10 Epoch 완료, Job Complete |
| GPU 자원 | GPU Worker 2대 복원 |
| 장애 주입 이후 수동 복구 | 없음 |

학습 재개와 인프라 교체는 독립적인 복구 과정이다. 이번 실험에서는 신규 EC2 생성을 기다리지 않고 기존 정상 Worker에서 학습을 완료하였다.

증거: G2 E05, run ID `e05-node-loss-20261201075325`, 원본 `artifacts/g2/e05-node-loss/`.

## 5. 종합 결과

| 장애 계층 | 장애 주입 | 학습 재개 | 최종 결과 | 복구 방식 |
|---|---|---|---|---|
| Process | SIGKILL | Epoch 3 | 5/5 완료 | 수동 재시작 |
| Pod | Pod 삭제 | Epoch 5 | 10/10 완료 | 자동 |
| Node | EC2 종료 | Epoch 7 | 10/10 완료 | 자동 |

G2 원본 증거는 S3 `evidence/g2/20261201/`에 보존되어 있다. 정확한 장애 발생부터 학습 재개까지의 시간은 원본 로그 대조 후 추가한다.

## 6. 결론

S3 Checkpoint를 통해 학습 상태를 컴퓨팅 자원과 분리하고, EKS Job 및 학습 재개 로직으로 Pod와 Node 장애 이후 별도의 수동 복구 없이 학습을 완료하였다. ASG를 통한 GPU 인프라 복원도 확인하였다.

마지막 정상 Checkpoint 이후 진행된 학습은 유실될 수 있다. 전체 GPU Node 동시 손실, AZ 전체 장애, 업로드 도중 Checkpoint 일관성은 검증 범위에 포함하지 않았다.

**공개 실험 증거:** [클러스터 실험](evidence/02-cluster/) · [단일 서버 프로세스 복구](evidence/02-process-recovery/).
