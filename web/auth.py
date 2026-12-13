import json
import logging
import os
from collections import deque
from datetime import datetime, timedelta, timezone
from hmac import compare_digest
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from tempfile import TemporaryDirectory
from time import monotonic, time
from urllib.parse import urlsplit

from flask import Blueprint, Flask, Response, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import check_password_hash, generate_password_hash

AUTH_FILE = Path("/app/config/auth/account.json")
KST = timezone(timedelta(hours=9))
AUTH_LOGGER = logging.Logger("boodi.flask_auth", level=logging.INFO)
AUTH_LOGGER.addHandler(logging.StreamHandler())
ERRORS = {
    "unauthenticated": "로그인이 필요하거나 계정 정보가 올바르지 않습니다.",
    "csrf_invalid": "보안 토큰이 일치하지 않습니다.",
    "forbidden": "최초 계정 설정은 로컬 웹에서만 할 수 있습니다.",
    "account_exists": "계정이 이미 설정되어 있습니다.",
    "invalid_origin": "같은 웹 주소에서 다시 시도해 주세요.",
    "invalid_current_password": "현재 비밀번호가 올바르지 않습니다.",
    "invalid_request": "로그인 요청 형식이 올바르지 않습니다.",
    "unsupported_media_type": "JSON 요청이 필요합니다.",
    "rate_limited": "로그인 시도가 너무 많습니다. 잠시 후 다시 시도해 주세요.",
    "unavailable": "서버에 로그인 설정이 준비되지 않았습니다.",
}


def auth_error(status: int, code: str) -> tuple[dict, int]:
    return {"error": {"code": code, "message": ERRORS[code]}}, status


def load_auth_settings(path: Path = AUTH_FILE) -> dict | None:
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise RuntimeError("인증 설정 파일을 읽을 수 없습니다.") from None

    validate_auth_settings(settings)
    return settings


def validate_auth_settings(settings: dict) -> None:
    try:
        fields = ("username", "password_hash", "session_key")
        if not all(isinstance(settings[key], str) and settings[key] for key in fields):
            raise ValueError
        limits = ("session_seconds", "login_window_seconds", "login_ip_limit", "login_account_limit")
        if not all(type(settings[key]) is int and settings[key] > 0 for key in limits):
            raise ValueError
        if len(settings["session_key"]) < 32 or not settings["password_hash"].startswith("scrypt:"):
            raise ValueError
        if "mqtt_url" in settings or "mqtt_password" in settings:
            if not all(isinstance(settings[key], str) and settings[key] for key in
                       ("mqtt_url", "mqtt_password")):
                raise ValueError
            address = urlsplit(settings["mqtt_url"])
            if (address.scheme not in {"ws", "wss"} or not address.hostname or address.username
                    or address.path != "/mqtt" or address.query or address.fragment):
                raise ValueError
    except (KeyError, TypeError, ValueError):
        raise RuntimeError("인증 설정 값의 형식이 올바르지 않습니다.") from None


def write_account(
    path: Path, username: str, password: str, mqtt_url: str = "", mqtt_password: str = ""
) -> dict:
    settings = {
        "username": username,
        "password_hash": generate_password_hash(password, method="scrypt"),
        "session_key": token_urlsafe(32),
        "session_seconds": 8 * 60 * 60,
        "login_window_seconds": 60,
        "login_ip_limit": 5,
        "login_account_limit": 5,
    }
    if mqtt_url or mqtt_password:
        settings.update(mqtt_url=mqtt_url, mqtt_password=mqtt_password)
    persist_auth_settings(path, settings)
    return settings


def persist_auth_settings(path: Path, settings: dict, *, replace: bool = False) -> None:
    validate_auth_settings(settings)
    with TemporaryDirectory(dir=path.parent) as directory:
        staged = Path(directory) / path.name
        staged.touch(mode=0o600, exist_ok=False)
        staged.write_text(json.dumps(settings, ensure_ascii=False), encoding="utf-8")
        if replace:
            staged.replace(path)
        else:
            path.hardlink_to(staged)


def csrf_matches() -> bool:
    expected = session.get("csrf_token")
    provided = request.headers.get("X-CSRF-Token", "")
    return isinstance(expected, str) and compare_digest(expected.encode(), provided.encode())


