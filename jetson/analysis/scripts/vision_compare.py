"""Select a YOLO26n deployment from a complete, reproducible batch of four trials."""

import argparse
import csv
import math
from pathlib import Path
from typing import Final

from common import read, stats, table, write
from compare import frontier

PRECISIONS: Final = ("PT", "FP32", "FP16", "INT8")
FOODS: Final = ("banana", "apple", "orange", "broccoli", "carrot")
TOLERANCE: Final = 0.005


def choose(samples: list[dict]) -> tuple[str, list[dict]]:
    if len(samples) != 4 or {s["precision"] for s in samples} != set(PRECISIONS):
        raise ValueError("네 가지 실행 구성이 한 번씩 필요합니다.")
    for sample in samples:
        if not 0 <= sample["map50_95"] <= 1 or not 0 < sample["image_ms_p95"] < math.inf:
            raise ValueError("유효하지 않은 mAP 또는 지연 시간")
    best = max(s["map50_95"] for s in samples)
    decisions = [
        dict(
            precision=s["precision"],
            map50_95=s["map50_95"],
            image_ms_p95=s["image_ms_p95"],
            pareto=on_front,
            eligible=s["map50_95"] >= best - TOLERANCE,
        )
        for s, on_front in zip(samples, frontier(samples, "image_ms_p95", "map50_95"))
    ]
    winner = min(
        (s for s in decisions if s["eligible"] and s["pareto"]),
        key=lambda s: (s["image_ms_p95"], -s["map50_95"], s["precision"]),
    )
    for s in decisions:
        s["selected"] = s is winner
    return winner["precision"], decisions


def compare_run(root: Path) -> str:
    config = read(root / "config.json")
    inputs = config["inputs"]
    build = config["builds"]
    if (
        len(set(inputs["calib"])) != 100
        or len(set(inputs["evaluation"])) != 210
        or set(inputs["calib"]).intersection(inputs["evaluation"])
    ):
        raise ValueError("보정과 평가 집합을 확인하세요.")
    if (
        config["tf32_override"] != "0"
        or config["torch_tf32"]
        or config["imgsz"] != 640
        or config["batch"] != 1
        or config["rect"]
        or config["trials"] != 3
        or config["n"] != 200
        or config["warmup"] != 100
    ):
        raise ValueError("벤치마크 조건이 다릅니다.")
    if (
        set(build) != set(PRECISIONS[1:])
        or len({b["onnx_sha256"] for b in build.values()}) != 1
        or any(b["tf32"] for b in build.values())
        or build["INT8"]["calibration_images"] != 100
        or not build["INT8"]["calibration_sha256"]
    ):
        raise ValueError("동일 ONNX와 보정한 INT8 엔진이 필요합니다.")
    runs, trial_rows, classes = [], [], []
    for k in PRECISIONS:
        folder = root / k
        row = read(folder / "summary.json")
        expected = inputs["model_sha256"] if k == "PT" else build[k]["engine_sha256"]
        if row["precision"] != k or row["n_images"] != 210 or row["sha256"] != expected:
            raise ValueError("검출 결과와 엔진 해시가 일치하지 않습니다.")
        with (folder / "images.csv").open(encoding="utf-8-sig") as f:
            times = list(csv.DictReader(f))
        for trial in (1, 2, 3):
            group = [v for v in times if int(v["trial"]) == trial]
            if len(group) != 200 or len(times) != 600:
                raise ValueError("반복별 200회 계측 확인 필요")
            trial_rows.append(dict(precision=k, trial=trial, **stats(float(x["image_ms"]) for x in group)))
        if stats(float(x["image_ms"]) for x in times)["p95"] != row["image_ms_p95"]:
            raise ValueError("p95 불일치")
        classes.append(dict(precision=k, **{food: row["AP50_" + food] for food in FOODS}))
        runs.append(row)
    winner, decisions = choose(runs)
    table(root / "decision.csv", decisions)
    table(root / "trials.csv", trial_rows)
    table(root / "classes.csv", classes)
    write(
        root / "selection.json",
        dict(
            selected=winner,
            tolerance=TOLERANCE,
            metric="map50_95",
            latency="image_ms_p95",
            sha256=next(s["sha256"] for s in runs if s["precision"] == winner),
        ),
    )
    return winner


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    print(compare_run(parser.parse_args().root))
