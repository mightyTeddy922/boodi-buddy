"""웹 자연어 명령 처리기.

웹 `POST /chat {request_id, text}` 접수를 받아 LLM 판단 파이프라인
(`jetson/ai_bridge.py`의 `run_event("user_command")`)으로 처리한다. 결과는 기존 폴링 계약
(`GET /chat/<request_id>`, `jetson/game_data.py`)과 `boodi/chat/out` 발행으로 돌려준다.

- 전송(`send`)·발행(`publish`)·LLM 런타임(`bridge`)은 주입한다. 실물 BLE 세션과 `send`의 결합은
  런타임(`jetson/runtime_session.py`) 담당이며 본 모듈 범위 밖이다.
- MQTT로 명령을 받지 않는다. `boodi/say` 등 신규 토픽을 만들지 않는다
  (docs/specifications/mqtt-protocol.md: 모든 토픽은 Jetson 발행·Web 구독, 새 토픽 금지).
- 중복/동시 접수는 `run_event`가 request_id로 차단한다. 처리기는 단일 처리를 보장하기 위해 직렬화한다.
"""

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import RLock
from urllib.parse import urlsplit
from uuid import uuid4

REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
MAX_TEXT = 500
MAX_BODY_BYTES = 8192


def _error(code, message):
    return {"error": {"code": code, "message": message}}


_INVALID = _error("invalid_request", "요청 형식이 올바르지 않습니다.")
_NOT_FOUND = _error("not_found", "요청을 찾을 수 없습니다.")


class FakeTransport:
    """모델·실물 없이 명령 경로를 검증할 때 쓰는 성공 ACK 전송기(데모·테스트 전용).

    `run_event`의 `send(code, args)` 계약을 따른다: 성공 ACK와 증가하는 cmd_id를 반환한다.
    실물 전송이 아니므로 운영에서 사용하지 않는다.
    """

    def __init__(self):
        self.sent = []
        self._cmd_id = 0

    def __call__(self, code, args):
        self._cmd_id += 1
        self.sent.append((int(code), tuple(args)))
        return {"status": "success", "cmd_id": self._cmd_id}


class CommandProcessor:
    """`(request_id, text)` 명령을 검증·직렬화해 `run_event("user_command")`로 처리한다."""

    def __init__(self, bridge, send, publish=None):
        self._bridge = bridge
        self._send = send
        self._publish = publish
        self._lock = RLock()

    def submit(self, request_id, text):
        """반환 `(http_status, body)`. 웹 `/chat` POST와 동일한 입력 규칙으로 검증한다.

        접수에 성공하면 202와 `{"request_id", "execution_status"}`를 돌려주고, 상세 결과는
        `GET /chat/<request_id>` 폴링으로 확인한다. 중복 request_id는 기존 접수를 그대로 알린다.
        """
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            return 400, _INVALID
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_TEXT:
            return 400, _INVALID
        with self._lock:
            rec = self._bridge.run_event(
                uuid4().hex, "user_command", self._send,
                user=text, request_id=request_id, publish=self._publish,
            )
        status = rec.get("db_status") or "processing"
        return 202, {"request_id": request_id, "execution_status": status}


def build_intake_handler(processor, *, max_body_bytes=MAX_BODY_BYTES):
    """`processor`로 `POST /chat`을 받는 HTTP 핸들러 클래스를 만든다.

    인증·CSRF는 앞단 웹 서버가 책임진다. 이 핸들러는 신뢰망 내부 접수 전용이다.
    """

    class CommandIntakeHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            if urlsplit(self.path).path != "/chat":
                return self._reply(404, _NOT_FOUND)
            try:
                length = int(self.headers.get("Content-Length", "0") or "0")
            except ValueError:
                return self._reply(400, _INVALID)
            if not 0 < length <= max_body_bytes:
                return self._reply(400, _INVALID)
            try:
                payload = json.loads(self.rfile.read(length))
            except (ValueError, OSError):
                return self._reply(400, _INVALID)
            if not isinstance(payload, dict):
                return self._reply(400, _INVALID)
            status, body = processor.submit(payload.get("request_id"), payload.get("text"))
            self._reply(status, body)

        def _reply(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):
            return

    return CommandIntakeHandler


def make_server(processor, host="0.0.0.0", port=8100):
    """신뢰망 내부 명령 접수 서버. 실물 배선 시 `send`/`publish`를 주입한 processor로 생성한다."""
    return ThreadingHTTPServer((host, port), build_intake_handler(processor))
