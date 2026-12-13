"""공개 평가 사진과 배포 엔진으로 파일 읽기부터 후처리까지 구간별 시간을 측정한다."""
import argparse
import os
from pathlib import Path
from time import perf_counter_ns

from common import BASE, read, start, table, telemetry
from models import digest
from yolo import SOURCE, configure_tf32, tf32_mode

REFERENCE = BASE / "results/yolo/20261214-043021-precision-556679"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--food", type=Path, default=SOURCE / "food/eval")
    ap.add_argument("--engine", type=Path, default=SOURCE / "yolo26n_selected.engine")
    ap.add_argument("--reference", type=Path, default=REFERENCE)
    args = ap.parse_args()
    files = sorted((args.food / "images").glob("*.jpg"))
    if len(files) != 210 or sorted(map(digest, files)) != read(args.reference / "config.json")["inputs"]["evaluation"]:
        raise ValueError("기존 평가 사진 210장과 일치해야 합니다.")
    if digest(args.engine) != read(args.reference / "FP16/summary.json")["sha256"]:
        raise ValueError("선정된 FP16 엔진과 해시가 다릅니다.")
    configure_tf32(tf32_mode(args.engine))
    os.environ.update(YOLO_CONFIG_DIR=str(SOURCE / "config"), YOLO_OFFLINE="true")
    import cv2
    from jetson.vision_result import FOOD_CLASSES
    from jetson.yolo.vision import FoodVision

    cv2.setNumThreads(1)
    model = FoodVision(str(args.engine))
    dest = start("profile", "frames")
    for img in files[:100]:
        model.detect(cv2.imread(str(img)))
    records = []
    with telemetry(dest):
        for trial in range(1, 4):
            for index, path in enumerate(files):
                labels = (args.food / "labels" / (path.stem + ".txt")).read_text().splitlines()
                kinds = {FOOD_CLASSES[int(line.split()[0])] for line in labels}
                gold = next(iter(kinds)) if len(kinds) == 1 else "multiple"
                t0 = perf_counter_ns()
                image = cv2.imread(str(path))
                t1 = perf_counter_ns()
                detected = model.detect(image)
                t2 = perf_counter_ns()
                speed = model.model.predictor.results[0].speed
                parts = [round(float(speed[k]), 5) for k in ("preprocess", "inference", "postprocess")]
                residual = (t2 - t1) / 1e6 - sum(parts)
                if residual < -0.01:
                    raise ValueError("중첩된 처리 시간 확인 필요")
                records.append(dict(trial=trial, frame=index, gold=gold, label=detected["label"] or "none",
                                    conf=detected["conf"], person=detected["person"],
                                    read_ms=(t1-t0)/1e6, pre_ms=parts[0], infer_ms=parts[1], post_ms=parts[2],
                                    other_ms=round(residual, 6), total_ms=(t2-t0)/1e6))
    table(dest / "frames.csv", records)


if __name__ == "__main__":
    main()
