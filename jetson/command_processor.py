"""웹 명령을 저장하고 기존 게임 세션에 새 대기 행을 알린다."""

import json
import logging
import os
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Final
from uuid import uuid4

REQUEST_ID: Final = re.compile(r"[A-Za-z0-9_-]{1,64}")
FEED_COMMAND: Final = re.compile(r"밥(?:주기|먹자|줄게|줄께|줘)[.!?~]*")
WALK_COMMAND: Final = re.compile(r"산책(?:가자|하자|시작|가기|갈까)?[.!?~]*")
END_WALK: Final = re.compile(r"산책(?:종료|끝|그만|마치자|끝내자|종료해|종료해줘)[.!?~]*")
MAX_TEXT: Final = 500
MAX_BODY_BYTES: Final = 8192
MAX_PENDING: Final = 20
LOGGER: Final = logging.getLogger(__name__)
KST: Final = timezone(timedelta(hours=9))
Reply = tuple[int, dict[str, object]]


def _error(status: int, code: str, message: str) -> Reply:
    return status, {"error": {"code": code, "message": message}}


_INVALID: Final = _error(400, "invalid_request", "요청 형식이 올바르지 않습니다.")
_CONFLICT: Final = _error(409, "request_conflict", "이미 사용된 요청 ID입니다.")
_UNAVAILABLE: Final = _error(503, "unavailable", "명령을 접수할 수 없습니다.")


def _log(event: str, outcome: str, message: str, request_id: str, event_id: str | None = None) -> None:
    level: int = logging.INFO if outcome in {"success", "pending"} else logging.WARNING
    entry: dict[str, str] = {
        "timestamp": datetime.now(KST).isoformat(timespec="milliseconds"),
        "level": logging.getLevelName(level), "component": "jetson", "module": "command_processor",
        "environment": os.environ.get("APP_ENV", "development"), "event": event,
        "message": message, "outcome": outcome, "request_id": request_id,
    }
    if event_id:
        entry["event_id"] = event_id
    LOGGER.log(level, json.dumps(entry, ensure_ascii=False))


