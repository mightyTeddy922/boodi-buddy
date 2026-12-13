"""YOLO FP32·FP16·INT8 비교. Jetson에서 전력 모드·클럭을 고정하고 실행한다.

사진: evaluation/photos/<banana|apple|…|none>/*.jpg
변환: python -m evaluation.yolo_eval export --data <INT8 보정용 data.yaml>
측정: python -m evaluation.yolo_eval run models/*.engine
"""
import argparse
import json
import shutil
import statistics
import time
from pathlib import Path

from edge import config
from edge.llm.functions import FOODS


def export(model, data):
    from ultralytics import YOLO
    Path("models").mkdir(exist_ok=True)
    for name, kw in {"fp32": {}, "fp16": {"half": True}, "int8": {"int8": True, "data": data}}.items():
        shutil.move(YOLO(model).export(format="engine", **kw), f"models/yolo_{name}.engine")


def run(path, conf):
    import cv2
    from ultralytics import YOLO
    model, ok, ms = YOLO(path, task="detect"), 0, []
    photos = [(p, p.parent.name) for p in sorted(Path("evaluation/photos").glob("*/*"))
              if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
    if not photos:
        raise SystemExit("evaluation/photos에 사진이 없음")
    images = [(cv2.imread(str(p)), label) for p, label in photos]
    for _ in range(20):  # 워밍업
        model.predict(images[0][0], verbose=False)
    for img, label in images:
        start = time.perf_counter()
        r = model.predict(img, conf=conf, verbose=False)[0]
        ms.append((time.perf_counter() - start) * 1000)
        foods = {r.names[int(c)] for c in r.boxes.cls} & set(FOODS)
        ok += foods == (set() if label == "none" else {label})
    return {"engine": path, "n": len(images), "지연 중앙값 ms": round(statistics.median(ms), 2),
            "FPS": round(1000 / statistics.mean(ms), 1), "정확도": round(ok / len(images), 4)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("export", "run"))
    p.add_argument("engines", nargs="*")
    p.add_argument("--data", default="coco128.yaml")
    a = p.parse_args()
    v = config.load()["vision"]
    if a.mode == "export":
        return export(v["model"], a.data)
    for e in a.engines:
        print(json.dumps(run(e, v["confidence"]), ensure_ascii=False))


if __name__ == "__main__":
    main()
