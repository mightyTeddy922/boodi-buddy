"""Jetson 개발용 llama-server와 Vision 준비. nano.sh가 읽은 Compose 설정을 사용한다."""

import json
import math
import os
import subprocess
import sys
import time
from http.client import HTTPConnection, HTTPException
from ipaddress import IPv4Address
from pathlib import Path
from typing import Callable

from jetson.yolo.common import game_engine

ROOT = Path(__file__).resolve().parents[1]
LOCAL = "127.0.0.1"


def read_json(host: str, port: int, path: str) -> dict | None:
    client = HTTPConnection(host, port, timeout=5)
    try:
        client.request("GET", path)
        response = client.getresponse()
        if response.status == 503:
            return None
        data = json.loads(response.read(65536))
        if response.status != 200 or not isinstance(data, dict):
            raise RuntimeError(f"{port} 포트의 서버 응답을 확인하세요.")
        return data
    except (ConnectionRefusedError, ConnectionResetError, TimeoutError, HTTPException):
        return None
    finally:
        client.close()


def model_ready(host: str, expected: set[str]) -> bool:
    result = read_json(host, 8081, "/v1/models")
    if result is None:
        return False
    ids = {Path(item["id"]).name for item in result.get("data", [])
           if isinstance(item, dict) and isinstance(item.get("id"), str)}
    if not ids.intersection(expected):
        raise RuntimeError("8081 포트의 모델이 설정과 다릅니다. 실행 중인 서버와 모델 ID를 확인하세요.")
    return read_json(host, 8081, "/health") == {"status": "ok"}


def ensure_service(unit: str, ready: Callable[[], bool], command: list[str]) -> None:
    if ready():
        return
    active = subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit], check=False)
    if active.returncode != 0:
        if not command:
            raise RuntimeError(f"{unit} 시작에 필요한 실행 파일이나 모델이 없습니다. Nano AI 실행 가이드를 확인하세요.")
        subprocess.run(["systemd-run", "--user", "--unit", unit.split(".")[0],
                        f"--working-directory={ROOT}", *command], check=True)
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if ready():
            return
        time.sleep(1)
    raise RuntimeError(f"{unit} 준비 시간 초과. systemctl --user status {unit} 명령으로 확인하세요.")


def ensure_model(host: str, env: dict[str, str]) -> None:
    profiles = json.loads((ROOT / "llm/models.json").read_text(encoding="utf-8"))
    profile = profiles[env.get("JETSON_LLM_VERSION") or profiles["active"]]
    custom_id = env.get("JETSON_LLM_MODEL_ID")
    alias = custom_id or profile["alias"]
    expected = {alias} if custom_id else {alias, profile["gguf"]}
    if model_ready(host, expected):
        return

    # 다른 터미널의 로컬 서버가 있으면 유지하고 Docker 내부 주소에서만 연결한다.
    home = Path.home()
    binary = Path(os.getenv("LLAMA_SERVER", home / "llama.cpp-b13209/build/bin/llama-server"))
    models = (ROOT / "models", home / "boodi-buddy/models")
    files = [folder / profile["gguf"] for folder in models]
    weights = next((p for p in files if p.is_file()), None)
    if custom_id:
        # 새 별칭으로 기본 가중치를 잘못 로드하지 않는다.
        weights = Path(os.environ["BOODI_GGUF"]) if os.getenv("BOODI_GGUF") else None
    command = []
    if weights and weights.is_file() and os.access(binary, os.X_OK):
        command = ["--collect", str(binary), "-m", str(weights), "--alias", alias, "--jinja",
                   "-c", "4096", "--host", LOCAL, "--port", "8081", "-ngl", "99",
                   "--chat-template-kwargs", '{"enable_thinking":false}']
    ensure_service("boodi-ai-llm.service", lambda: model_ready(LOCAL, expected), command)
    ensure_service("boodi-ai-bridge.socket", lambda: model_ready(host, expected), [
        f"--socket-property=ListenStream={host}:8081", "/lib/systemd/systemd-socket-proxyd", f"{LOCAL}:8081"])


def prepare(env: dict[str, str], start: bool) -> None:
    budget = float(env.get("JETSON_VISION_BUDGET_SECONDS") or 0)
    if not math.isfinite(budget) or budget <= 0:
        raise ValueError("jetson/.env에 JETSON_VISION_BUDGET_SECONDS를 양수로 설정하세요. 예) 5")
    if not start:
        return
    if (env["JETSON_LLM_URL"].rstrip("/") != "http://host.docker.internal:8081"
            or env["JETSON_VISION_HOST"] != "host.docker.internal" or env["JETSON_VISION_PORT"] != "8080"):
        raise ValueError("별도 서버를 설정한 경우 nano.sh start-pi --calls 1 또는 2를 사용하세요.")
    gateway = subprocess.check_output(["docker", "network", "inspect", "bridge", "--format",
                                       "{{(index .IPAM.Config 0).Gateway}}"], text=True).strip()
    address = IPv4Address(gateway)
    if not address.is_private or address.is_unspecified or address.is_loopback:
        raise ValueError("Docker bridge의 내부 IPv4 주소를 확인하세요.")
    ensure_model(gateway, env)
    print("LLM 모델 확인 완료", flush=True)
    python = ROOT / ".venv/bin/python"
    work = ROOT / "jetson/yolo/work"
    engine = Path(game_engine(str(work)))
    command = []
    if os.access(python, os.X_OK) and engine.is_file():
        command = ["--collect", "--setenv=YOLO_OFFLINE=true", f"--setenv=YOLO_CONFIG_DIR={work / 'config'}",
                   "--setenv=OMP_NUM_THREADS=2", "--setenv=OPENBLAS_NUM_THREADS=1", str(python),
                   "-m", "jetson.yolo.vision_server", "--bind", gateway, "--port", "8080",
                   "--engine", str(engine), "--source", "0", "--timeout", str(min(3.0, budget))]
    ensure_service("boodi-ai-vision.service", lambda: read_json(gateway, 8080, "/health") == {"status": "ok"},
                   command)
    print("Vision 서버 응답 확인 완료", flush=True)


if __name__ == "__main__":
    try:
        prepare(json.load(sys.stdin)["services"]["game-runtime"]["environment"], sys.argv[1:] == ["1"])
    except (KeyError, OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"AI 준비 실패. {exc}") from None
