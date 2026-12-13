"""오프라인 대시보드. 실행: python -m dashboard.server → http://localhost:8000"""
import json
import os
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from edge import config

PAGE = Path(__file__).with_name("index.html")
data = {"state": {}, "report": deque(maxlen=30), "log": deque(maxlen=30)}
client = None


def on_message(_c, _u, msg):
    try:
        value = json.loads(msg.payload)
    except ValueError:
        return
    topic = msg.topic.split("/")[-1]
    if topic == "state":
        data["state"] = value
    elif topic in ("report", "log"):
        data[topic].appendleft(value)


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body=b"", kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.reply(200, PAGE.read_bytes(), "text/html")
        elif self.path == "/api":
            out = {k: list(v) if isinstance(v, deque) else v for k, v in data.items()}
            self.reply(200, json.dumps(out, ensure_ascii=False).encode())
        else:
            self.reply(404)

    def do_POST(self):
        # JSON 형식만 받아 다른 사이트의 단순 폼 전송을 막는다.
        size = int(self.headers.get("Content-Length") or 0)
        if self.path != "/api/say" or size > 2000 or self.headers.get("Content-Type") != "application/json":
            return self.reply(400)
        try:
            text = json.loads(self.rfile.read(size))["text"]
        except (ValueError, KeyError, TypeError):
            return self.reply(400)
        if not isinstance(text, str) or not text.strip() or client is None:
            return self.reply(400)
        client.publish("boodi/say", text.strip()[:200], 1)
        self.reply(200, b"{}")

    def log_message(self, *_):
        pass


def main():
    global client
    import paho.mqtt.client as mqtt
    config.load_env()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if os.getenv("MQTT_USERNAME"):
        client.username_pw_set(os.environ["MQTT_USERNAME"], os.getenv("MQTT_PASSWORD"))
    client.on_connect = lambda c, *_: c.subscribe("boodi/#", 1)
    client.on_message = on_message
    client.connect_async(os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "1883")))
    client.loop_start()
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()


if __name__ == "__main__":
    main()
