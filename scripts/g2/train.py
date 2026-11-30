"""G2 training entrypoint. Each unique run ID owns its S3 prefix."""
import os
import re
import hashlib
import tarfile
import json
import subprocess
import sys
import time
from pathlib import Path


def config():
    run = os.environ["RUN_ID"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", run):
        raise ValueError("Invalid RUN_ID")
    batch = int(os.environ.get("BATCH_SIZE", "32"))
    epochs = int(os.environ.get("EPOCHS", "3"))
    if batch < 1 or epochs < 1:
        raise ValueError("batch and epochs must be positive")
    return run, batch, epochs


def main():
    run, batch, epochs = config()
    if "--dry-run" in sys.argv:
        print(json.dumps({"run": run, "batch": batch, "epochs": epochs}))
        return

    import boto3
    import torch
    from ultralytics import YOLO
    from botocore.exceptions import ClientError

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable")
    bucket = os.environ["DATA_BUCKET"]
    s3 = boto3.client("s3")
    prefix = f"results/g2/{run}/"
    root = Path("/workspace")
    root.mkdir(exist_ok=True)
    archive = root / "dataset.tar.gz"
    dataset = root / "coco2017-perf-5k"
    output = root / "training"
    output.mkdir(exist_ok=True)
    weights = output / "weights"
    weights.mkdir(exist_ok=True)
    checkpoint = weights / "last.pt"
    marker = prefix + "completed.json"

    def exists(key):
        try:
            s3.head_object(Bucket=bucket, Key=key)
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
                return False
            raise

    if exists(marker):
        print("Already completed; use a unique RUN_ID for new experiments")
        return

    s3.download_file(bucket, "datasets/coco2017-perf-5k.tar.gz", str(archive))
    with archive.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != "6c354ad5753fbc91b7016ea51ed430bcef960eeda2a7175aac30998d89c54e39":
        raise RuntimeError("Dataset SHA256 mismatch")
    with tarfile.open(archive) as tar:
        tar.extractall(root, filter="data")
    archive.unlink()
    subprocess.run([sys.executable, "/app/validate-dataset.py", "--dataset", str(dataset), "--dry-run"], check=True)

    def upload(path, key):
        s3.upload_file(str(path), bucket, prefix + key)

    def save_epoch(trainer):
        # Called after Ultralytics saves an epoch checkpoint.
        path = Path(trainer.last)
        upload(path, "weights/last.pt")
        print(f"Checkpoint uploaded: epoch={trainer.epoch + 1}", flush=True)

    started = time.monotonic()
    resume = exists(prefix + "weights/last.pt")
    if resume:
        s3.download_file(bucket, prefix + "weights/last.pt", str(checkpoint))
        model = YOLO(str(checkpoint))
    else:
        model = YOLO("/app/yolo11n.pt")
    model.add_callback("on_model_save", save_epoch)
    if resume:
        model.train(resume=True, device=0)
    else:
        model.train(data=str(dataset / "data.yaml"), epochs=epochs, batch=batch,
                    workers=2, imgsz=640, seed=42, device=0, cache=False,
                    deterministic=True, save=True, val=True, plots=False,
                    project=str(root), name="training", exist_ok=True)

    for path in output.rglob("*"):
        if path.is_file() and path != checkpoint:
            upload(path, str(path.relative_to(output)))
    # Keep the resumable checkpoint uploaded by the callback, not stripped final weights.
    summary = {"run": run, "batch": batch, "epochs": epochs,
               "resumed": resume, "attempt_train_seconds": time.monotonic() - started}
    s3.put_object(Bucket=bucket, Key=marker, Body=json.dumps(summary).encode(),
                  ContentType="application/json")


if __name__ == "__main__":
    main()
