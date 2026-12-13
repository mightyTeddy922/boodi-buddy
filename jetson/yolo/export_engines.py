"""2단계: YOLO26n → ONNX → TensorRT 엔진 (FP32 / FP16 / INT8).

    python3 jetson/yolo/export_engines.py            # 세 가지 모두 (INT8은 1단계 보정용 데이터 필요)
    python3 jetson/yolo/export_engines.py FP16       # 하나만

- Ultralytics가 내부에서 ONNX를 먼저 만든 뒤 TensorRT 엔진으로 바꾼다 (work/yolo26n.onnx도 남음).
- 엔진은 이 Jetson(같은 TensorRT 버전)에서만 쓸 수 있다. 다른 기기로 옮기지 말고 거기서 다시 만든다.
- 엔진 하나에 수 분 걸린다 (INT8이 가장 오래 걸림).
"""
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DEVICE, CALIB_YAML, ENGINES, IMGSZ, MODEL, WORK  # noqa: E402


def main(which):
    from ultralytics import YOLO
    os.makedirs(WORK, exist_ok=True)
    os.chdir(WORK)                      # yolo26n.pt를 work/에 내려받고 결과도 여기에 둔다
    log_path = os.path.join(WORK, "export_log.json")
    log = json.load(open(log_path)) if os.path.exists(log_path) else {}
    for prec in which:
        kw = {"format": "engine", "imgsz": IMGSZ, "device": DEVICE, "batch": 1}
        if prec == "FP16":
            kw["half"] = True
        if prec == "INT8":
            assert os.path.exists(CALIB_YAML), "INT8 보정용 데이터가 없음 → 먼저 prepare_food_data.py 실행"
            kw.update(int8=True, data=CALIB_YAML)
        print(f"\n===== {prec} 변환 시작 =====")
        t0 = time.time()
        out = YOLO(MODEL).export(**kw)          # 기본 이름 yolo26n.engine으로 만들어짐
        dst = ENGINES[prec]
        if os.path.exists(dst):
            os.remove(dst)
        shutil.move(out, dst)
        sec = time.time() - t0
        log[prec] = {"file": os.path.basename(dst), "MB": round(os.path.getsize(dst) / 2**20, 1), "export_sec": round(sec)}
        json.dump(log, open(log_path, "w"), indent=1)
        print(f"✅ {prec}: {dst} ({log[prec]['MB']}MB, {sec:.0f}초)")
    print(json.dumps(log, indent=1))


if __name__ == "__main__":
    args = [a.upper() for a in sys.argv[1:]] or ["FP32", "FP16", "INT8"]
    bad = [a for a in args if a not in ENGINES]
    assert not bad, f"알 수 없는 정밀도 {bad} (FP32, FP16, INT8 중에서)"
    main(args)