def is_authenticated() -> bool:
    expires_at = session.get("expires_at")
    if isinstance(expires_at, (float, int)):
        if time() < expires_at:
            return True
        session.clear()
    return False


def register_auth(
    app: Flask, settings: dict | None, *, path: Path = AUTH_FILE, setup_hosts: frozenset[str] = frozenset()
) -> None:
    auth = Blueprint("auth", __name__, url_prefix="/api")
    demo_host = os.environ.get("PI_DEMO_MQTT_HOST")
    if demo_host is not None:
        address = IPv4Address(demo_host)
        networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        if (os.environ.get("APP_ENV") != "development"
                or not any(address in IPv4Network(net) for net in networks)):
            raise ValueError("Pi 시연은 개발 환경의 팀 전용망에서만 실행하세요.")
    failures: deque[tuple[float, str]] = deque()
    lock = Lock()

    def rate_limited(source: str) -> bool:
        cutoff = monotonic() - settings["login_window_seconds"]
        while failures and failures[0][0] <= cutoff:
            failures.popleft()
        ip_failures = sum(address == source for _, address in failures)
        return ip_failures >= settings["login_ip_limit"] or len(failures) >= settings["login_account_limit"]

    app.config.update(
        SECRET_KEY=settings["session_key"] if settings is not None else token_urlsafe(32),
        SESSION_COOKIE_NAME="boodi_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_PATH="/",
        SESSION_REFRESH_EACH_REQUEST=False,
    )
    if settings is not None:
        app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(seconds=settings["session_seconds"])

    @auth.before_request
    def require_configuration() -> tuple[dict, int] | None:
        if settings is None:
            if request.endpoint == "auth.setup":
                return None
            if request.endpoint == "auth.read_session" and request.host in setup_hosts:
                return None
            return auth_error(503, "unavailable")
        return None

    @auth.after_request
    def protect_auth_response(response: Response) -> Response:
        response.headers["Cache-Control"] = "no-store"
        if request.endpoint in {"auth.setup", "auth.login", "auth.logout", "auth.change_password"}:
            success = response.status_code < 400
            entry = {
                "timestamp": datetime.now(KST).isoformat(timespec="milliseconds"),
                "level": "INFO" if success else "WARNING",
                "component": "web",
                "module": "flask_auth",
                "event": request.endpoint.split(".")[1],
                "message": "인증 요청 처리",
                "environment": os.environ.get("APP_ENV", "development"),
                "outcome": "success" if success else "rejected",
                "details": {"http_status": response.status_code},
            }
            level = logging.INFO if success else logging.WARNING
            AUTH_LOGGER.log(level, json.dumps(entry, ensure_ascii=False))
        return response

    @auth.get("/session")
    def read_session() -> dict:
        authenticated = is_authenticated()
        if "csrf_token" not in session:
            session["csrf_token"] = token_urlsafe(32)
        result = {"authenticated": authenticated, "csrf_token": session["csrf_token"]}
        if settings is None:
            result["setup_required"] = True
        if authenticated and demo_host is not None:
            result["mqtt"] = {"url": f"ws://{demo_host}:9001/mqtt", "anonymous": True}
        elif authenticated and settings is not None and "mqtt_url" in settings:
            result["mqtt"] = {
                "url": settings["mqtt_url"],
                "username": "boodi_web",
                "password": settings["mqtt_password"],
            }
        return result

    @auth.post("/setup")
    def setup() -> tuple[dict, int]:
        nonlocal settings
        if request.host not in setup_hosts or request.headers.get("Origin") != f"http://{request.host}":
            return auth_error(403, "forbidden")
        with lock:
            if settings is not None or path.exists():
                return auth_error(409, "account_exists")
            if not csrf_matches():
                return auth_error(403, "csrf_invalid")
            if not request.is_json:
                return auth_error(415, "unsupported_media_type")
            request.max_content_length = 4096
            try:
                payload = request.get_json(silent=True)
            except RequestEntityTooLarge:
                return auth_error(400, "invalid_request")
            if not isinstance(payload, dict):
                return auth_error(400, "invalid_request")
            username, password = payload.get("username"), payload.get("password")
            if not isinstance(username, str) or not isinstance(password, str):
                return auth_error(400, "invalid_request")
            username = username.strip()
            if not 1 <= len(username) <= 64 or not 8 <= len(password) <= 128:
                return auth_error(400, "invalid_request")
            if password != payload.get("password_confirmation"):
                return auth_error(400, "invalid_request")
            try:
                username.encode()
                password.encode()
                created = write_account(path, username, password)
            except UnicodeEncodeError:
                return auth_error(400, "invalid_request")
            except FileExistsError:
                return auth_error(409, "account_exists")
            except OSError:
                return auth_error(503, "unavailable")
            session.clear()
            settings = created
            app.config.update(
                SECRET_KEY=created["session_key"],
                PERMANENT_SESSION_LIFETIME=timedelta(seconds=created["session_seconds"]),
            )
        return {"created": True}, 201

    @auth.post("/login")
    def login() -> tuple[dict, int]:
        if not csrf_matches():
            return auth_error(403, "csrf_invalid")
        if not request.is_json:
            return auth_error(415, "unsupported_media_type")
        request.max_content_length = 4096
        try:
            payload = request.get_json(silent=True)
        except RequestEntityTooLarge:
            return auth_error(400, "invalid_request")
        if not isinstance(payload, dict):
            return auth_error(400, "invalid_request")
        username, password = payload.get("username"), payload.get("password")
        if not isinstance(username, str) or not username or not isinstance(password, str) or not password:
            return auth_error(400, "invalid_request")
        try:
            encoded_username = username.encode()
            password.encode()
        except UnicodeEncodeError:
            return auth_error(400, "invalid_request")

        source = request.remote_addr or ""
        with lock:
            if rate_limited(source):
                return auth_error(429, "rate_limited")
            password_ok = check_password_hash(settings["password_hash"], password)
            username_ok = compare_digest(settings["username"].encode(), encoded_username)
            if not (password_ok and username_ok):
                failures.append((monotonic(), source))
                return auth_error(401, "unauthenticated")

        session.clear()
        session.permanent = True
        session.update(expires_at=time() + settings["session_seconds"], csrf_token=token_urlsafe(32))
        return {"authenticated": True}, 200

    @auth.post("/logout")
    def logout() -> tuple[str, int] | tuple[dict, int]:
        if not is_authenticated():
            return auth_error(401, "unauthenticated")
        if not csrf_matches():
            return auth_error(403, "csrf_invalid")
        session.clear()
        return "", 204

    @auth.post("/password")
    def change_password() -> tuple[str, int] | tuple[dict, int]:
        nonlocal settings
        if not is_authenticated():
            return auth_error(401, "unauthenticated")
        if request.headers.get("Origin") != request.host_url.rstrip("/"):
            return auth_error(403, "invalid_origin")
        if not csrf_matches():
            return auth_error(403, "csrf_invalid")
        if not request.is_json:
            return auth_error(415, "unsupported_media_type")
        request.max_content_length = 4096
        try:
            payload = request.get_json(silent=True)
        except RequestEntityTooLarge:
            return auth_error(400, "invalid_request")
        if not isinstance(payload, dict):
            return auth_error(400, "invalid_request")
        current = payload.get("current_password")
        new = payload.get("new_password")
        if (not isinstance(current, str) or not 1 <= len(current) <= 128
                or not isinstance(new, str) or not 8 <= len(new) <= 128
                or new == current or new != payload.get("new_password_confirmation")):
            return auth_error(400, "invalid_request")
        try:
            current.encode()
            new.encode()
        except UnicodeEncodeError:
            return auth_error(400, "invalid_request")
        source = request.remote_addr or ""
        with lock:
            if rate_limited(source):
                return auth_error(429, "rate_limited")
            if not check_password_hash(settings["password_hash"], current):
                failures.append((monotonic(), source))
                return auth_error(403, "invalid_current_password")
            updated = dict(settings, password_hash=generate_password_hash(new, method="scrypt"),
                           session_key=token_urlsafe(32))
            try:
                persist_auth_settings(path, updated, replace=True)
            except OSError:
                return auth_error(503, "unavailable")
            settings = updated
            app.config["SECRET_KEY"] = updated["session_key"]
            failures.clear()
            session.clear()
        return "", 204

    app.register_blueprint(auth)
