"""Shared paths, statistics and Jetson telemetry. Read game data only."""

import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from contextlib import contextmanager

BASE = Path(__file__).resolve().parents[1]
DEFAULT_TEAM = (
    BASE.parents[1] if (BASE.parents[1] / "llm/runtime.py").is_file() else BASE.parent / "boodi-buddy-team"
)
TEAM = Path(os.environ.get("BOODI_TEAM", DEFAULT_TEAM)).resolve()
sys.path.insert(0, str(TEAM))
OUT = BASE / "results"


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def write(p, data):
    Path(p).write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8"
    )


def signature(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def table(p, rows):
    if not rows:
        return
    with Path(p).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f, lineterminator="\n", fieldnames=list(dict.fromkeys(k for r in rows for k in r))
        )
        writer.writeheader()
        writer.writerows(rows)


def stats(numbers):
    a = sorted(x for x in numbers if isinstance(x, (int, float)) and math.isfinite(x))
    if not a:
        return {}
    return {
        k: round(v, 3)
        for k, v in dict(
            mean=statistics.mean(a),
            p50=statistics.median(a),
            p95=a[math.ceil(len(a) * 0.95) - 1],
            max=a[-1],
        ).items()
    }


def pct(n, total):
    return round(n * 100 / total, 3) if total else None


def capture(*cmd):
    try:
        return subprocess.check_output(cmd, stderr=subprocess.DEVNULL, text=True, timeout=5).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def start(kind, label):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,81}", label):
        raise ValueError("라벨에는 영문, 숫자, 점, 하이픈, 밑줄만 사용하세요.")
    d = OUT / kind / (time.strftime("%Y%m%d-%H%M%S") + "-" + label + "-" + str(time.time_ns() % 1000000))
    d.mkdir(parents=True, mode=0o700)
    board = Path("/proc/device-tree/model")
    write(
        d / "environment.json",
        {
            "label": label,
            "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "board": board.read_bytes().decode().strip("\x00") if board.exists() else None,
            "revision": capture("git", "-C", str(TEAM), "rev-parse", "HEAD"),
            "mode": capture("nvpmodel", "-q"),
            "kernel": os.uname().release,
            "l4t": capture("head", "-1", "/etc/nv_tegra_release"),
        },
    )
    print(d, flush=True)
    return d


def parse_tegrastats(line):
    patterns = {
        "ram_mb": r"\bRAM (\d+)/",
        "swap_mb": r"\bSWAP (\d+)/",
        "gpu_pct": r"GR3D_FREQ (\d+)%",
        "gpu_c": r"gpu@([\d.]+)C",
        "board_mw": r"\b(?:VDD_IN|POM_5V_IN) (\d+)(?:mW)?/",
    }
    return {k: float(m[1]) for k, exp in patterns.items() if (m := re.search(exp, line))}


@contextmanager
def telemetry(directory, interval=200):
    rows = []
    p = None
    begin = time.monotonic()
    if shutil.which("tegrastats"):
        p = subprocess.Popen(
            ["tegrastats", "--interval", str(interval)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )

        def sample():
            for line in p.stdout:
                values = parse_tegrastats(line)
                if values:
                    rows.append(dict(elapsed_s=round(time.monotonic() - begin, 4), **values))

        thread = threading.Thread(target=sample, daemon=True)
        thread.start()
    try:
        yield rows
    finally:
        elapsed = time.monotonic() - begin
        if p:
            p.terminate()
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            thread.join(timeout=2)
            p.stdout.close()
        table(directory / "telemetry.csv", rows)
        result = {
            k: stats(r.get(k) for r in rows) for k in ("ram_mb", "swap_mb", "gpu_pct", "gpu_c", "board_mw")
        }
        result.update(samples=len(rows), interval_ms=interval, elapsed_s=round(elapsed, 3))
        write(directory / "resources.json", result)


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("--seconds", type=int, default=30)
    opt = p.parse_args()
    if opt.seconds < 1:
        p.error("최소 1초")
    dest = start("resources", opt.label)
    with telemetry(dest):
        time.sleep(opt.seconds)
    print(read(dest / "resources.json"))
