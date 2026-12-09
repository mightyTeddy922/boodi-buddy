"""부디버디 센서 소스 — 가짜 센서와 진짜 Arduino를 같은 방식으로 쓴다.

형식은 docs/interface.md 2장을 따른다.

다른 모듈에서 쓰는 법:
    from fake_sensor import get_source
    src = get_source(use_fake=True)              # 부품이 오면 use_fake=False, port="/dev/ttyACM0"
    line = src.read_line(timeout=0.1)            # 'E,24,55,610' / 'V' / 'B,OK' / 'W,25,statue' / 'K,c0001' / None
    src.send("c0001,LED,green,slow")             # Jetson -> Arduino 명령
    src.close()

혼자 실행해서 테스트:
    python fake_sensor.py                              # 키보드로 조작
    python fake_sensor.py --scenario ../scenarios/demo.json
    python fake_sensor.py --demo-cmds                  # 명령 예시를 보내 ACK까지 확인
"""

import argparse
import json
import queue
import sys
import threading
import time
from collections import deque
from typing import Optional

BAUD = 115200
ENV_INTERVAL_SEC = 2.0

BUTTONS = {"UP", "DOWN", "LEFT", "RIGHT", "OK", "CANCEL", "LONG"}
FACES = {"normal", "happy", "tired", "eat", "refuse", "sleep", "dizzy", "confused"}
LED_COLORS = {"red", "green", "blue", "yellow", "cyan", "purple", "white", "off"}
LED_PATTERNS = {"on", "slow", "fast"}
SOUNDS = {"eat", "happy", "refuse", "warn", "sleep", "walk", "none"}

# 키보드·시나리오에서 쓰는 상황 프리셋: (온도, 습도, 조도)
PRESETS = {
    "normal": (24, 50, 650),   # 쾌적, 밝음
    "hot": (31, 76, 650),      # 고온다습
    "cold": (12, 40, 650),
    "humid": (25, 85, 650),
    "dark": (None, None, 150),  # None = 그대로 둠
    "bright": (None, None, 700),
}

HELP = """
[가짜 센서 키보드 명령]
  normal | hot | cold | humid      온습도 상황 바꾸기
  dark | bright                    조도 바꾸기
  temp 31 / hum 80 / light 200     값 직접 지정
  shake                            진동 감지 (V)
  btn OK                           버튼 (UP DOWN LEFT RIGHT OK CANCEL LONG)
  walk 25 statue|library           산책 기록 (분, 방문 지점). 방문 없으면: walk 10
  state                            현재 값 보기
  help / quit
""".strip()


