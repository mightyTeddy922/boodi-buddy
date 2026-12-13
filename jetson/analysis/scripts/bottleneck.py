"""비공개 원본이나 GPU 없이 공개 CSV에서 단계별 결과를 다시 산출한다."""
import argparse
import csv
from pathlib import Path
from statistics import correlation, linear_regression, mean, median

from common import BASE, read, stats, write
from kernel_profile import summarize as kernel_summary

ROOT = BASE / "bottleneck"
STAGES = ["vision_ms", "first_ms", "guard_ms", "ble_ms", "state_ms", "second_ms"]


def rows(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def values(batch, key):
    return [float(r[key] or 0) for r in batch]


def timings(batch, stages, total):
    result = {k: stats(values(batch, k)) for k in [*stages, total]}
    result["n"] = len(batch)
    result["shares_pct"] = {k: round(sum(values(batch, k)) * 100 / sum(values(batch, total)), 2)
                            for k in stages}
    return result


def replay(batch):
    parsed = []
    for r in batch:
        if r["origin"] != "replay":
            raise ValueError("cannot pool physical events")
        residual = float(r["runtime_ms"]) - sum(float(r[k] or 0) for k in STAGES)
        if residual < -0.01 or int(r["confirmed"] or 0) > int(r["commands"] or 0):
            raise ValueError("overlapping spans or bad virtual ACK count")
        parsed.append(dict(r, other_ms=residual))
    result = timings(parsed, STAGES + ["other_ms"], "runtime_ms")
    result.update(virtual_acks=int(sum(values(batch, "confirmed"))), feeds=sum(r["action"] == "feed" for r in batch),
                  reports=sum(r["report"] == "llm" for r in batch),
                  first_event_ms=round(float(batch[0]["runtime_ms"]), 3),
                  remaining_mean_ms=round(mean(values(batch[1:], "runtime_ms")), 3))
    return result


def fusion(batch):
    frames = {r["frame"] for r in batch}
    cells = {}
    for temp in ("24", "31"):
        for mode in ("camera", "fusion"):
            group = [r for r in batch if r["input"] == mode and r["degrees"] == temp]
            if len(group) != len(frames) or {r["frame"] for r in group} != frames:
                raise ValueError("incomplete or duplicated pair")
            cells[mode + "_" + temp] = dict(n=len(group), exact=sum(r["exact"] == "True" for r in group),
                                             errors=sum(bool(r["error"]) for r in group))
    if len(batch) != 4 * len(frames):
        raise ValueError("unexpected condition")
    for frame in frames:
        subset = [r for r in batch if r["frame"] == frame]
        if len({r["input_hash"] for r in subset}) != 3 or len({
                (r["input_hash"], r["raw_call"]) for r in subset if r["input"] == "camera"}) != 1:
            raise ValueError("invalid blinding")
    return cells


def llm(batch):
    result = timings(batch, ["prompt_ms", "decode_ms"], "ms")
    x, y = values(batch, "tokens"), values(batch, "decode_ms")
    result.update(tokens=stats(x), tokens_s=stats(values(batch, "tokens_s")),
                  ms_per_extra_token=round(linear_regression(x, y).slope, 3),
                  r_squared=round(correlation(x, y)**2, 4))
    return result


def roof(rates, conv):
    bw, peak = (median(float(r["rate"]) for r in rates if r["metric"] == m)
                for m in ("copy_GB_s", "gemm_GFLOP_s"))
    ridge = peak / bw
    sensitivity = {}
    for factor in (.5, 1., 2.):
        low = [r for r in conv if float(r["flops_per_byte"]) / factor < ridge]
        sensitivity[str(factor)] = dict(below_ridge=len(low), all_layers_pct=round(sum(values(low, "share_pct")), 3))
    return dict(copy_gb_s=bw, gemm_gflops=peak, ridge=round(ridge, 4), convolutions=len(conv),
                all_layers_pct=round(sum(values(conv, "share_pct")), 3),
                above_curve=sum(float(r["nominal_gflops"]) > min(peak, bw*float(r["flops_per_byte"])) for r in conv),
                bytes_multiplier=sensitivity)


def aggregate(root):
    frames = rows(root / "frames/frames.csv")
    events = rows(root / "replay/events.csv")
    timing = rows(root / "timing.csv")
    engine = root / "engine"
    stages = ["read_ms", "pre_ms", "infer_ms", "post_ms", "other_ms"]
    summary = {
        "frames": timings(frames, stages, "total_ms"),
        "trials_ms": [stats(float(r["total_ms"]) for r in frames if int(r["trial"]) == i) for i in (1, 2, 3)],
        "fusion": fusion(rows(root / "fusion/pairs.csv")),
        "replay": {kind: replay([r for r in events if r["case"] == kind]) for kind in ("hit", "miss")},
        "replay_resources": read(root / "replay/resources.json"),
        "llm": {kind: llm([r for r in timing if (r["outcome"] == "first") == (kind == "first")])
                for kind in ("first", "report")},
        "roofline": roof(rows(root / "engine/ceilings.csv"), rows(root / "engine/conv.csv")),
    }
    # 이전 측정 묶음에는 Nsight 자료가 없다. 일부만 남은 계측은 허용하지 않는다.
    if any((engine / name).exists() for name in ("kernels.csv", "launches.csv", "coverage.json")):
        summary["kernel_profile"] = kernel_summary(
            rows(engine / "kernels.csv"), rows(engine / "launches.csv"), read(engine / "coverage.json")
        )
    partial = engine / "partial"
    if partial.exists():
        summary["interrupted_profile"] = kernel_summary(
            rows(engine / "kernels.csv"), rows(partial / "launches.csv"), read(partial / "coverage.json")
        )
    if (engine / "recheck.csv").exists():
        times = values(rows(engine / "recheck.csv"), "compute_ms")
        summary["recheck_ms"] = dict(n=len(times), **stats(times))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=ROOT)
    args = parser.parse_args()
    write(args.root / "summary.json", aggregate(args.root))
