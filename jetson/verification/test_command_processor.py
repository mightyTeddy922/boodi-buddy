"""실물/GPU 없는 명령 처리기 검사. 기존 가상 Arduino 코덱·MockRuntime(Guard)·개발 DB 사용."""
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "simulator"))
from ble_codec import CommandCode, EventCode, parse_event
from arduino.device import VirtualArduino
from jetson.peer import VirtualJetson
from jetson.ai_bridge import AIEventBridge
from jetson.command_processor import CommandProcessor, FakeTransport, make_server
from llm.guard import Guard


class MockRuntime:
    """정확도 시험이 아님: Guard를 통해 명령 처리 경로만 확인한다."""
    version = "exp01"

    def __init__(self, calls=None, text="", error=None):
        self.guard = Guard(self.version)
        self.calls = calls or []
        self.text = text
        self.error = error
        self.count = 0

    def ask(self, situation):
        self.count += 1
        return self.guard.check(situation, self.calls, self.text, llm_error=self.error)


class CommandProcessorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "test.db"
        with closing(sqlite3.connect(self.path)) as db:
            for name in ("ddl.sql", "seed-dev.sql"):
                db.executescript((ROOT / "docs/specifications" / name).read_text(encoding="utf-8"))
        self.arduino = VirtualArduino(frozenset({1}))
        self.arduino.connected = True
        self.peer = VirtualJetson(frozenset({1}))
        self.published = []
        self.runtime = MockRuntime(calls=[{"name": "get_status", "arguments": {}}])
        self.bridge = AIEventBridge(self.path, self.runtime, allow_degraded=True)
        self.processor = CommandProcessor(self.bridge, self.send, self.publish)

    def send(self, code, args):
        packet = self.peer.command(CommandCode(int(code)), args)
        execution = self.arduino.receive(packet)
        if execution.packet is None:
            return "unknown"
        _, kind, ack = parse_event(execution.packet)
        self.assertEqual(kind, EventCode.EXEC_ACK)
        return "success" if ack[1] == 0 else "failed"

    def publish(self, topic, payload):
        self.published.append((topic, payload))

    def row(self, request_id):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            found = db.execute("SELECT * FROM game_events WHERE request_id=?", (request_id,)).fetchone()
            return dict(found) if found is not None else None

    def test_status_command_accepted(self):
        status, body = self.processor.submit("req-1", "기분 어때?")
        self.assertEqual(status, 202)
        self.assertEqual(body["request_id"], "req-1")
        self.assertEqual(body["execution_status"], "success")
        row = self.row("req-1")
        self.assertEqual(row["function_name"], "get_status")
        self.assertEqual(row["execution_status"], "success")
        self.assertEqual(self.runtime.count, 1)

    def test_duplicate_request_id_blocked(self):
        self.processor.submit("dup", "기분 어때?")
        status, body = self.processor.submit("dup", "또 물어봄")
        self.assertEqual(status, 202)
        self.assertEqual(body["request_id"], "dup")
        self.assertEqual(self.runtime.count, 1)  # 두 번째는 재실행하지 않는다

    def test_invalid_input_rejected(self):
        self.assertEqual(self.processor.submit("bad id!", "안녕")[0], 400)
        self.assertEqual(self.processor.submit("ok", "   ")[0], 400)
        self.assertEqual(self.processor.submit("ok", "x" * 501)[0], 400)
        self.assertEqual(self.processor.submit(123, "안녕")[0], 400)
        self.assertEqual(self.runtime.count, 0)

    def test_server_error_reports_failure(self):
        self.runtime.error = "timeout"
        status, body = self.processor.submit("err-1", "놀자")
        self.assertEqual(status, 202)
        self.assertEqual(body["execution_status"], "failed")
        row = self.row("err-1")
        self.assertEqual(row["execution_status"], "failed")
        self.assertIsNotNone(row["report_text"])  # 실패여도 시스템 보고 문장은 남긴다
        chat = [p for t, p in self.published if t == "boodi/chat/out"]
        self.assertTrue(chat)
        self.assertEqual(chat[-1]["request_id"], "err-1")
        self.assertEqual(chat[-1]["execution_status"], "failed")

    def test_fake_transport_success_without_device(self):
        processor = CommandProcessor(self.bridge, FakeTransport(), self.publish)
        status, body = processor.submit("fake-1", "기분 어때?")
        self.assertEqual(status, 202)
        self.assertEqual(body["execution_status"], "success")

    def test_http_intake_round_trip(self):
        server = make_server(self.processor, host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        host, port = server.server_address

        def post(path, body):
            connection = HTTPConnection(host, port, timeout=5)
            try:
                connection.request("POST", path, body, {"Content-Type": "application/json"})
                response = connection.getresponse()
                return response.status, response.read()
            finally:
                connection.close()

        status, data = post("/chat", json.dumps({"request_id": "http-1", "text": "기분 어때?"}))
        self.assertEqual(status, 202)
        self.assertEqual(json.loads(data)["request_id"], "http-1")
        self.assertEqual(post("/chat", "not-json")[0], 400)
        self.assertEqual(post("/other", json.dumps({"request_id": "x", "text": "y"}))[0], 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)