class FakeArduino:
    """Arduino 대신 같은 형식의 줄을 만들어 주는 가짜 센서."""

    def __init__(self, env_interval: float = ENV_INTERVAL_SEC, verbose: bool = True):
        self.temp, self.hum, self.light = PRESETS["normal"]
        self.env_interval = env_interval
        self.verbose = verbose
        self._out: "queue.Queue[str]" = queue.Queue()
        self._recent_ids = deque(maxlen=5)  # 같은 명령 재실행 방지 (interface.md 2.2)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        threading.Thread(target=self._env_loop, daemon=True).start()

    # ---------- Jetson 쪽에서 쓰는 함수 (진짜 Arduino와 같음) ----------
    def read_line(self, timeout: float = 0.0) -> Optional[str]:
        try:
            return self._out.get(timeout=timeout) if timeout > 0 else self._out.get_nowait()
        except queue.Empty:
            return None

    def send(self, line: str) -> None:
        line = line.strip()
        parts = line.split(",")
        if len(parts) < 2:
            self._log(f"[무시] 형식 오류: {line}")
            return
        cid, kind, args = parts[0], parts[1], parts[2:]
        if cid in self._recent_ids:
            self._log(f"[중복] {cid} 다시 받음 → 실행 안 하고 ACK만")
            self._out.put(f"K,{cid}")
            return
        ok = self._act(kind, args)
        if ok:
            self._recent_ids.append(cid)
            self._out.put(f"K,{cid}")

    def close(self) -> None:
        self._stop.set()

    # ---------- 상황 만들기 (키보드·시나리오 공용) ----------
    def apply(self, cmd: str) -> bool:
        """'hot', 'shake', 'btn OK', 'walk 25 statue' 같은 명령 하나를 처리한다."""
        tokens = cmd.strip().split()
        if not tokens:
            return True
        head, rest = tokens[0].lower(), tokens[1:]

        if head in PRESETS:
            t, h, l = PRESETS[head]
            with self._lock:
                self.temp = self.temp if t is None else t
                self.hum = self.hum if h is None else h
                self.light = self.light if l is None else l
            self._push_env()
        elif head in ("temp", "hum", "light") and rest:
            with self._lock:
                setattr(self, {"temp": "temp", "hum": "hum", "light": "light"}[head], int(rest[0]))
            self._push_env()
        elif head == "shake":
            self._out.put("V")
        elif head == "btn" and rest and rest[0].upper() in BUTTONS:
            self._out.put(f"B,{rest[0].upper()}")
        elif head == "walk" and rest:
            places = rest[1] if len(rest) > 1 else ""
            self._out.put(f"W,{int(rest[0])},{places}")
        elif head == "state":
            self._log(f"[상태] 온도 {self.temp}°C, 습도 {self.hum}%, 조도 {self.light}")
        elif head == "help":
            self._log(HELP)
        else:
            self._log(f"[모름] '{cmd}' — help 를 입력하세요")
            return False
        return True

    def start_keyboard(self) -> threading.Thread:
        def loop():
            self._log(HELP)
            while not self._stop.is_set():
                try:
                    cmd = input()
                except EOFError:
                    break
                if cmd.strip().lower() == "quit":
                    self._stop.set()
                    break
                self.apply(cmd)

        th = threading.Thread(target=loop, daemon=True)
        th.start()
        return th

    def play_scenario(self, path: str) -> threading.Thread:
        """시나리오 JSON: {"steps": [{"at": 초, "do": "명령"}, ...]}"""
        with open(path, encoding="utf-8") as f:
            steps = sorted(json.load(f)["steps"], key=lambda s: s["at"])

        def loop():
            t0 = time.time()
            for step in steps:
                wait = step["at"] - (time.time() - t0)
                if wait > 0 and self._stop.wait(wait):
                    return
                self._log(f"[시나리오 {step['at']:>4}s] {step['do']}")
                self.apply(step["do"])

        th = threading.Thread(target=loop, daemon=True)
        th.start()
        return th

    # ---------- 내부 ----------
    def _env_loop(self):
        while not self._stop.wait(self.env_interval):
            self._push_env()

    def _push_env(self):
        with self._lock:
            self._out.put(f"E,{self.temp},{self.hum},{self.light}")

    def _act(self, kind: str, args: list) -> bool:
        """받은 명령을 실제 액추에이터 대신 터미널에 보여준다."""
        try:
            if kind == "FACE" and args[0] in FACES:
                self._log(f"[LCD 표정] {args[0]}")
            elif kind == "LED" and args[0] in LED_COLORS and args[1] in LED_PATTERNS:
                self._log(f"[LED] {args[0]} {args[1]}")
            elif kind == "SND" and args[0] in SOUNDS:
                self._log(f"[부저] {args[0]}")
            elif kind == "PARTS" and len(args) == 6:
                self._log("[LCD 외형] 눈썹 {} 눈 {} 입 {} 귀 {} 몸색 {} 티어 {}".format(*args))
            elif kind == "BAR" and len(args) == 3:
                self._log("[LCD 상태] 포만 {} 행복 {} 체력 {}".format(*args))
            elif kind == "WALK_ACK":
                self._log("[산책 기록] 정산 완료 → 기록 삭제")
            else:
                self._log(f"[무시] 알 수 없는 명령: {kind},{','.join(args)}")
                return False
        except IndexError:
            self._log(f"[무시] 인자 부족: {kind},{','.join(args)}")
            return False
        return True

    def _log(self, msg: str):
        if self.verbose:
            print(msg, flush=True)


class SerialArduino:
    """진짜 Arduino. 부품이 오면 이걸로 바꾼다 (pip install pyserial)."""

    def __init__(self, port: str = "/dev/ttyACM0", baud: int = BAUD):
        import serial  # 하드웨어 쓸 때만 필요

        self._ser = serial.Serial(port, baud, timeout=0)
        time.sleep(2)  # Uno는 연결 직후 리셋되므로 잠깐 기다린다
        self._buf = b""

    def read_line(self, timeout: float = 0.0) -> Optional[str]:
        end = time.time() + timeout
        while True:
            self._buf += self._ser.read(self._ser.in_waiting or 1)
            if b"\n" in self._buf:
                raw, self._buf = self._buf.split(b"\n", 1)
                return raw.decode(errors="ignore").strip() or None
            if time.time() >= end:
                return None
            time.sleep(0.005)

    def send(self, line: str) -> None:
        self._ser.write((line.strip() + "\n").encode())

    def close(self) -> None:
        self._ser.close()


def get_source(use_fake: bool = True, port: str = "/dev/ttyACM0", **kwargs):
    """가짜/진짜 센서를 같은 인터페이스로 돌려준다."""
    return FakeArduino(**kwargs) if use_fake else SerialArduino(port)


def _main():
    ap = argparse.ArgumentParser(description="부디버디 가짜 센서 테스트")
    ap.add_argument("--real", action="store_true", help="가짜 대신 진짜 Arduino 사용")
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--scenario", help="시나리오 JSON 경로")
    ap.add_argument("--demo-cmds", action="store_true", help="명령 예시를 보내 ACK 확인")
    ap.add_argument("--seconds", type=float, default=0, help="이 시간 뒤 자동 종료 (0=계속)")
    a = ap.parse_args()

    src = get_source(use_fake=not a.real, port=a.port)
    if isinstance(src, FakeArduino):
        if a.scenario:
            src.play_scenario(a.scenario)
        elif sys.stdin.isatty():
            src.start_keyboard()

    if a.demo_cmds:
        for cmd in ["c0001,FACE,happy", "c0002,LED,green,slow", "c0003,SND,eat", "c0003,SND,eat"]:
            src.send(cmd)

    t0 = time.time()
    try:
        while not (a.seconds and time.time() - t0 > a.seconds):
            if isinstance(src, FakeArduino) and src._stop.is_set():
                break
            line = src.read_line(timeout=0.1)
            if line:
                print(f"  → Jetson 수신: {line}", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        src.close()


if __name__ == "__main__":
    _main()
