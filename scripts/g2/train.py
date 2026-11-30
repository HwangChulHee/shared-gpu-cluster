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
        # A prefix-constrained ListBucket policy may turn missing HeadObject
        # into 403. List the exact key prefix; never treat access denial as absence.
        page = s3.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1)
        return any(item["Key"] == key for item in page.get("Contents", []))

    if exists(marker):
        completed = json.loads(s3.get_object(Bucket=bucket, Key=marker)["Body"].read())
        if (completed["batch"], completed["epochs"]) != (batch, epochs):
            raise RuntimeError("RUN_ID already belongs to a different configuration")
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
        # Publish supporting artifacts first; the checkpoint is the commit point.
        for name in ("results.csv", "args.yaml", "weights/best.pt"):
            artifact = output / name
            if artifact.is_file():
                upload(artifact, name)
        upload(path, "weights/last.pt")
        print(f"Checkpoint uploaded: epoch={trainer.epoch + 1}", flush=True)

    started = time.monotonic()
    resume = exists(prefix + "weights/last.pt")
    if resume:
        s3.download_file(bucket, prefix + "weights/last.pt", str(checkpoint))
        # Only load checkpoints produced by this trusted lab.
        state = torch.load(str(checkpoint), map_location="cpu", weights_only=False)
        args = state.get("train_args", {})
        if (args.get("batch"), args.get("epochs")) != (batch, epochs):
            raise RuntimeError("Checkpoint configuration mismatch")
        saved_epoch = state.get("epoch")
        if not isinstance(saved_epoch, int) or not 0 <= saved_epoch < epochs:
            raise RuntimeError("Invalid checkpoint epoch")
        if saved_epoch + 1 == epochs:
            # Final epoch was committed by on_model_save, but finalization was interrupted.
            # Preserve the resumable weights and mark training complete only after
            # checking the committed supporting artifacts.
            for name in ("results.csv", "args.yaml", "weights/best.pt"):
                if not exists(prefix + name):
                    raise RuntimeError("Final checkpoint missing supporting artifact: " + name)
            s3.put_object(Bucket=bucket, Key=marker, Body=json.dumps({
                "run": run, "batch": batch, "epochs": epochs, "resumed": True,
                "recovered_final_epoch": True
            }).encode(), ContentType="application/json")
            return
        if state.get("optimizer") is None:
            raise RuntimeError("Checkpoint has no optimizer state")
        del state
        for name in ("results.csv", "args.yaml", "weights/best.pt"):
            if exists(prefix + name):
                s3.download_file(bucket, prefix + name, str(output / name))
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

    # Require all requested epochs, rather than silently accepting early stop.
    import csv
    with (output / "results.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) < epochs:
        raise RuntimeError("Training did not produce all requested epoch rows")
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