class CommandProcessor:
    """HTTP 스레드마다 DB 연결을 열고 신규 커밋 후에만 notify를 호출한다."""

    def __init__(self, db_path: Path, notify: Callable[[str], None], *,
                 camera_session: Callable[[], str | None] | None = None,
                 walk_target: Callable[[], tuple[str, int] | None] | None = None) -> None:
        self._database: str = db_path.resolve().as_uri() + "?mode=rw"
        self._notify: Callable[[str], None] = notify
        self._camera_session = camera_session
        self._walk_target = walk_target

    def submit(self, request_id: object, text: object) -> Reply:
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            return _INVALID
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_TEXT:
            return _INVALID
        normalized: str = text.strip()
        try:
            normalized.encode("utf-8")
        except UnicodeEncodeError:
            return _INVALID

        accepted: Reply = 202, {"request_id": request_id}
        try:
            with closing(sqlite3.connect(self._database, uri=True, timeout=2)) as db, db:
                db.execute("PRAGMA foreign_keys = ON")
                db.row_factory = sqlite3.Row
                db.execute("BEGIN IMMEDIATE;")
                pet: sqlite3.Row | None = db.execute(
                    """SELECT p.pet_id FROM active_pet AS a JOIN pets AS p ON p.pet_id = a.pet_id
                       WHERE a.selection_id = 1 AND a.delete_yn = 'N' AND p.delete_yn = 'N';"""
                ).fetchone()
                if pet is None:
                    _log("chat_unavailable", "rejected", "활성 펫이 없습니다.", request_id)
                    return _UNAVAILABLE

                previous: sqlite3.Row | None = db.execute(
                    """SELECT event_id, pet_id, event_type, input_json, delete_yn
                       FROM game_events WHERE request_id = ?;""", (request_id,),
                ).fetchone()
                if previous is not None:
                    if (previous["delete_yn"] != "N" or previous["pet_id"] != pet["pet_id"]
                            or previous["event_type"] != "user_command"
                            or not self._matches(previous["input_json"], normalized)):
                        _log("chat_conflict", "rejected", "요청 ID 재사용을 거절했습니다.", request_id)
                        return _CONFLICT
                    _log("chat_duplicate", "success", "기존 접수를 확인했습니다.", request_id, previous["event_id"])
                    return accepted

                waiting: int = db.execute(
                    """SELECT COUNT(*) FROM game_events
                       WHERE event_type = 'user_command' AND request_id IS NOT NULL
                         AND execution_status = 'pending' AND delete_yn = 'N';"""
                ).fetchone()[0]
                if waiting >= MAX_PENDING:
                    _log("chat_queue_full", "rejected", "명령 대기열이 가득 찼습니다.", request_id)
                    return _UNAVAILABLE
                data = {"text": normalized}
                # 단독 기기 명령은 접수 시점의 BLE 연결에 한정한다.
                compact = "".join(normalized.split())
                if END_WALK.fullmatch(compact):
                    target = self._walk_target() if self._walk_target else None
                    if not target:
                        return _UNAVAILABLE
                    data.update(walk_session=target[0], finish_id=target[1])
                elif FEED_COMMAND.fullmatch(compact) or WALK_COMMAND.fullmatch(compact):
                    session_id = self._camera_session() if self._camera_session else None
                    if not session_id:
                        return _UNAVAILABLE
                    key = "walk_session" if WALK_COMMAND.fullmatch(compact) else "camera_session"
                    data[key] = session_id
                event_id: str = uuid4().hex
                db.execute(
                    """INSERT INTO game_events
                           (event_id, request_id, pet_id, event_type, input_json, execution_status)
                       VALUES (?, ?, ?, 'user_command', ?, 'pending');""",
                    (event_id, request_id, pet["pet_id"], json.dumps(data, ensure_ascii=False)),
                )
        except sqlite3.Error:
            _log("chat_write_failed", "failure", "명령을 저장할 수 없습니다.", request_id)
            return _UNAVAILABLE

        _log("chat_accepted", "pending", "명령을 접수했습니다.", request_id, event_id)
        try:
            self._notify(event_id)
        except Exception:
            # 커밋은 끝났다. 알림 유실 시 세션은 DB의 pending 행을 다시 확인한다.
            _log("chat_notify_failed", "failure", "세션에 대기 알림을 보내지 못했습니다.", request_id, event_id)
        return accepted

    @staticmethod
    def _matches(input_json: str, text: str) -> bool:
        try:
            payload: object = json.loads(input_json)
        except (ValueError, RecursionError):
            return False
        if not isinstance(payload, dict):
            return False
        # 이전 AIEventBridge가 저장한 모델 입력에는 user만 있다.
        original: object = payload.get("text", payload.get("user"))
        return isinstance(original, str) and original.strip() == text


def build_intake_handler(processor: CommandProcessor, *,
                         food_photo: Callable[[str], bytes | None] | None = None,
                         max_body_bytes: int = MAX_BODY_BYTES) -> type[BaseHTTPRequestHandler]:
    """세션 인증·CSRF 검증을 거친 Flask의 내부 요청만 전용망에서 받는다."""

    class CommandIntakeHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            match = re.fullmatch(r"/food-photo/([0-9a-f]{32})", self.path)
            jpeg = food_photo(match[1]) if match and food_photo else None
            if not jpeg:
                self._reply(*_error(404, "not_found", "사진이 없습니다."))
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpeg)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(jpeg)

        def do_POST(self) -> None:
            if self.path != "/chat":
                self._reply(*_error(404, "not_found", "요청을 찾을 수 없습니다."))
                return
            if self.headers.get_content_type() != "application/json":
                self._reply(*_error(415, "unsupported_media_type", "JSON 요청이 필요합니다."))
                return
            try:
                length: int = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= max_body_bytes:
                    raise ValueError
                data: bytes = self.rfile.read(length)
                if len(data) != length:
                    raise ValueError
                payload: object = json.loads(data.decode("utf-8"))
            except (ValueError, OSError, RecursionError):
                self._reply(*_INVALID)
                return
            if not isinstance(payload, dict) or set(payload) != {"request_id", "text"}:
                self._reply(*_INVALID)
                return
            self._reply(*processor.submit(payload["request_id"], payload["text"]))

        def _reply(self, status: int, body: dict[str, object]) -> None:
            data: bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: object) -> None:
            return

    return CommandIntakeHandler


def make_server(processor: CommandProcessor, host: str = "command-intake",
                port: int = 8100, *, food_photo: Callable[[str], bytes | None] | None = None) -> ThreadingHTTPServer:
    """런타임 담당이 기존 세션과 함께 시작·종료할 내부 접수 서버를 생성한다."""
    return ThreadingHTTPServer((host, port), build_intake_handler(processor, food_photo=food_photo))
