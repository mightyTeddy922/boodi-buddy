import json
import os
import re
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from flask import Blueprint, Response, request
from werkzeug.exceptions import RequestEntityTooLarge

from auth import csrf_matches, is_authenticated

REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
MAX_RESPONSE_BYTES = 1048576
game_api = Blueprint("game_api", __name__, url_prefix="/api")

ERRORS = {
    400: ("invalid_request", "요청 형식이 올바르지 않습니다."),
    401: ("unauthenticated", "로그인이 필요합니다."),
    403: ("csrf_invalid", "보안 토큰이 일치하지 않습니다."),
    404: ("not_found", "요청을 찾을 수 없습니다."),
    409: ("walk_pending", "산책을 끝내고 정산한 뒤 캐릭터를 바꿀 수 있습니다."),
    415: ("unsupported_media_type", "JSON 요청이 필요합니다."),
    503: ("unavailable", "게임 데이터 또는 명령 처리기가 준비되지 않았습니다."),
}


def error(status: int) -> tuple[dict, int]:
    code, message = ERRORS[status]
    return {"error": {"code": code, "message": message}}, status


@game_api.before_request
def authorize() -> tuple[dict, int] | None:
    if not is_authenticated():
        return error(401)
    if request.method == "POST" and not csrf_matches():
        return error(403)
    return None


@game_api.after_request
def disable_cache(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    return response


def fetch_game_data(path: str) -> tuple[dict, int]:
    connection = HTTPConnection("game-data", port=8000, timeout=3)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        if response.status in {400, 404, 503}:
            return error(response.status)
        if response.status not in {200, 202}:
            return error(503)
        body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            return error(503)
        payload = json.loads(body)
        if not isinstance(payload, dict):
            return error(503)
        return payload, response.status
    except (HTTPException, OSError, ValueError):
        return error(503)
    finally:
        connection.close()


@game_api.get("/state")
def read_state() -> tuple[dict, int]:
    payload, status = fetch_game_data("/state")
    if status == 200:
        payload["pet_selection_available"] = bool(pet_control_path())
    return payload, status


@game_api.get("/food-photo/<photo_id>")
def read_food_photo(photo_id: str) -> Response | tuple[dict, int]:
    """인증한 브라우저가 현재 BLE 세션의 사진만 조회하게 한다."""
    if not re.fullmatch(r"[0-9a-f]{32}", photo_id):
        return error(404)
    connection = HTTPConnection("command-intake", port=8100, timeout=2)
    try:
        connection.request("GET", f"/food-photo/{photo_id}")
        reply = connection.getresponse()
        if reply.status == 404:
            return error(404)
        if reply.status != 200 or reply.getheader("Content-Type") != "image/jpeg":
            return error(503)
        limit = 128 * 1024
        jpeg = reply.read(limit + 1)
        if len(jpeg) > limit or not jpeg.startswith(b"\xff\xd8\xff") or not jpeg.endswith(b"\xff\xd9"):
            return error(503)
        return Response(jpeg, mimetype="image/jpeg", headers={
            "X-Content-Type-Options": "nosniff", "Cross-Origin-Resource-Policy": "same-origin",
        })
    except (HTTPException, OSError):
        return error(503)
    finally:
        connection.close()


def pet_control_path() -> str | None:
    if os.environ.get("APP_ENV") in {"development", "test"}:
        return os.environ.get("SIM_PET_CONTROL_KEY_FILE")
    return None


@game_api.post("/pets/active")
def select_pet() -> tuple[str, int] | tuple[dict, int]:
    key_path = pet_control_path()
    if not key_path:
        return error(503)
    if request.headers.get("Origin") != request.host_url.rstrip("/"):
        return error(403)
    if not request.is_json:
        return error(415)
    request.max_content_length = 4096
    try:
        body = request.get_json(silent=True)
    except RequestEntityTooLarge:
        return error(400)
    pet_id = body.get("pet_id") if isinstance(body, dict) else None
    if type(pet_id) is not int or not 1 <= pet_id <= 2**53 - 1:
        return error(400)
    connection = HTTPConnection("pet-simulator", port=5100, timeout=4)
    try:
        key = Path(key_path).read_text(encoding="utf-8").strip()
        connection.request("POST", "/internal/active-pet", json.dumps({"pet_id": pet_id}), {
            "Content-Type": "application/json",
            "X-Pet-Control-Key": key,
        })
        response = connection.getresponse()
        if response.status == 204:
            return "", 204
        if response.status in {400, 409}:
            return error(response.status)
        return error(503)
    except (HTTPException, OSError, ValueError):
        return error(503)
    finally:
        connection.close()


@game_api.get("/history")
def read_history() -> tuple[dict, int]:
    limit = request.args.get("limit", "20")
    if not re.fullmatch(r"[1-9][0-9]?|100", limit):
        return error(400)
    return fetch_game_data(f"/history?limit={limit}")


@game_api.post("/chat")
def submit_chat() -> tuple[dict, int]:
    if not request.is_json:
        return error(415)
    request.max_content_length = 8192
    try:
        payload = request.get_json(silent=True)
    except (RequestEntityTooLarge, RecursionError):
        return error(400)
    if not isinstance(payload, dict) or set(payload) != {"request_id", "text"}:
        return error(400)
    identifier, text = payload.get("request_id"), payload.get("text")
    if not isinstance(identifier, str) or not REQUEST_ID.fullmatch(identifier):
        return error(400)
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 500:
        return error(400)
    try:
        body: bytes = json.dumps({"request_id": identifier, "text": text.strip()}, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        return error(400)

    connection: HTTPConnection = HTTPConnection("command-intake", port=8100, timeout=3)
    try:
        connection.request("POST", "/chat", body, {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status == 409:
            return {"error": {"code": "request_conflict", "message": "이미 사용된 요청 ID입니다."}}, 409
        if response.status in {400, 415, 503}:
            return error(response.status)
        if response.status != 202 or response.headers.get_content_type() != "application/json":
            return error(503)
        data: bytes = response.read(8193)
        if len(data) > 8192 or json.loads(data) != {"request_id": identifier}:
            return error(503)
        return {"request_id": identifier}, 202
    except (HTTPException, OSError, ValueError, RecursionError):
        return error(503)
    finally:
        connection.close()


@game_api.get("/chat/<request_id>")
def read_chat(request_id: str) -> tuple[dict, int]:
    if not REQUEST_ID.fullmatch(request_id):
        return error(404)
    return fetch_game_data(f"/chat/{request_id}")
