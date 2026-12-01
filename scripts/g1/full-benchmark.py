#!/usr/bin/env python3
"""Single-host G1 benchmark; no infrastructure mutations."""
import argparse
import csv
import json
import os
import random
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUCKET = "shared-gpu-cluster-351889159717-ap-northeast-2-an"
REGION = "ap-northeast-2"
CASES = [(b, 2) for b in (8,16,32,64,128,256)] + [(32,w) for w in (0,1,4,8)]
METRICS = ("gpu_util_percent","gpu_memory_used_mib","gpu_temp_c","gpu_power_w","cpu_busy_percent","host_memory_used_mib")

def command(args, **kw):
    return subprocess.run(args, check=True, **kw)

def write_csv(path, rows):
    if rows:
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
            w.writeheader()
            w.writerows(rows)

def summarize(rows, out):
    groups = []
    for b,w in CASES:
        all_rows = [r for r in rows if r["batch"] == b and r["workers"] == w]
        good = [r for r in all_rows if r["status"] == "exact"]
        g = dict(batch=b, workers=w, attempts=len(all_rows), exact=len(good),
                 fallback=sum(r["status"] == "fallback" for r in all_rows),
                 failed=sum(r["status"] == "failed" for r in all_rows),
                 unverified=sum(r["status"] == "unverified" for r in all_rows))
        for k in ("wall_seconds","images_per_second",*(m+s for m in METRICS for s in ("_mean","_max"))):
            v = [r[k] for r in good if isinstance(r.get(k),(int,float))]
            if v:
                g[k+"_mean"] = round(statistics.mean(v),3)
                g[k+"_min"] = round(min(v),3)
                g[k+"_max"] = round(max(v),3)
                g[k+"_sd"] = round(statistics.stdev(v),3) if len(v)>1 else None
        groups.append(g)
    write_csv(out/"aggregate.csv", groups)
    (out/"aggregate.json").write_text(json.dumps(groups,indent=2))
    lines = ["# G1 batch and worker benchmark", "", "Only exact completed runs enter performance averages. Sampled VRAM is not an instantaneous allocator peak.", "",
             "| Batch | Workers | Exact/attempts | Fallback | Failed | Unverified | Wall mean (s) | Wall SD (s) | GPU mean (%) | VRAM sampled max (MiB) |",
             "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for g in groups:
        lines.append("| "+" | ".join(str(x) for x in [g["batch"],g["workers"],f'{g["exact"]}/{g["attempts"]}',g["fallback"],g["failed"],g["unverified"],g.get("wall_seconds_mean","—"),g.get("wall_seconds_sd","—"),g.get("gpu_util_percent_mean_mean","—"),g.get("gpu_memory_used_mib_max_max","—")])+" |")
    (out/"report.md").write_text("\n".join(lines)+"\n")
    # Dependency-free SVG charts; failures have no performance bar.
    for key, title in [("wall_seconds_mean","Mean wall time (s)"),("gpu_memory_used_mib_max_max","Maximum sampled VRAM (MiB)"),("gpu_util_percent_mean_mean","Mean GPU utilization (%)")]:
        scale=max([g.get(key,0) for g in groups]+[1])
        svg=['<svg xmlns="http://www.w3.org/2000/svg" width="800" height="390" viewBox="0 0 800 390"><rect width="800" height="390" fill="white"/>',f'<text x="20" y="25" font-size="18">{title}</text>']
        for i,g in enumerate(groups):
            y=45+i*33
            v=g.get(key)
            svg.append(f'<text x="12" y="{y+17}" font-size="13">B{g["batch"]} W{g["workers"]}</text>')
            if v is not None:
                width=560*v/scale
                svg.append(f'<rect x="125" y="{y}" width="{width}" height="22" fill="#3974a5"/><text x="{130+width}" y="{y+16}" font-size="12">{v:.2f}</text>')
            else:
                svg.append(f'<text x="125" y="{y+16}" font-size="12">No exact result</text>')
        (out/(key+".svg")).write_text("".join(svg)+"</svg>")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--session", required=True)
    p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--dry-run",action="store_true")
    a=p.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+",a.session) or not 1<=a.repeats<=3:
        p.error("invalid session or repeats")
    plan=[]
    for rep in range(1,a.repeats+1):
        cases=CASES.copy()
        if rep>1:
            random.Random(42+rep).shuffle(cases)
        plan.extend((rep,b,w) for b,w in cases)
    print(json.dumps(plan),flush=True)
    if a.dry_run:
        return
    out=ROOT/"artifacts/g1-full"/a.session
    out.mkdir(parents=True,exist_ok=False)
    (out/"plan.json").write_text(json.dumps(plan))
    dataset=ROOT/"datasets/coco2017-perf-5k"
    runner=ROOT/"scripts/run-yolo-benchmark.py"
    monitor=ROOT/"scripts/g1/collect-host-metrics.py"
    dest=f"s3://{BUCKET}/results/g1-full/{a.session}/"
    def backup():
        command(["aws","s3","sync",str(out),dest,"--region",REGION,"--no-progress"],timeout=300)
    rows=[]
    for i,(rep,b,w) in enumerate(plan,1):
        print(f"[{i}/{len(plan)}] repeat={rep} batch={b} workers={w}",flush=True)
        case=out/f"r{rep}-b{b}-w{w}"
        case.mkdir()
        metrics=case/"host-metrics.csv"
        m=subprocess.Popen([sys.executable,str(monitor),"--output",str(metrics),"--interval","1"])
        rc=1
        try:
            deadline=time.monotonic()+20
            while not(metrics.exists() and len(metrics.read_text().splitlines())>=2):
                if m.poll() is not None or time.monotonic()>deadline:
                    raise RuntimeError("telemetry startup failed")
                time.sleep(.2)
            # Dedicated process group permits cleanup of training children on timeout.
            proc=subprocess.Popen([sys.executable,str(runner),"--dataset",str(dataset),"--batch",str(b),"--workers",str(w),"--epochs","3","--output",str(case)],cwd=ROOT,start_new_session=True)
            try:
                rc=proc.wait(timeout=600)
            except subprocess.TimeoutExpired:
                import signal
                os.killpg(proc.pid,signal.SIGKILL)
                proc.wait()
                rc=124
        finally:
            if m.poll() is None:
                m.terminate()
            m.wait(timeout=30)
        run=case/"baseline-01"
        log=(run/"training.log").read_text(errors="replace") if (run/"training.log").exists() else ""
        summary=json.loads((run/"summary.json").read_text()) if (run/"summary.json").exists() else {}
        # Actual step count is independent of the requested batch in args.yaml.
        steps=[int(x) for x in re.findall(r"\b\d+/3\s+[\d.]+G[^\r\n]*?(\d+)/\1\b",log)]
        expected=(5000+b-1)//b
        oom=bool(re.search(r"out of memory|CUDA error|OOM",log,re.I))
        csvpath=run/"train/results.csv"
        epochs=list(csv.DictReader(csvpath.open())) if csvpath.exists() else []
        effective=sorted(set(steps))
        status="failed" if rc or len(epochs)!=3 else ("fallback" if oom or any(s!=expected for s in steps) else ("exact" if steps and m.returncode==0 else "unverified"))
        row=dict(repeat=rep,batch=b,workers=w,status=status,exit_code=rc,oom_or_cuda_error=oom,observed_steps=str(effective),epochs_completed=len(epochs),wall_seconds=summary.get("wall_seconds"),images_per_second=summary.get("end_to_end_train_images_per_second"),telemetry_exit=m.returncode)
        samples=list(csv.DictReader(metrics.open())) if metrics.exists() else []
        row["samples"]=len(samples)
        for k in METRICS:
            vals=[]
            for s in samples:
                try: vals.append(float(s[k]))
                except (ValueError,TypeError,KeyError): pass
            if vals:
                row[k+"_mean"]=round(statistics.mean(vals),3)
                row[k+"_max"]=max(vals)
        for key in ("metrics/mAP50(B)","metrics/mAP50-95(B)"):
            if epochs:
                row[key]=epochs[-1].get(key)
        rows.append(row)
        write_csv(out/"runs.csv",rows)
        summarize(rows,out)
        print(f"[RESULT] {status} {row['wall_seconds']}s; steps={effective}",flush=True)
        backup()
        if m.returncode or (status=="failed" and not oom):
            raise RuntimeError("Unexpected failure; partial evidence uploaded")
    (out/"complete.json").write_text(json.dumps(dict(attempts=len(rows),planned=len(plan),finished_utc=datetime.now(timezone.utc).isoformat())))
    backup()
    command(["aws","s3","ls",dest,"--recursive","--summarize","--region",REGION])
    print("COMPLETE",dest,flush=True)

if __name__=="__main__":
    main()
