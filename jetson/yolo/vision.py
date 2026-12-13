"""4단계: 음식 인식 모듈 (게임 엔진이 import해서 씀) + 확인용 실행 도구.

규칙 (기획안 2.1): 최근 5프레임 중 3프레임 이상 같은 음식이 검출되면 인식을 확정한다.
결과는 LLM 입력 JSON의 vision 값 형식이다 (docs/interface.md 3장):
    {"food": "apple" | "banana" | ... | "multiple" | None, "conf": 0.0~1.0, "person": bool | None, "latency_ms": float}

게임 엔진에서 쓰는 법:
    from jetson.yolo.vision import FoodVision, open_source
    vision = FoodVision()
    cam = open_source(0)                         # Jetson 웹캠
    v = vision.wait_for_food(cam, timeout=3.0)   # 밥 주기 메뉴를 확정한 뒤 호출
    situation["vision"] = {"food": v["food"], "conf": v["conf"], "person": v["person"]}

확인용 실행:
    python3 jetson/yolo/vision.py --source 0                                  # Jetson 웹캠
    python3 jetson/yolo/vision.py --source http://<노트북IP>:8090/frame.jpg   # 노트북 카메라 (laptop_cam_server.py)
    python3 jetson/yolo/vision.py --source ~/my_apples                        # 사진 폴더
    python3 jetson/yolo/vision.py --source 0 --once                           # 밥 주기 1회처럼 3초 안에 확정
"""
import argparse
import collections
import glob
import hashlib
import json
import os
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np

try:
    from .common import DEVICE, FOODS, IMGSZ, PERSON, game_engine
except ImportError:
    from common import DEVICE, FOODS, IMGSZ, PERSON, game_engine

CAMERA_SETTLE_SECONDS = 0.6
CAMERA_ANALYSIS_RESERVE = 0.75
PHOTO_PRESETS = ((960, 94), (800, 90), (640, 87), (480, 82), (384, 76))


# ---------------- 영상 입력 ----------------
class SnapshotSource:
    """노트북 카메라 서버(laptop_cam_server.py)의 최신 사진을 계속 받아 온다."""
    def __init__(self, url):
        import requests
        self.url, self.s = url, requests.Session()
        self.last_id = None
        self.frame_id = None

    def read(self):
        try:
            r = self.s.get(self.url, timeout=0.75)
            r.raise_for_status()
            frame_id = r.headers.get("X-Frame-ID") or hashlib.sha256(r.content).hexdigest()
            if frame_id == self.last_id:
                return False, None
            img = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                self.last_id = self.frame_id = frame_id
            return img is not None, img
        except Exception:
            return False, None


class FolderSource:
    """사진 폴더를 프레임처럼 한 장씩 (끝나면 처음부터)."""
    def __init__(self, folder):
        self.files = sorted(f for e in ("*.jpg", "*.jpeg", "*.png", "*.JPG", "*.JPEG", "*.PNG")
                            for f in glob.glob(os.path.join(folder, e)))
        assert self.files, f"사진이 없음: {folder}"
        self.i = 0
        self.frame_id = None

    def read(self):
        self.frame_id = self.files[self.i % len(self.files)]
        img = cv2.imread(self.frame_id); self.i += 1
        return img is not None, img


def _usb_camera_id(index: int) -> tuple[str, str] | None:
    device = Path(f"/sys/class/video4linux/video{index}/device/..")
    try:
        return (device / "idVendor").read_text().strip(), (device / "idProduct").read_text().strip()
    except OSError:
        return None


def open_source(src):
    """0, 1 같은 숫자 → 웹캠 / http...jpg → 노트북 카메라 / 폴더 → 사진들 / 그 외 → 영상 파일·스트림"""
    s = str(src)
    if s.isdigit():
        cap = cv2.VideoCapture(int(s))
        assert cap.isOpened(), f"웹캠 {s}번을 열 수 없음 (ls /dev/video* 로 확인)"
        # 046d:0825는 최대 MJPEG 모드에서 첫 화면이 늦고 디코딩 경고가 반복된다.
        if _usb_camera_id(int(s)) == ("046d", "0825"):
            codec, width, height, fps = "YUYV", 800, 600, 20
        else:
            codec, width, height, fps = "MJPG", 1920, 1080, 30
        if cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*codec)):
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            cap.set(cv2.CAP_PROP_FPS, fps)
        return cap
    if s.startswith("http") and (s.endswith(".jpg") or s.endswith("/frame")):
        return SnapshotSource(s)
    if os.path.isdir(os.path.expanduser(s)):
        return FolderSource(os.path.expanduser(s))
    cap = cv2.VideoCapture(s)
    assert cap.isOpened(), f"열 수 없음: {s}"
    return cap


