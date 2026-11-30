FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir torch==2.9.1 torchvision==0.24.1 --index-url https://download.pytorch.org/whl/cu126
RUN pip install --no-cache-dir ultralytics==8.4.211 boto3==1.40.70
WORKDIR /app
COPY scripts/g2/train.py /app/train.py
COPY scripts/run-yolo-benchmark.py /app/validate-dataset.py
RUN python -c "from ultralytics import YOLO; YOLO('yolo11n.pt')"
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "/app/train.py"]
