"""Flask의 인증 경계부터 내부 HTTP 접수·조회까지 임시 SQLite에서 검증한다."""

import json
import sqlite3
import unittest
from contextlib import closing
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from flask import Flask
from werkzeug.security import generate_password_hash

from auth import register_auth
from game_api import game_api
from jetson import game_data
from jetson.command_processor import CommandProcessor, make_server

SQL = Path(__file__).resolve().parents[2] / "docs/specifications"


class ChatTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "chat.db"
        with closing(sqlite3.connect(self.path)) as db:
            for filename in ("ddl.sql", "seed-dev.sql"):
                db.executescript((SQL / filename).read_text(encoding="utf-8"))

        self.password = token_urlsafe(20)
        app = Flask(__name__)
        app.testing = True
        register_auth(app, {
            "username": "test-user", "password_hash": generate_password_hash(self.password),
            "session_key": token_urlsafe(32), "session_seconds": 60, "login_window_seconds": 60,
            "login_ip_limit": 2, "login_account_limit": 3, "mqtt_password": token_urlsafe(16),
            "mqtt_url": "ws://127.0.0.1:19001/mqtt",
        }, path=self.path.with_name("account.json"))
        app.register_blueprint(game_api)
        self.client = app.test_client()
        self.payload = {"request_id": "test_req-1", "text": " 재워줘 "}
        self.result_url = "/api/chat/test_req-1"
        self.notified: list[str] = []

    def login(self) -> dict[str, str]:
        token = self.client.get("/api/session").json["csrf_token"]
        response = self.client.post("/api/login", json={"username": "test-user", "password": self.password},
                                    headers={"X-CSRF-Token": token})
        self.assertEqual(response.status_code, 200)
        return {"X-CSRF-Token": self.client.get("/api/session").json["csrf_token"]}

    def start_servers(self, food_photo=None) -> None:
        database = patch.object(game_data, "DATABASE", self.path.as_uri() + "?mode=ro")
        database.start()
        self.addCleanup(database.stop)
        self.intake = make_server(CommandProcessor(self.path, self.notified.append), "127.0.0.1", 0,
                                  food_photo=food_photo)
        servers = {
            ("command-intake", 8100): self.intake,
            ("game-data", 8000): ThreadingHTTPServer(("127.0.0.1", 0), game_data.GameDataHandler),
        }
        for server in servers.values():
            thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
            thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(thread.join, 2)
            self.addCleanup(server.shutdown)

        def connect(host: str, port: int, timeout: int) -> HTTPConnection:
            return HTTPConnection(*servers[host, port].server_address, timeout=timeout)

        route = patch("game_api.HTTPConnection", side_effect=connect)
        route.start()
        self.addCleanup(route.stop)

    def update(self, sql: str, parameters: tuple = ()) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(sql, parameters)

    @patch("game_api.HTTPConnection")
    def test_auth_csrf_and_invalid_requests_never_reach_jetson(self, connection) -> None:
        self.assertEqual(self.client.post("/api/chat", json=self.payload).status_code, 401)
        self.assertEqual(self.client.get(self.result_url).status_code, 401)
        headers = self.login()
        self.assertEqual(self.client.post("/api/chat", json=self.payload).status_code, 403)
        self.assertEqual(self.client.post("/api/chat", data="bad", headers=headers).status_code, 415)
        for payload in ([], {}, {**self.payload, "pet_id": 2}, {**self.payload, "request_id": "bad id"},
                        {**self.payload, "text": "\ud800"}, {**self.payload, "text": " "},
                        {**self.payload, "text": "x" * 501}, {**self.payload, "text": "a" * 8192}):
            self.assertEqual(self.client.post("/api/chat", json=payload, headers=headers).status_code, 400)
        self.assertEqual(self.client.get("/api/chat/bad%20id").status_code, 404)
        connection.assert_not_called()

    def test_feed_message_requires_authentication_and_ready_session(self) -> None:
        self.start_servers()
        payload = {**self.payload, "text": "밥주기"}
        self.assertEqual(self.client.post("/api/chat", json=payload).status_code, 401)
        headers = self.login()
        self.assertEqual(self.client.post("/api/chat", json=payload).status_code, 403)
        for value in (True, False, "true", 1, None):
            bad = {**payload, "capture_food": value}
            self.assertEqual(self.client.post("/api/chat", json=bad, headers=headers).status_code, 400)
        self.assertEqual(self.client.post("/api/chat", json=payload, headers=headers).status_code, 503)
        self.assertFalse(self.notified)

    def test_post_and_poll_without_mqtt(self) -> None:
        self.start_servers()
        headers = self.login()
        for _ in range(2):
            response = self.client.post("/api/chat", json=self.payload, headers=headers)
            self.assertEqual((response.status_code, response.json), (202, {"request_id": "test_req-1"}))
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(len(self.notified), 1)
        for status in ("pending", "processing"):
            if status == "processing":
                self.update("UPDATE game_events SET execution_status = 'processing' WHERE event_id = ?;",
                            (self.notified[0],))
            response = self.client.get(self.result_url)
            self.assertEqual(response.status_code, 202)
            self.assertEqual(response.json, {"request_id": "test_req-1", "execution_status": status})

        # AI 담당이 저장할 최종 행을 가정한다. 실제 LLM·BLE·MQTT 실행 검증은 별도다.
        for status, report in (("success", "잘게!"), ("failed", "실행 실패"), ("unknown", "응답 미확인")):
            self.update("UPDATE game_events SET execution_status = ?, report_text = ? WHERE event_id = ?;",
                        (status, report, self.notified[0]))
            response = self.client.get(self.result_url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(response.json, {"request_id": "test_req-1", "event_id": self.notified[0],
                                             "text": report, "execution_status": status})
            self.assertEqual(self.client.post("/api/chat", json=self.payload, headers=headers).status_code, 202)
        self.assertEqual(len(self.notified), 1)

    def test_conflicts_deleted_and_inactive_pet(self) -> None:
        self.start_servers()
        headers = self.login()
        self.assertEqual(self.client.get(self.result_url).status_code, 404)
        self.assertEqual(self.client.post("/api/chat", json=self.payload, headers=headers).status_code, 202)
        changed = self.client.post("/api/chat", json={**self.payload, "text": "깨워줘"}, headers=headers)
        self.assertEqual((changed.status_code, changed.json["error"]["code"]), (409, "request_conflict"))
        self.update("UPDATE active_pet SET pet_id = (SELECT MAX(pet_id) FROM pets);")
        self.assertEqual(self.client.get(self.result_url).status_code, 404)
        self.assertEqual(self.client.post("/api/chat", json=self.payload, headers=headers).status_code, 409)
        self.update("UPDATE active_pet SET pet_id = (SELECT MIN(pet_id) FROM pets);")
        self.update("UPDATE game_events SET delete_yn = 'Y';")
        self.assertEqual(self.client.get(self.result_url).status_code, 404)
        self.assertEqual(self.client.post("/api/chat", json=self.payload, headers=headers).status_code, 409)
        self.update("UPDATE active_pet SET delete_yn = 'Y';")
        self.assertEqual(self.client.post("/api/chat", json=self.payload, headers=headers).status_code, 503)
        self.assertEqual(self.client.get(self.result_url).status_code, 503)
        self.assertEqual(len(self.notified), 1)

    def test_photo_only_for_authenticated_current_capture(self) -> None:
        key = "a" * 32
        url = "/api/food-photo/" + key
        photos = {key: b"\xff\xd8\xffimage\xff\xd9"}
        self.start_servers(photos.get)
        self.assertEqual(self.client.get(url).status_code, 401)
        self.login()
        response = self.client.get(url)
        self.assertEqual((response.status_code, response.content_type, response.data),
                         (200, "image/jpeg", photos[key]))
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(self.client.get(url + "X").status_code, 404)
        photos[key] = b"bad data"
        self.assertEqual(self.client.get(url).status_code, 503)
        photos.clear()
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertFalse(self.notified)

    def test_internal_http_rejects_invalid_requests(self) -> None:
        self.start_servers()
        for path, media, data, expected in (
            ("/other", "application/json", b"{}", 404), ("/chat", "text/plain", b"{}", 415),
            ("/chat", "application/json", b"\xff", 400), ("/chat", "application/json", b"x" * 8193, 400),
            ("/chat", "application/json", json.dumps({**self.payload, "command": 1}).encode(), 400),
        ):
            with closing(HTTPConnection(*self.intake.server_address, timeout=3)) as connection:
                connection.request("POST", path, data, {"Content-Type": media})
                self.assertEqual(connection.getresponse().status, expected)
        self.assertFalse(self.notified)

    @patch("game_api.HTTPConnection")
    def test_unavailable_wrong_reply_and_forwarded_fields(self, connection) -> None:
        headers = self.login()
        upstream = connection.return_value
        response = upstream.getresponse.return_value
        response.status = 202
        response.headers.get_content_type.return_value = "application/json"
        response.read.return_value = b'{"request_id":"wrong"}'
        self.assertEqual(self.client.post("/api/chat", json=self.payload, headers=headers).status_code, 503)
        method, path, data, forwarded = upstream.request.call_args.args
        self.assertEqual((method, path, forwarded), ("POST", "/chat", {"Content-Type": "application/json"}))
        self.assertEqual(json.loads(data), {"request_id": "test_req-1", "text": "재워줘"})
        upstream.request.side_effect = ConnectionRefusedError
        self.assertEqual(self.client.post("/api/chat", json=self.payload, headers=headers).status_code, 503)
        self.assertEqual(upstream.request.call_count, 2)