# ---------------- 인식 ----------------
class FoodVision:
    def __init__(self, engine=None, det_conf=0.25, window=5, need=3):
        engine = game_engine() if engine is None else engine
        # 분석에서 선택한 엔진은 TF32가 꺼진 상태로 빌드했다. CUDA 초기화 전에 맞춘다.
        if Path(engine).name == "yolo26n_selected.engine":
            os.environ["NVIDIA_TF32_OVERRIDE"] = "0"
        from ultralytics import YOLO
        self.model = YOLO(engine, task="detect")
        names = self.model.names
        self.food_ids = {i for i, n in names.items() if n in FOODS}
        missing = set(FOODS) - set(names.values())
        if missing:
            raise ValueError("모델에 필요한 음식 클래스가 없습니다. " + ", ".join(sorted(missing)))
        # 음식 전용 학습 모델에는 사람 클래스가 없을 수 있다.
        self.person_id = next((i for i, n in names.items() if n == PERSON), None)
        self.class_ids = sorted(i for i, n in names.items() if n in FOODS or n == PERSON)
        self.names = names
        self.det_conf, self.window, self.need = det_conf, window, need
        self.hist = collections.deque(maxlen=window)

    def detect(self, frame):
        """한 프레임 → {"label": 음식/multiple/None, "conf", "person", "latency_ms"}"""
        t0 = time.perf_counter()
        r = self.model.predict(frame, imgsz=IMGSZ, conf=self.det_conf, verbose=False, device=DEVICE,
                               classes=self.class_ids)[0]
        ms = (time.perf_counter() - t0) * 1000
        best = {}
        person = False if self.person_id is not None else None
        best_index = {}
        for index, (c, p) in enumerate(zip(r.boxes.cls.tolist(), r.boxes.conf.tolist())):
            c = int(c)
            if c == self.person_id:
                person = True
            elif c in self.food_ids:
                n = self.names[c]
                if n not in best or p > best[n]:
                    best[n], best_index[n] = p, index
        if not best:
            label, conf = None, 0.0
        elif len(best) == 1:
            label, conf = next(iter(best.items()))
        else:
            label, conf = "multiple", max(best.values())
        detection = {"label": label, "conf": conf, "person": person, "latency_ms": ms}
        if label in best_index and frame is not None:
            detection["box"] = r.boxes.xyxy[best_index[label]].tolist()
        return detection

    def observe(self, frame):
        """프레임을 하나 넣는다. 최근 5프레임 중 3프레임 이상 같은 결과면 확정 결과를, 아니면 None을 돌려준다."""
        d = self.detect(frame)
        self.hist.append(d)
        labels = [h["label"] for h in self.hist if h["label"] is not None]
        if not labels:
            return None, d
        top, n = collections.Counter(labels).most_common(1)[0]
        if n < self.need:
            return None, d
        confs = [h["conf"] for h in self.hist if h["label"] == top]
        return {"food": top, "conf": statistics.mean(confs),
                "person": None if d["person"] is None else any(h["person"] for h in self.hist),
                "latency_ms": round(statistics.mean(h["latency_ms"] for h in self.hist), 1)}, d

    def reset(self):
        self.hist.clear()

    @staticmethod
    def _photo(frame, box=None) -> bytes | None:
        """단일 음식은 검출 영역만, 미확정·복수 음식은 분석한 화면을 축소한다."""
        from jetson.vision_result import MAX_PHOTO_BYTES

        try:
            crop = frame
            if box is not None:
                x1, y1, x2, y2 = (max(0, round(v)) for v in box)
                crop = frame[y1:y2, x1:x2]
            if not crop.size:
                return None
            longest = max(crop.shape[:2])
            # 용량을 넘기면 이전 JPEG를 재압축하지 않고 원본 영역에서 다시 만든다.
            for edge, quality in PHOTO_PRESETS:
                image = crop
                if longest > edge:
                    scale = edge / longest
                    image = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
                if ok and data.nbytes <= MAX_PHOTO_BYTES:
                    return data.tobytes()
            return None
        except (cv2.error, ValueError, OverflowError, TypeError):
            return None

    def wait_for_food(self, source, timeout=3.0, *, include_photo=False):
        """밥 주기 1회: timeout초 안에 확정되면 그 음식, 아니면 food=None (규칙 F2 '인식 실패')."""
        self.reset()
        t_end = time.monotonic() + timeout
        # USB 카메라가 첫 화면을 보낸 뒤 자동 노출과 화이트밸런스를 조정할 시간을 준다.
        # 스트림을 계속 읽어야 초반 프레임이 버퍼에 남지 않는다.
        settling = getattr(source, "getBackendName", lambda: None)() == "V4L2"
        ready_at = None
        last, last_frame, lat = None, None, []
        seen = set()
        while time.monotonic() < t_end:
            ok, frame = source.read()
            if not ok:
                time.sleep(0.05); continue
            if settling:
                now = time.monotonic()
                if ready_at is None:
                    # 첫 화면이 늦어도 보정 대기로 남은 분석 시간을 모두 쓰지 않는다.
                    ready_at = min(now + CAMERA_SETTLE_SECONDS, t_end - CAMERA_ANALYSIS_RESERVE)
                if now < ready_at:
                    continue
                settling = False
            key = getattr(source, "frame_id", None)
            if key is not None:
                if key in seen:
                    time.sleep(0.05); continue
                seen.add(key)
            res, d = self.observe(frame)
            lat.append(d["latency_ms"]); last = d
            if include_photo:
                last_frame = frame
            if res and time.monotonic() <= t_end:
                if include_photo and d["label"] == res["food"]:
                    if res["food"] == "multiple":
                        res["photo"] = self._photo(frame)
                    elif d.get("box"):
                        res["photo"] = self._photo(frame, d["box"])
                return res
        result = {"food": None, "conf": 0.0, "person": last["person"] if last else None,
                  "latency_ms": round(statistics.mean(lat), 1) if lat else None}
        if last_frame is not None:
            result["photo"] = self._photo(last_frame)
        return result


