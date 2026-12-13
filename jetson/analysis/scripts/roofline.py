"""TensorRT layer diagnosis, optional Nsight Compute collection, numeric roofline."""

import argparse
import csv
import math
from pathlib import Path
import shutil
import subprocess
import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from common import read, write, table, stats, start, telemetry
from models import digest
from yolo import bare_engine, configure_tf32, tf32_mode


def compute(row, peak, bandwidth):
    f, r, w, t = (float(row[k]) for k in ("flops", "dram_read_bytes", "dram_write_bytes", "duration_us"))
    if (
        not all(math.isfinite(x) for x in (f, r, w, t, peak, bandwidth))
        or min(f, t, peak, bandwidth, r + w) <= 0
        or min(r, w) < 0
    ):
        raise ValueError("연산 수, DRAM 바이트, 시간과 상한을 확인하세요.")
    intensity = f / (r + w)
    perf = f / (t * 1e3)
    bound = min(peak, bandwidth * intensity)
    return dict(
        **row,
        ops_per_byte=intensity,
        gflops=perf,
        roof_gflops=bound,
        ridge=peak / bandwidth,
        efficiency_pct=100 * perf / bound,
        side="memory" if intensity < peak / bandwidth else "compute",
        check_units=perf > bound * 1.01,
    )


def chart(a):
    with a.csv.open(encoding="utf-8-sig") as f:
        data = [compute(x, a.peak_gflops, a.bandwidth_gbs) for x in csv.DictReader(f)]
    if not data:
        raise ValueError("헤더 아래에 실제 카운터 측정값을 입력하세요.")
    d = start("roofline", "counters")
    table(d / "kernels.csv", data)
    write(
        d / "limits.json", dict(peak_gflops=a.peak_gflops, bandwidth_gbs=a.bandwidth_gbs, source=a.source)
    )
    ridge = data[0]["ridge"]
    xs = [r["ops_per_byte"] for r in data] + [ridge]
    fig, ax = plt.subplots(figsize=(9, 5), layout="constrained")
    ax.loglog(
        [min(xs) / 2, ridge, max(xs) * 2],
        [min(xs) / 2 * a.bandwidth_gbs, a.peak_gflops, a.peak_gflops],
        color="#0d7564",
    )
    for i, r in enumerate(data, 1):
        point = r["ops_per_byte"], r["gflops"]
        ax.scatter(*point, color="#bc482a" if r["check_units"] else "#275bb2")
        ax.annotate(str(i), point, xytext=(5, 3), textcoords="offset points")
    ax.set(
        xlabel="Arithmetic intensity (FLOP / DRAM byte)",
        ylabel="GFLOP/s",
        title="Roofline   /   kernel numbers follow kernels.csv",
    )
    ax.grid(alpha=0.18, which="both")
    fig.savefig(d / "roofline.png", dpi=180)


def profile(a):
    d = start("roofline", a.engine.stem)
    configure_tf32(tf32_mode(a.engine))
    plan = d / "engine.plan"
    plan.write_bytes(bare_engine(a.engine))
    command = [
        shutil.which("trtexec") or "/usr/src/tensorrt/bin/trtexec",
        "--loadEngine=" + str(plan),
        "--noDataTransfers",
    ]
    write(d / "engine.json", dict(file=a.engine.name, sha256=digest(a.engine)))
    try:
        args = command + [
            "--warmUp=500",
            "--duration=3",
            "--iterations=200",
            "--separateProfileRun",
            "--dumpProfile",
            "--exportProfile=" + str(d / "profile.json"),
            "--exportTimes=" + str(d / "times.json"),
        ]
        with (d / "trtexec.log").open("w") as log, telemetry(d):
            if subprocess.run(args, stdout=log, stderr=subprocess.STDOUT).returncode:
                raise RuntimeError(f"trtexec 실행 실패. {d}/trtexec.log 확인")
        data = sorted([r for r in read(d / "profile.json") if "name" in r], key=lambda r: -r["averageMs"])
        if not data:
            raise ValueError("레이어별 시간 누락")
        table(d / "layers.csv", data)
        times = read(d / "times.json")
        ms = stats(r.get("computeMs") for r in times)
        if not ms:
            raise ValueError(f"computeMs 누락 {list(times[0])}")
        write(d / "gpu.json", dict(n=len(times), gpu_ms=ms))
        print("GPU ms", ms)
        top = data[:10][::-1]
        fig, ax = plt.subplots(figsize=(10, 5), layout="constrained")
        names = [f"{i}   {r['name'][:44]}" for i, r in zip(range(len(top), 0, -1), top)]
        ax.barh(names, [r["averageMs"] for r in top], color="#196f77")
        ax.set(title="TensorRT   /   slowest layers   /   " + a.engine.stem, xlabel="Average GPU time (ms)")
        fig.savefig(d / "layers.png", dpi=170)
        if a.ncu:
            ncu = shutil.which("ncu") or "/opt/nvidia/nsight-compute/2024.3.1/ncu"
            prefix = str(d / "kernels")
            opts = [
                ncu,
                "--target-processes",
                "all",
                "--section",
                "SpeedOfLight_RooflineChart",
                "--launch-skip",
                str(a.skip),
                "--launch-count",
                str(a.count),
                "--export",
                prefix,
            ]
            with (d / "ncu.log").open("w") as log:
                rc = subprocess.run(
                    opts + command + ["--warmUp=0", "--iterations=1", "--duration=0"],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                ).returncode
            if rc or not Path(prefix + ".ncu-rep").exists():
                raise RuntimeError(
                    "커널 수집 실패. ncu.log의 권한·지원 여부를 확인하세요. 레이어 결과는 보존됩니다."
                )
            with (d / "raw.csv").open("w") as f:
                subprocess.run(
                    [ncu, "--import", prefix + ".ncu-rep", "--page", "raw", "--csv"], stdout=f, check=True
                )
    finally:
        plan.unlink(missing_ok=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--engine", type=Path)
    mode.add_argument("--csv", type=Path)
    p.add_argument("--ncu", action="store_true")
    p.add_argument("--skip", type=int, default=0)
    p.add_argument("--count", type=int, default=3)
    p.add_argument("--peak-gflops", type=float)
    p.add_argument("--bandwidth-gbs", type=float)
    p.add_argument("--source", help="동일 정밀도·전력 모드의 상한 산출 근거")
    a = p.parse_args()
    if a.csv:
        if not (a.peak_gflops and a.bandwidth_gbs and a.source) or a.ncu:
            p.error("CSV 분석에는 --peak-gflops --bandwidth-gbs --source 필요")
        chart(a)
    else:
        if a.count < 1 or a.skip < 0:
            p.error("커널 범위 확인 필요")
        profile(a)
