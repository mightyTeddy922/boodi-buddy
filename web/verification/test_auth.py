import os
import unittest
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from time import time
from unittest.mock import patch

from flask import Flask
from werkzeug.security import generate_password_hash

from auth import load_auth_settings, persist_auth_settings, register_auth


class AuthTest(unittest.TestCase):
    def setUp(self) -> None:
        self.password = token_urlsafe(18)
        self.settings = {
            "username": "test-user",
            "password_hash": generate_password_hash(self.password, method="scrypt"),
            "session_key": token_urlsafe(32),
            "session_seconds": 30,
            "login_window_seconds": 60,
            "login_ip_limit": 2,
            "login_account_limit": 3,
            "mqtt_url": "ws://127.0.0.1:19001/mqtt",
            "mqtt_password": token_urlsafe(16),
        }
        app = Flask(__name__)
        app.testing = True
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings_path = Path(directory.name) / "account.json"
        persist_auth_settings(self.settings_path, self.settings)
        register_auth(app, self.settings, path=self.settings_path)
        self.app = app
        self.client = app.test_client()

    def login(self, token: str, password: str | None = None, address: str = "127.0.0.1"):
        return self.client.post(
            "/api/login",
            json={"username": self.settings["username"], "password": self.password if password is None else password},
            headers={"X-CSRF-Token": token},
            environ_overrides={"REMOTE_ADDR": address},
        )

    def test_pi_demo_session_does_not_disclose_local_mqtt_credentials(self) -> None:
        app = Flask(__name__)
        with patch.dict(os.environ, APP_ENV="development", PI_DEMO_MQTT_HOST="192.168.137.201"):
            register_auth(app, self.settings, path=self.settings_path)
        self.client = app.test_client()
        initial = self.client.get("/api/session").json
        self.assertNotIn("mqtt", initial)
        self.assertEqual(self.login(initial["csrf_token"]).status_code, 200)
        self.assertEqual(self.client.get("/api/session").json["mqtt"], {
            "url": "ws://192.168.137.201:9001/mqtt", "anonymous": True,
        })
        self.assertEqual(load_auth_settings(self.settings_path), self.settings)

    def test_pi_demo_rejects_invalid_web_configuration(self) -> None:
        for env, host in (("production", "192.168.137.201"), ("development", "203.0.113.1"),
                          ("development", "127.0.0.1"), ("development", "not-an-ip")):
            with self.subTest(env=env, host=host), patch.dict(os.environ, APP_ENV=env, PI_DEMO_MQTT_HOST=host):
                with self.assertRaises(ValueError):
                    register_auth(Flask(__name__), self.settings, path=self.settings_path)

    def test_session_csrf_rotation_mqtt_and_logout(self) -> None:
        first = self.client.get("/api/session")
        self.assertEqual(first.headers["Cache-Control"], "no-store")
        self.assertEqual(set(first.json), {"authenticated", "csrf_token"})
        self.assertFalse(first.json["authenticated"])
        self.assertEqual(self.client.post("/api/logout").status_code, 401)
        token = first.json["csrf_token"]
        self.assertEqual(self.login("incorrect-csrf-token").status_code, 403)
        signed_in = self.login(token)
        self.assertEqual(signed_in.status_code, 200)
        cookie = signed_in.headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertIn("Path=/", cookie)
        second = self.client.get("/api/session")
        self.assertTrue(second.json["authenticated"])
        self.assertEqual(second.json["mqtt"]["username"], "boodi_web")
        self.assertEqual(second.json["mqtt"]["password"], self.settings["mqtt_password"])
        new_token = second.json["csrf_token"]
        self.assertNotEqual(token, new_token)
        invalid = self.client.post("/api/logout", headers={"X-CSRF-Token": token})
        self.assertEqual(invalid.status_code, 403)
        logged_out = self.client.post("/api/logout", headers={"X-CSRF-Token": new_token})
        self.assertEqual(logged_out.status_code, 204)
        self.assertEqual(logged_out.data, b"")
        self.assertFalse(self.client.get("/api/session").json["authenticated"])

    def test_invalid_payload_and_absolute_expiry(self) -> None:
        token = self.client.get("/api/session").json["csrf_token"]
        headers = {"X-CSRF-Token": token}
        self.assertEqual(self.client.post("/api/login", headers=headers).status_code, 415)
        self.assertEqual(self.client.post("/api/login", headers=headers, json=[]).status_code, 400)
        self.assertEqual(self.login(token, password="\ud800").status_code, 400)
        self.assertEqual(self.login(token, password="x" * 4096).status_code, 400)
        self.assertEqual(self.login(token).status_code, 200)
        with patch("auth.time", return_value=time() + 31):
            self.assertEqual(self.client.post("/api/logout").status_code, 401)
            self.assertFalse(self.client.get("/api/session").json["authenticated"])

    def test_ip_and_account_limits(self) -> None:
        token = self.client.get("/api/session").json["csrf_token"]
        for _ in range(2):
            self.assertEqual(self.login(token, "wrong").status_code, 401)
        self.assertEqual(self.login(token).status_code, 429)
        self.assertEqual(self.login(token, "wrong", "127.0.0.2").status_code, 401)
        self.assertEqual(self.login(token, address="127.0.0.3").status_code, 429)
        with patch("auth.monotonic", return_value=1000000000):
            self.assertEqual(self.login(token).status_code, 200)

    def test_missing_configuration(self) -> None:
        app = Flask(__name__)
        register_auth(app, None)
        response = app.test_client().get("/api/session")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_password_change_revokes_existing_sessions(self) -> None:
        payload = {"current_password": self.password, "new_password": token_urlsafe(18)}
        payload["new_password_confirmation"] = payload["new_password"]
        endpoint = "/api/password"
        self.assertEqual(self.client.post(endpoint, json=payload).status_code, 401)
        token = self.client.get("/api/session").json["csrf_token"]
        self.assertEqual(self.login(token).status_code, 200)
        other = self.app.test_client()
        other_token = other.get("/api/session").json["csrf_token"]
        self.assertEqual(other.post("/api/login", json={
            "username": self.settings["username"], "password": self.password,
        }, headers={"X-CSRF-Token": other_token}).status_code, 200)
        token = self.client.get("/api/session").json["csrf_token"]
        headers = {"X-CSRF-Token": token, "Origin": "http://localhost"}
        self.assertEqual(self.client.post(endpoint, json=payload, headers={
            **headers, "Origin": "http://outside.example",
        }).status_code, 403)
        self.assertEqual(self.client.post(endpoint, json=payload, headers={
            **headers, "X-CSRF-Token": "incorrect",
        }).status_code, 403)
        self.assertEqual(self.client.post(endpoint, json={
            **payload, "new_password_confirmation": "different",
        }, headers=headers).status_code, 400)
        wrong = self.client.post(endpoint, json={**payload, "current_password": "incorrect"}, headers=headers)
        self.assertEqual(wrong.json["error"]["code"], "invalid_current_password")
        self.assertEqual(self.client.post(endpoint, json=payload, headers=headers).status_code, 204)
        self.assertFalse(self.client.get("/api/session").json["authenticated"])
        self.assertFalse(other.get("/api/session").json["authenticated"])
        token = self.client.get("/api/session").json["csrf_token"]
        self.assertEqual(self.login(token, self.password).status_code, 401)
        self.assertEqual(self.login(token, payload["new_password"]).status_code, 200)
        updated = load_auth_settings(self.settings_path)
        self.assertNotEqual(updated["session_key"], self.settings["session_key"])
        self.assertEqual(updated["mqtt_password"], self.settings["mqtt_password"])


if __name__ == "__main__":
    unittest.main()
