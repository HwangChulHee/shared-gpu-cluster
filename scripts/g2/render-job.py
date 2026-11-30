"""Render only; never submit to a cluster."""
import argparse
from pathlib import Path
import re
from string import Template

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--run-id", required=True)
p.add_argument("--image", required=True)
p.add_argument("--bucket", required=True)
p.add_argument("--batch", type=int, default=32)
p.add_argument("--epochs", type=int, default=3)
a = p.parse_args()
if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,61}[a-z0-9]|[a-z0-9]", a.run_id):
    p.error("Invalid DNS label")
if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", a.bucket):
    p.error("Invalid bucket")
if not re.fullmatch(r"[A-Za-z0-9./:@_-]+", a.image) or min(a.batch, a.epochs) < 1:
    p.error("Invalid image or training parameters")
template = Path(__file__).resolve().parents[2] / "k8s/g2/yolo/job.yaml.tpl"
print(Template(template.read_text()).substitute(RUN_ID=a.run_id, IMAGE_URI=a.image,
      DATA_BUCKET=a.bucket, BATCH_SIZE=a.batch, EPOCHS=a.epochs))
