"""Offline sanity check through the actual single-frame game detector. No game writes."""

import argparse
import collections
import gc
import os
from pathlib import Path

from common import read, table
from models import digest
from yolo import WORK, CONFIGS


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("--before", type=Path, help="기존 엔진 한 개만 별도 프로세스에서 확인")
    args = parser.parse_args()
    root = args.run
    os.environ.update(YOLO_CONFIG_DIR=str(WORK / "config"), YOLO_OFFLINE="true")
    if not args.before:
        os.environ["NVIDIA_TF32_OVERRIDE"] = read(root / "config.json")["tf32_override"]
    from jetson.yolo.vision import FoodVision
    from jetson.vision_result import FOOD_CLASSES
    import cv2
    import torch

    cv2.setNumThreads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    annotations = WORK / "food/eval/labels"
    files = sorted((WORK / "food/eval/images").glob("*.jpg"))
    if sorted(digest(p) for p in files) != read(root / "config.json")["inputs"]["evaluation"]:
        raise ValueError("평가 사진 해시 불일치")
    paths = {k: WORK / ("yolo26n.pt" if k == "PT" else f"yolo26n_{k.lower()}.engine") for k in CONFIGS}
    if args.before:
        paths = {"previous": args.before}
    results = []
    for key, engine in paths.items():
        if key in CONFIGS and digest(engine) != read(root / key / "summary.json")["sha256"]:
            raise ValueError("평가한 엔진이 아닙니다.")
        detector = FoodVision(str(engine))
        counters = collections.defaultdict(collections.Counter)
        for image in files:
            labels = (annotations / (image.stem + ".txt")).read_text().splitlines()
            names = {FOOD_CLASSES[int(line.split()[0])] for line in labels}
            gold = next(iter(names)) if len(names) == 1 else "multiple"
            pred = detector.detect(cv2.imread(str(image)))["label"]
            kind = "match" if pred == gold else "missing" if pred is None else "different"
            counters[gold][kind] += 1
            counters["all"][kind] += 1
        for name in [*FOOD_CLASSES.values(), "multiple", "all"]:
            c = counters[name]
            results.append(
                dict(
                    engine=key,
                    label=name,
                    total=c.total(),
                    match=c["match"],
                    missing=c["missing"],
                    different=c["different"],
                    sha256=digest(engine),
                )
            )
        print(key, counters["all"], flush=True)
        del detector
        gc.collect()
        torch.cuda.empty_cache()
    table(root / ("previous-frames.csv" if args.before else "game-frames.csv"), results)


if __name__ == "__main__":
    main()
