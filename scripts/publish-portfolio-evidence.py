#!/usr/bin/env python3
"""Prepare public evidence from local experiments and the earlier S3 recovery run.
Does not create AWS resources or publish credentials. Review before git push.
"""
import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "docs/reports/portfolio/evidence"
ACCOUNT = "351889159717"
BUCKET = "shared-gpu-cluster-" + ACCOUNT + "-ap-northeast-2-an"
ALLOWED = {".csv", ".json", ".yaml", ".yml", ".log", ".txt", ".md", ".svg"}
EXCLUDE = {"ec2-console.json", "automation.log", "bootstrap.log"}
SECRET = re.compile(r"(?i)\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----|authorization:\s*bearer\s+\S+|(?:aws_secret_access_key|aws_session_token|client-key-data|password)\s*[:=]\s*[\"']?[A-Za-z0-9/+_=.-]{8,}")
def copy_tree(src, dst):
    if not src.is_dir():
        raise RuntimeError(f"Missing source: {src}")
    records = []
    for f in sorted(src.rglob("*")):
        if not f.is_file() or f.is_symlink() or f.suffix.lower() not in ALLOWED or f.name in EXCLUDE:
            continue
        raw = f.read_bytes()
        text = raw.decode("utf-8")
        if SECRET.search(text):
            raise RuntimeError(f"Potential credential in {f}; review before publication")
        cleaned = text.replace(ACCOUNT, "REDACTED_ACCOUNT")
        # Keep private lab IP addresses, timing and measurement values intact.
        cleaned = re.sub(r'(?i)("(?:PublicIpAddress|public_ip)"\s*:\s*")[^"]+(")', r'\1REDACTED_PUBLIC_IP\2', cleaned)
        rel = f.relative_to(src)
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(cleaned.encode("utf-8"))
        records.append({"path": str(rel), "source_sha256": hashlib.sha256(raw).hexdigest(), "published_sha256": hashlib.sha256(target.read_bytes()).hexdigest(), "redacted": cleaned != text})
    if not records:
        raise RuntimeError(f"No evidence in {src}")
    (dst / "manifest.json").write_text(json.dumps(records, indent=2)+"\n")
    return len(records)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--performance", type=Path, default=ROOT/"artifacts/g1-full/g1-full-20261201T084450Z")
    p.add_argument("--cluster", type=Path, default=ROOT/"artifacts/g2")
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)/"evidence"
        recovery = Path(tmp)/"recovery"
        recovery.mkdir()
        subprocess.run(["aws","s3","sync",f"s3://{BUCKET}/results/g1-resume/g1-resume-20261125-a/evidence/",str(recovery),"--region","ap-northeast-2","--exclude","*","--include","*.json","--include","*.csv","--include","*.log","--include","*.yaml","--include","*.txt"],check=True)
        counts = {
            "01-performance": copy_tree(a.performance, stage/"01-performance"),
            "02-cluster": copy_tree(a.cluster, stage/"02-cluster"),
            "02-process-recovery": copy_tree(recovery, stage/"02-process-recovery"),
        }
        (stage/"README.md").write_text("# Experiment evidence\n\n"+ "\n".join(f"- [{k}]({k}/): {v} source files" for k,v in counts.items())+"\n\nPublic copies of experiment logs, metrics, Kubernetes events and configuration. Account identifiers redacted; infrastructure installation/console logs and binary model weights excluded. Per-directory manifest records source and published SHA256. Private lab IP addresses retained. Original measurements and timestamps preserved. Original archives remain in local/S3 storage.\n")
        if DEST.exists():
            raise RuntimeError(f"Destination exists: {DEST}; review before replacing")
        import shutil
        shutil.copytree(stage,DEST)
        reports = DEST.parent
        performance = reports/"01-performance.md"
        old = performance.read_text()
        old = old.replace("원본은 공개 저장소에 업로드하지 않았다.", "공개용 원본 데이터: [성능 실험 증거](evidence/01-performance/).")
        performance.write_text(old)
        reliability = reports/"02-reliability.md"
        old = reliability.read_text()
        marker = "\n\n**공개 실험 증거:** [클러스터 실험](evidence/02-cluster/) · [단일 서버 프로세스 복구](evidence/02-process-recovery/).\n"
        if marker.strip() not in old:
            reliability.write_text(old.rstrip()+marker)
        print(json.dumps(counts,indent=2))
        print(f"Prepared {DEST}; review, git add and commit separately.")
if __name__=="__main__":
    main()
