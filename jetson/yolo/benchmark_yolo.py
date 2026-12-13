"""3단계: 정밀도별 정확도·속도 비교 (기획안 5.1 'YOLO 정밀도별' 표).

    python3 jetson/yolo/benchmark_yolo.py              # PyTorch(.pt) 기준 + FP32 / FP16 / INT8
    python3 jetson/yolo/benchmark_yolo.py --skip-pt    # 엔진만

측정 전에 전력 모드와 클럭을 고정한다 (README_YOLO.md 3단계). 결과:
- work/benchmark.json, work/benchmark.md (보고서에 그대로 붙일 표)

지표
- 음식 mAP50 / mAP50-95: 평가용 사진(보정에 안 쓴 것)에서 음식 5종 기준
- 음식별 AP50
- 추론 시간(ms): 모델 실행만, 평균 (Ultralytics 측정)
- 전체 시간(ms)·FPS: 사진 한 장을 넣고 결과를 받을 때까지 (전처리·후처리 포함), 1장씩 연속 처리
"""
import argparse
import glob
import json
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DEVICE, ENGINES, EVAL_YAML, FOODS, IMGSZ, MODEL, WORK  # noqa: E402


def latency(model, images, warmup=20, n=200):
    imgs = (images * (1 + (warmup + n) // max(1, len(images))))[:warmup + n]
    for p in imgs[:warmup]:
        model.predict(p, imgsz=IMGSZ, device=DEVICE, verbose=False)
    total, infer = [], []
    for p in imgs[warmup:]:
        t0 = time.perf_counter()
        r = model.predict(p, imgsz=IMGSZ, device=DEVICE, verbose=False)[0]
        total.append((time.perf_counter() - t0) * 1000)
        infer.append(r.speed["inference"])
    return {"전체 ms(평균)": round(statistics.mean(total), 2), "전체 ms(p95)": round(sorted(total)[int(len(total) * .95) - 1], 2),
            "추론 ms(평균)": round(statistics.mean(infer), 2), "FPS(1장씩)": round(1000 / statistics.mean(total), 1)}


def main(args):
    from ultralytics import YOLO
    assert os.path.exists(EVAL_YAML), "평가용 데이터가 없음 → 먼저 prepare_food_data.py"
    os.chdir(WORK)
    eval_imgs = sorted(glob.glob(os.path.join(WORK, "food", "eval", "images", "*.jpg")))
    targets = ([] if args.skip_pt else [("PyTorch(.pt) FP32", MODEL)]) + \
              [(p, f) for p, f in ENGINES.items() if os.path.exists(f)]
    missing = [p for p, f in ENGINES.items() if not os.path.exists(f)]
    if missing:
        print("⚠️ 엔진 없음(건너뜀):", missing)
    results = {}
    for label, path in targets:
        print(f"\n===== {label} =====")
        m = YOLO(path, task="detect")
        met = m.val(data=EVAL_YAML, imgsz=IMGSZ, batch=1, device=DEVICE, plots=False, verbose=False)
        per = {}
        for i, c in enumerate(met.box.ap_class_index):
            name = m.names[int(c)] if hasattr(m, "names") else str(c)
            per[name] = round(float(met.box.ap50[i]), 3)
        res = {"음식 mAP50": round(float(met.box.map50), 3), "음식 mAP50-95": round(float(met.box.map), 3),
               "음식별 AP50": {f: per.get(f) for f in FOODS},
               "val 추론 ms": round(met.speed["inference"], 2)}
        res.update(latency(YOLO(path, task="detect"), eval_imgs, n=args.n))
        if os.path.exists(path):
            res["파일 MB"] = round(os.path.getsize(path) / 2**20, 1)
        results[label] = res
        print(json.dumps(res, ensure_ascii=False))
    env = json.load(open(os.path.join(WORK, "env.json"))) if os.path.exists(os.path.join(WORK, "env.json")) else {}
    out = {"조건": {"imgsz": IMGSZ, "batch": 1, "평가 사진 수": len(eval_imgs), "전력 모드": env.get("power_mode"),
                   "JetPack": env.get("jetpack_l4t")}, "결과": results}
    json.dump(out, open(os.path.join(WORK, "benchmark.json"), "w"), ensure_ascii=False, indent=1)

    cols = ["음식 mAP50", "음식 mAP50-95", "추론 ms(평균)", "전체 ms(평균)", "FPS(1장씩)", "파일 MB"]
    md = ["| 정밀도 | " + " | ".join(cols) + " | " + " | ".join(f"AP50 {f}" for f in FOODS) + " |",
          "|" + "---|" * (1 + len(cols) + len(FOODS))]
    for label, r in results.items():
        md.append(f"| {label} | " + " | ".join(str(r.get(c, "")) for c in cols) + " | "
                  + " | ".join(str(r["음식별 AP50"].get(f)) for f in FOODS) + " |")
    md.append(f"\n조건: imgsz {IMGSZ}, batch 1, 평가 사진 {len(eval_imgs)}장(INT8 보정에 안 쓴 사진), 전력 모드 {env.get('power_mode')}")
    open(os.path.join(WORK, "benchmark.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("\n" + "\n".join(md))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-pt", action="store_true")
    ap.add_argument("--n", type=int, default=200, help="속도 측정 장수")
    main(ap.parse_args())
