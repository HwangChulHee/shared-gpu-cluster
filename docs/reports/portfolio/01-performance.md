# GPU 학습 성능 측정 및 최적화

> 실측일: 2026-12-01 · 초안

## 1. 시스템 아키텍처

```mermaid
flowchart TB
    Local["Local WSL<br/>Terraform · AWS CLI"]
    subgraph AWS["AWS · ap-northeast-2"]
        subgraph VPC["VPC · 10.43.0.0/16"]
            IGW["Internet Gateway"]
            subgraph PUB["Public Subnet · 10.43.1.0/24 · AZ 2a"]
                subgraph EC2["EC2 g6.xlarge · NVIDIA L4"]
                    Train["YOLO11n · PyTorch · CUDA"]
                    Monitor["Metrics Collector<br/>GPU / CPU / RAM"]
                    Disk[("EBS gp3 · 100 GiB")]
                    Train --- Disk
                    Monitor -. "1초 간격 측정" .-> Train
                end
            end
            IGW --- EC2
        end
        S3[("Amazon S3<br/>Dataset / Results / Metrics")]
    end
    Local -. "Terraform 생성·삭제" .-> EC2
    S3 -->|"데이터셋 다운로드"| Train
    EC2 -->|"실험 결과 백업"| S3
    S3 -->|"결과 다운로드"| Local
```

Terraform을 통해 단일 GPU 서버를 구축하고 학습 실행, 자원 사용량 측정 및 결과 저장을 자동화하였다. EC2는 Public Subnet에 배치하되 외부 인바운드는 허용하지 않았으며, 기존 IAM Instance Profile로 S3에 접근하였다.

## 2. 실험 목적 및 환경

Batch Size와 DataLoader Workers에 따른 GPU 학습 성능 및 시스템 자원 사용량을 비교하여 효율적인 운영 설정을 선정한다.

| 항목 | 구성 |
|---|---|
| 인스턴스 | AWS EC2 g6.xlarge |
| GPU | NVIDIA L4 24GB |
| CPU | 4 vCPU |
| RAM | 16 GiB |
| OS | Ubuntu 24.04 LTS |
| 스토리지 | EBS gp3 100 GiB |
| PyTorch | 2.9.1+cu126 |
| Ultralytics | 8.4.211 |
| 모델 | YOLO11n |
| 데이터셋 | COCO Train 5,000 / Validation 500 |
| Epoch | 3 |
| 반복 측정 | 조건별 3회 |
| 전체 실험 | 30회 (요청 설정 완료 27회, Batch 축소 3회) |
| 지표 수집 | 1초 간격 설정 |

Batch 실험은 Workers 2, Workers 실험은 Batch 32로 고정하였다. 두 실험에 공통인 Batch 32 / Workers 2 결과는 재사용하였다. 첫 반복은 순차 실행하고 이후 반복은 순서를 변경하였다.

## 3. Batch Size 최적화

DataLoader Workers를 2로 고정하고 Batch Size에 따른 학습 성능 및 GPU 메모리 사용량을 측정하였다.

### 실험 결과

| Batch | 평균 완료 시간 | 평균 GPU 사용률 | 최대 관측 VRAM |
|---:|---:|---:|---:|
| 8 | 169.00초 | 31.09% | 2.23 GiB |
| 16 | 129.54초 | 45.80% | 3.62 GiB |
| **32** | **116.14초** | **56.74%** | **6.57 GiB** |
| 64 | 119.37초 | 58.58% | 12.46 GiB |
| 128 | 114.51초 | 64.18% | 19.08 GiB |
| 256 | OOM 발생 | — | — |

### 결과 분석

- Batch 8에서 32까지 증가시키면서 학습 시간이 31.3% 단축되었다.
- Batch 32 이후에는 학습 시간 개선이 제한적인 반면 GPU 메모리 사용량은 지속적으로 증가하였다.
- Batch 128은 Batch 32 대비 학습 시간이 약 1.4% 단축되었으나 GPU 메모리를 약 2.9배 사용하였다.
- Batch 256에서는 세 번 모두 CUDA OOM 또는 메모리 관련 오류에 따른 Batch 축소가 발생하여 정상 성능 비교에서 제외하였다.

**성능과 GPU 메모리 효율을 고려하여 Batch 32를 선정하였다.**

## 4. DataLoader Workers 최적화

Batch Size를 32로 고정하고 Workers 수에 따른 학습 성능 및 시스템 자원 사용량을 측정하였다.

### 실험 결과

| Workers | 평균 완료 시간 | 평균 GPU 사용률 | 평균 CPU 사용률 | 평균 RAM |
|---:|---:|---:|---:|---:|
| 0 | 207.82초 | 30.50% | 26.83% | 4.02 GiB |
| 1 | 144.09초 | 44.05% | 43.55% | 4.69 GiB |
| **2** | **116.14초** | **56.74%** | **61.09%** | **5.33 GiB** |
| 4 | 116.91초 | 55.51% | 60.53% | 6.41 GiB |
| 8 | 117.04초 | 55.18% | 60.40% | 6.42 GiB |

### 결과 분석

- Workers 0에서 2까지 증가시키면서 학습 시간이 약 44.1% 단축되었다.
- CPU 및 GPU 사용률이 함께 증가하였다. 이는 데이터 로딩 병렬화에 따른 성능 개선과 일치하는 관측 결과이다.
- Workers 4 이상에서는 추가적인 성능 개선 없이 시스템 메모리 사용량이 증가하였다.

**학습 성능과 시스템 자원 효율을 고려하여 Workers 2를 선정하였다.**

## 5. 최종 운영 설정

| 항목 | 선정 결과 |
|---|---:|
| **Batch Size** | **32** |
| **DataLoader Workers** | **2** |
| 평균 학습 완료 시간 | 116.14초 |
| 초당 이미지 처리량 | 129.15 img/s |
| 평균 GPU 사용률 | 56.74% |
| 최대 관측 VRAM | 6.57 GiB |
| 평균 CPU 사용률 | 61.09% |
| 평균 RAM 사용량 | 5.33 GiB |

학습 처리 성능과 시스템 자원 효율을 종합적으로 고려하여 Batch 32, Workers 2를 해당 GPU 학습 환경의 운영 기본값으로 선정하였다.

완료 시간은 모델 초기화, 학습, 검증 및 로컬 체크포인트 저장을 포함하며 데이터셋·모델 사전 다운로드 및 S3 업로드는 제외한다. 처리량은 학습 이미지 15,000장 기준의 전체 실행 시간 대비 처리량이다. GPU 및 CPU 사용률과 RAM은 실행별 표본 평균의 평균이며, VRAM은 세 반복에서 관측된 최대값이다. 본 결과는 해당 단일 GPU와 워크로드에 한정되며 전체 Batch·Workers 조합의 교차 검증이나 통계적 유의성 검정은 수행하지 않았다.

---

**실험 코드 및 증거**

- [Terraform 구성](../../../infra/g1-full/main.tf)
- [실험 실행 및 수집 코드](../../../scripts/g1/full-benchmark.py)
- [실험 자동화 실행 코드](../../../scripts/g1/launch-full-from-wsl.sh)
- 원본 실측 세션: 2026-12-01 08:44:50 UTC 시작. S3 및 로컬에 보존된 `aggregate.csv`, `runs.csv`, `report.md`, `complete.json`, 조건별 학습 로그와 `host-metrics.csv`에 근거함. 원본은 공개 저장소에 업로드하지 않았다.
