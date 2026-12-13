import json
import os
import sys
from atexit import register
from datetime import datetime
from hmac import compare_digest
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from urllib.parse import urlsplit

import qrcode
from flask import Flask, Response, request, send_from_directory, session
from qrcode.image.svg import SvgPathFillImage
from werkzeug.exceptions import RequestEntityTooLarge

from arduino.device import VirtualArduino
from control import KST, LOGGER, ControlPanel, log_event
from jetson.game import GameUnavailable, PetSwitchBlocked, SimulatorGame
from jetson.mqtt_output import MqttOutput
from jetson.peer import VirtualJetson

ROOT = Path(__file__).resolve().parent
LAN_NETWORKS = tuple(IPv4Network(network) for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
TEST_DASHBOARD_URL = "http://127.0.0.1:5000/"


def dashboard_address(value: str) -> str:
    if not value:
        return ""
    try:
        parts = urlsplit(value)
        ip = IPv4Address(parts.hostname or "")
        port = parts.port
        host = f"{ip}:{port}" if port is not None else str(ip)
        if (parts.scheme not in {"http", "https"} or parts.netloc != host or
                parts.path not in {"", "/"} or "?" in value or "#" in value or
                (port is not None and port == 0) or not any(ip in network for network in LAN_NETWORKS)):
            raise ValueError
    except ValueError:
        raise ValueError("SIM_DASHBOARD_URL에 로그인 정보가 없는 사설 IPv4 웹 주소를 설정하세요.") from None
    return f"{parts.scheme}://{host}/"


def create_app(control: ControlPanel, port: int, pet_control_key: bytes = b"", dashboard_url: str = "") -> Flask:
    app = Flask(__name__, static_folder=ROOT / "static", static_url_path="/static")
    dashboard_url = dashboard_address(dashboard_url)
    qr_url = dashboard_url or TEST_DASHBOARD_URL
    allowed_hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
    lock = Lock()
    app.config.update(
        SECRET_KEY=token_urlsafe(32),
        SESSION_COOKIE_NAME="boodi_sim",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=4096,
    )

    def rejected(status: int, message: str) -> tuple[dict[str, str], int]:
        LOGGER.warning(json.dumps({
            "timestamp": datetime.now(KST).isoformat(timespec="milliseconds"),
            "level": "WARNING", "component": "simulator", "module": "control_panel",
            "event": "request_rejected", "message": "제어판 요청 거절",
            "environment": os.environ.get("APP_ENV", "development"), "outcome": "rejected",
            "details": {"http_status": status},
        }, ensure_ascii=False))
        return {"error": message}, status

    @app.before_request
    def local_only() -> tuple[dict[str, str], int] | None:
        if request.endpoint == "select_pet_from_web" and request.host == "pet-simulator:5100":
            return None
        if request.host not in allowed_hosts:
            return rejected(403, "로컬 Simulator 주소를 사용하세요.")
        return None

    @app.after_request
    def disable_api_cache(response: Response) -> Response:
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def index() -> Response:
        return send_from_directory(ROOT, "index.html")

    @app.get("/api/session")
    def panel_session() -> dict[str, str | bool]:
        if "csrf" not in session:
            session["csrf"] = token_urlsafe(24)
        return {"csrf_token": session["csrf"], "dashboard_url": qr_url, "dashboard_test": not dashboard_url}

    @app.get("/api/dashboard-qr.svg")
    def dashboard_qr() -> Response | tuple[dict[str, str], int]:
        if "csrf" not in session:
            return rejected(403, "제어판 세션을 먼저 확인하세요.")
        qr = qrcode.make(qr_url, image_factory=SvgPathFillImage)
        return Response(qr.to_string(), mimetype="image/svg+xml")

    @app.get("/api/state")
    def state() -> dict[str, object]:
        with lock:
            return control.snapshot()

    @app.post("/api/actions")
    def action() -> dict[str, object] | tuple[dict[str, str], int]:
        expected = session.get("csrf")
        provided = request.headers.get("X-CSRF-Token", "")
        if (request.headers.get("Origin") != f"http://{request.host}"
                or not isinstance(expected, str)
                or not compare_digest(expected.encode(), provided.encode())):
            return rejected(403, "제어판의 동일 출처와 보안 토큰을 확인하세요.")
        if not request.is_json:
            return rejected(415, "JSON 입력이 필요합니다.")
        try:
            payload = request.get_json(silent=True)
        except RequestEntityTooLarge:
            return rejected(400, "요청 크기가 너무 큽니다.")
        if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
            return rejected(400, "조작 이름과 입력을 확인하세요.")
        try:
            with lock:
                return control.dispatch(payload["action"], payload)
        except PetSwitchBlocked as error:
            return rejected(409, str(error))
        except ValueError as error:
            return rejected(400, str(error))
        except GameUnavailable as error:
            return rejected(503, str(error))

    @app.post("/internal/active-pet")
    def select_pet_from_web() -> tuple[str, int] | tuple[dict[str, str], int]:
        supplied = request.headers.get("X-Pet-Control-Key", "").encode()
        if (request.host != "pet-simulator:5100" or not pet_control_key
                or not compare_digest(pet_control_key, supplied)):
            return rejected(403, "캐릭터 변경 권한이 없습니다.")
        try:
            data = request.get_json(silent=True)
            if not isinstance(data, dict):
                return rejected(400, "캐릭터를 지정하세요.")
            with lock:
                control.dispatch("select-pet", data)
        except RequestEntityTooLarge:
            return rejected(400, "요청 크기가 너무 큽니다.")
        except PetSwitchBlocked as error:
            return rejected(409, str(error))
        except ValueError as error:
            return rejected(400, str(error))
        except GameUnavailable as error:
            return rejected(503, str(error))
        return "", 204

    return app


if os.environ.get("APP_ENV", "development") not in {"development", "test"}:
    raise RuntimeError("Simulator 제어판은 개발·테스트 환경에서만 실행합니다.")
configured_codes = frozenset(int(code) for code in os.environ.get("SIM_PLACE_CODES", "").split(",") if code)
if any(not 1 <= code <= 255 for code in configured_codes):
    raise ValueError("SIM_PLACE_CODES는 1~255의 방문 코드만 허용합니다.")

game = None
mqtt = None
if database := os.environ.get("SIM_GAME_DB"):
    approved_places = {1: "statue"}
    if not configured_codes.issubset(approved_places):
        raise ValueError("게임 실행 모드에서 명세에 정의된 방문 코드 1만 사용할 수 있습니다.")
    game = SimulatorGame(Path(database), approved_places)
    if password_file := os.environ.get("SIM_MQTT_PASSWORD_FILE"):
        mqtt = MqttOutput(Path(password_file), game.state().mqtt_payload(), log_event)
        register(mqtt.close)

# 기존 Docker 경로는 그대로 유지. AI 연동은 저장소 루트가 있는 네이티브 시뮬레이터에서 명시적으로 켠다.
ai_bridge = None
if os.environ.get("SIM_AI_ENABLED") == "1":
    if game is None:
        raise RuntimeError("SIM_AI_ENABLED에는 개발용 SIM_GAME_DB가 필요합니다.")
    sys.path.insert(0, str(ROOT.parent))
    from jetson.ai_bridge import AIEventBridge
    from llm.runtime import LLMRuntime
    runtime = LLMRuntime(version=os.environ.get("SIM_AI_MODEL") or None)
    runtime.ensure_server()
    ai_bridge = AIEventBridge(database, runtime, allow_degraded=os.environ.get("SIM_AI_ALLOW_DEGRADED") == "1")

yolo_input = None
if os.environ.get("SIM_YOLO_ENABLED") == "1":
    if game is None:
        raise RuntimeError("SIM_YOLO_ENABLED에는 개발용 SIM_GAME_DB가 필요합니다.")
    sys.path.insert(0, str(ROOT.parent))
    from yolo_input import YoloInput

    yolo_input = YoloInput(os.environ.get("SIM_YOLO_ENGINE"), os.environ.get("SIM_YOLO_SOURCE", "0"))

pet_control_path = os.environ.get("SIM_PET_CONTROL_KEY_FILE")
app = create_app(
    ControlPanel(VirtualArduino(configured_codes), VirtualJetson(configured_codes), game, mqtt,
                 ai_bridge=ai_bridge, yolo_input=yolo_input),
    int(os.environ.get("SIM_PANEL_PORT", "5100")),
    Path(pet_control_path).read_bytes().strip() if pet_control_path else b"",
    os.environ.get("SIM_DASHBOARD_URL", ""),
)