def snapshot(args):
    """카메라 화면을 사진으로 저장 (원격에서 웹캠이 무엇을 보는지 확인용). 검출 박스를 그린 사진도 함께 저장."""
    src = open_source(args.source)
    frame = None
    for _ in range(15):                     # 웹캠은 처음 몇 프레임이 어둡다
        ok, f = src.read()
        if ok:
            frame = f
        time.sleep(0.05)
    assert frame is not None, "프레임을 읽지 못함"
    out = os.path.expanduser(args.snapshot)
    cv2.imwrite(out, frame)
    print(f"저장: {out} ({frame.shape[1]}x{frame.shape[0]}, 밝기 평균 {frame.mean():.0f}/255)")
    try:
        v = FoodVision(args.engine, det_conf=args.det_conf)
        r = v.model.predict(frame, imgsz=IMGSZ, conf=args.det_conf, verbose=False, device=DEVICE,
                            classes=v.class_ids)[0]
        det = os.path.splitext(out)[0] + "_det.jpg"
        cv2.imwrite(det, r.plot())
        print(f"검출 결과 그린 사진: {det} | 검출 {[v.names[int(c)] for c in r.boxes.cls.tolist()] or '없음'}")
    except Exception as e:
        print(f"(검출은 건너뜀: {type(e).__name__}: {e})")


def main(args):
    if args.snapshot:
        return snapshot(args)
    v = FoodVision(args.engine, det_conf=args.det_conf)
    src = open_source(args.source)
    if args.once:
        print(json.dumps(v.wait_for_food(src, args.timeout), ensure_ascii=False))
        return
    print("Ctrl+C로 종료. 프레임마다 검출 결과, 확정되면 ✅ 표시")
    last_emit = None
    while True:
        ok, frame = src.read()
        if not ok:
            time.sleep(0.1); continue
        res, d = v.observe(frame)
        print(f"{d['label'] or '-':9s} conf {d['conf']:.2f} person {int(d['person'])} {d['latency_ms']:.0f}ms", end="")
        if res and res["food"] != last_emit:
            print("  ✅ 확정", json.dumps(res, ensure_ascii=False), end="")
        last_emit = res["food"] if res else (None if d["label"] is None else last_emit)
        print()
        if isinstance(src, FolderSource):
            time.sleep(0.2)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="0")
    ap.add_argument("--engine", default=game_engine())
    ap.add_argument("--det-conf", type=float, default=0.25)
    ap.add_argument("--once", action="store_true", help="밥 주기 1회처럼 timeout 안에 확정 결과 하나만")
    ap.add_argument("--timeout", type=float, default=3.0)
    ap.add_argument("--snapshot", metavar="JPG", help="화면 한 장을 사진으로 저장하고 끝 (원격 확인용)")
    main(ap.parse_args())
