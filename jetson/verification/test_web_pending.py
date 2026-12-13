"""웹 요청 단일 실행 경로 + 실행 결과 보고(2차 호출) + 온습도 유효 시간. GPU·실물 장비 불필요.

웹 접수(command_processor.CommandProcessor, pending) → notify(PendingBell.ring) → 기존 BLE 세션에서
run_pending_event로 한 번만 실행 → DB 확정 → 2차 보고 → MQTT 순서를 가상 Arduino·실제 SQLite·실제 Guard로 확인한다.
"""
import asyncio
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "simulator"))
from jetson.ai_bridge import AIEventBridge, EXPIRED_REPORT, INTERRUPTED_REPORT
from jetson.command_processor import CommandProcessor
from jetson.game_data import chat_result
from jetson.runtime_session import GameSession, PendingBell
from jetson.runtime_store import CommandIds, RuntimeStore
from jetson.vision_result import VisionResult
from llm.guard import Guard
from simulator.arduino.device import AckMode, VirtualArduino
from simulator.ble_codec import CommandCode, EventCode, MenuId, parse_command

SLEEP = {"name": "set_sleep", "arguments": {"on": True}}
REFUSE = {"name": "react", "arguments": {"emotion": "refuse", "led": "green", "pattern": "slow", "sound": "refuse"}}


class ScriptedRuntime:
    """모델 정확도 시험이 아님: 정해 둔 호출을 실제 Guard(validate)에 넣어 연결을 확인한다."""
    version = "exp03"

    def __init__(self, mode="validate"):
        self.guard = Guard(self.version, mode=mode)
        self.calls, self.text = [], ""
        self.asked, self.reports, self.report_inputs = [], [], []
        self.report_text = None
        self.on_report = None

    def ask(self, situation):
        self.asked.append(situation)
        return self.guard.check(situation, self.calls, self.text)

    def report(self, facts, situation, call):
        self.reports.append(facts)
        self.report_inputs.append((situation, call))
        if self.on_report:
            self.on_report(facts)
        return self.report_text, {"latency_ms": 5}


class Base:
    def make_db(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "boodi.db"
        with closing(sqlite3.connect(self.path)) as db, db:
            for name in ("ddl.sql", "seed-prod.sql"):
                db.executescript((ROOT / "docs/specifications" / name).read_text(encoding="utf-8"))

    def sql(self, sql, args=()):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(sql, args).fetchall()]

    def event(self, event_id):
        return self.sql("SELECT * FROM game_events WHERE event_id=?", (event_id,))[0]

    def pet(self):
        return self.sql("SELECT * FROM pets WHERE pet_id=1")[0]


class BridgeTests(Base, unittest.TestCase):
    def setUp(self):
        self.make_db()
        self.runtime = ScriptedRuntime()
        self.bridge = AIEventBridge(self.path, self.runtime, allow_degraded=False)
        self.sent, self.published, self.notified = [], [], []
        self.intake = CommandProcessor(self.path, self.notified.append)

    def accept(self, request_id, text):
        status, body = self.intake.submit(request_id, text)
        row = self.sql("SELECT event_id,execution_status FROM game_events WHERE request_id=?", (request_id,))
        return status, ({**body, "event_id": row[0]["event_id"], "execution_status": row[0]["execution_status"]} if row else body)

    def send(self, code, args):
        self.sent.append((int(code), tuple(args)))
        return {"status": "success", "cmd_id": len(self.sent)}

    def publish(self, topic, payload):
        self.published.append((topic, payload))

    def test_intake_only_stores_and_notifies(self):
        status, body = self.accept("r1", "재워줘")
        self.assertEqual((status, body["execution_status"]), (202, "pending"))
        self.assertEqual(self.accept("r1", "재워줘")[0], 202)
        self.assertEqual(self.accept("r1", "깨워줘")[0], 409)
        self.assertEqual(self.notified, [body["event_id"]])            # 새 행에만 알림 1회
        self.assertEqual(self.bridge.pending_events(), [body["event_id"]])
        self.assertEqual(self.runtime.asked, [])                       # 접수만, 실행 안 함
        self.assertEqual(self.sent, [])

    def test_pending_runs_once(self):
        self.runtime.calls, self.runtime.text = [SLEEP], "잘게 부기… 쿨."
        _, body = self.accept("r1", "재워줘")
        rec = self.bridge.run_pending_event(body["event_id"], self.send, environment={"temp": 24, "humidity": 55},
                                            publish=self.publish)
        self.assertEqual(self.runtime.asked[0]["user"], "재워줘")          # 모델에는 user로 전달
        self.assertNotIn("text", self.runtime.asked[0])
        self.assertEqual(rec["db_status"], "success")
        row = self.event(body["event_id"])
        self.assertEqual((row["execution_status"], row["function_name"]), ("success", "set_sleep"))
        stored = json.loads(row["input_json"])
        self.assertEqual((stored["user"], stored["text"]), ("재워줘", "재워줘"))  # 완료 뒤에도 원래 text 유지
        self.assertEqual(self.accept("r1", "재워줘")[0], 202)            # 완료 후 재전송도 같은 ID로 202
        self.assertEqual(self.accept("r1", "깨워줘")[0], 409)
        self.assertEqual(self.pet()["sleeping"], 1)
        sends = len(self.sent)
        again = self.bridge.run_pending_event(body["event_id"], self.send)
        self.assertTrue(again["duplicate"])
        self.assertEqual(len(self.sent), sends)                         # 장치 재전송 없음
        self.assertEqual(len(self.runtime.asked), 1)
        # 이미 실행된 request_id는 run_event로도 다시 실행되지 않음
        self.assertTrue(self.bridge.run_event("x", "user_command", self.send, user="재워줘", request_id="r1")["duplicate"])
        out = [p for t, p in self.published if t == "boodi/chat/out"]
        self.assertEqual(out[-1]["request_id"], "r1")
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            code, result = chat_result(db, "r1", 1)
        self.assertEqual((code, result["execution_status"]), (200, "success"))

    def test_pet_changed_after_accept(self):
        _, body = self.accept("r1", "재워줘")
        self.sql("UPDATE active_pet SET pet_id=2 WHERE selection_id=1")
        rec = self.bridge.run_pending_event(body["event_id"], self.send)
        self.assertEqual(rec["db_status"], "failed")
        self.assertEqual(rec["execution_error"], "pet_changed")
        self.assertEqual(self.event(body["event_id"])["execution_status"], "failed")
        self.assertEqual((self.sent, self.runtime.asked), ([], []))

    def test_expire_and_recover(self):
        _, old = self.accept("old", "재워줘")
        _, new = self.accept("new", "깨워줘")
        self.sql("UPDATE game_events SET created_at=DATETIME('now','+9 hours','-120 seconds') WHERE request_id='old'")
        self.assertEqual(self.bridge.expire_pending(60), [(old["event_id"], "old")])
        self.assertEqual((self.event(old["event_id"])["execution_status"], self.event(old["event_id"])["report_text"]),
                         ("failed", EXPIRED_REPORT))
        self.assertEqual(self.bridge.pending_events(), [new["event_id"]])
        self.sql("UPDATE game_events SET execution_status='processing' WHERE request_id='new'")
        self.assertEqual(self.bridge.recover_interrupted(), 1)
        row = self.event(new["event_id"])
        self.assertEqual((row["execution_status"], row["report_text"]), ("unknown", INTERRUPTED_REPORT))

    def test_report_after_commit_with_actual_values(self):
        self.bridge.report = True
        self.runtime.calls, self.runtime.text = [{"name": "feed", "arguments": {"food": "banana"}}], "바나나 냠냠 부기!"
        self.runtime.report_text = "좋아하는 바나나를 먹었어 부기! 포만감 30에서 50이 됐어."
        seen = {}

        def during(facts):
            seen["pet"] = self.pet()
            seen["row"] = self.sql("SELECT execution_status,report_text FROM game_events WHERE event_type='feed'")[0]
        self.runtime.on_report = during
        rec = self.bridge.run_event("f1", "food_seen", self.send, environment=(24, 55),
                                    vision={"food": "banana", "conf": .9, "person": True}, publish=self.publish)
        facts = self.runtime.reports[0]
        situation, call = self.runtime.report_inputs[0]
        self.assertEqual(call, {"name": "feed", "arguments": {"food": "banana"}})   # assistant tool_calls = 모델 요청
        self.assertEqual(situation["event"], "food_seen")
        self.assertEqual((facts["satiety_before"], facts["satiety_after"], facts["executed_function"]), (30, 50, "feed"))
        self.assertEqual(seen["pet"]["satiety"], 50)                    # 보고 전에 이미 DB 확정
        self.assertEqual(seen["row"], {"execution_status": "processing", "report_text": None})  # 웹은 처리 중
        # 실험용 2차 보고도 상태 수치는 Python이 DB 확정값으로 붙인다.
        self.assertEqual(self.event("f1")["report_text"], self.runtime.report_text + " (먹기 완료 · 포만감 30→50)")
        self.assertEqual(rec["report"]["source"], "llm")
        self.assertEqual(sum(1 for c, _ in self.sent if c == int(CommandCode.ACTION)), 1)  # 물리 동작 한 번

    def test_report_rejected_uses_verified_text(self):
        self.bridge.report = True
        self.runtime.calls, self.runtime.text = [REFUSE], ""
        self.runtime.report_text = None                                  # 2차 응답 검증 실패
        rec = self.bridge.run_event("f1", "food_seen", self.send, environment=(24, 55),
                                    vision={"food": "banana", "conf": .9, "person": True})
        self.assertEqual(rec["report"]["source"], "template")
        self.assertIn("안 먹을래", self.event("f1")["report_text"])
        self.assertEqual(self.event("f1")["execution_status"], "success")

    def test_no_report_when_not_success(self):
        self.bridge.report = True
        self.runtime.calls = [{"name": "feed", "arguments": {"food": "banana"}}]
        rec = self.bridge.run_event("f1", "food_seen", lambda c, a: {"status": "unknown", "cmd_id": 1},
                                    environment=(24, 55), vision={"food": "banana", "conf": .9, "person": True})
        self.assertEqual(rec["db_status"], "unknown")
        self.assertEqual(self.runtime.reports, [])                     # 응답 유실을 성공으로 보고하지 않음
        self.assertEqual(self.pet()["satiety"], 30)

    def test_validate_server_error_is_failure(self):
        class Broken(ScriptedRuntime):
            def ask(self, situation):
                return self.guard.check(situation, [], "", llm_error="server_error:Timeout")
        bridge = AIEventBridge(self.path, Broken())
        rec = bridge.run_event("f1", "food_seen", self.send, environment=(24, 55),
                               vision={"food": "banana", "conf": .9, "person": True})
        self.assertEqual(rec["db_status"], "failed")
        self.assertEqual(self.sent, [])


class SessionTests(Base, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.make_db()
        self.store = RuntimeStore(self.path)
        self.ids = CommandIds(self.path.with_name("ids"))
        self.device = VirtualArduino(frozenset({1}))
        self.device.connected = True
        self.runtime = ScriptedRuntime()
        self.bridge = AIEventBridge(self.path, self.runtime, report=True)
        self.messages, self.commands, self.logs, self.tasks = [], [], [], []
        self.bell = PendingBell()
        self.addAsyncCleanup(self.cleanup)

    async def cleanup(self):
        for session, task in self.tasks:
            session.close()
            await asyncio.wait_for(task, 5)

    async def until(self, predicate):
        async def poll():
            while not predicate():
                await asyncio.sleep(.01)
        await asyncio.wait_for(poll(), 4)

    async def connect(self, env_max_age=None, pending_ttl=0.0):
        async def detect():
            return VisionResult("banana", .91, 5, True)
        session = GameSession(self.store, self.ids, {1: "statue"}, .2, lambda *e: self.messages.append(e),
                              lambda *a, **k: self.logs.append((a, k)), detect, self.bridge, False, .01,
                              env_max_age, pending_ttl)
        self.bell.attach(asyncio.get_running_loop(), session)
        ready = asyncio.Event()

        async def write(packet):
            self.commands.append(parse_command(packet))
            self.device.ack_mode = AckMode.SUCCESS
            execution = self.device.receive(packet)
            if execution.packet:
                session.receive_event(execution.packet)
        task = asyncio.create_task(session.run(write, ready.set))
        self.tasks.append((session, task))
        await asyncio.wait_for(ready.wait(), 2)
        session.receive_event(self.device.notify(EventCode.ENV, (240, 550)))
        await self.until(lambda: session.environment is not None)
        return session

    def status(self, request_id):
        rows = self.sql("SELECT execution_status FROM game_events WHERE request_id=?", (request_id,))
        return rows[0]["execution_status"] if rows else None

    async def test_web_request_from_other_thread_runs_once(self):
        self.runtime.calls, self.runtime.text = [SLEEP], "잘게 부기… 쿨."
        await self.connect()
        intake = CommandProcessor(self.path, self.bell.ring)            # 운영과 같은 연결 (game_runtime)
        results = []
        # 접수 스레드(HTTP)에서 같은 요청을 두 번 보냄
        t = threading.Thread(target=lambda: results.extend([intake.submit("r1", "재워줘") for _ in range(2)]))
        t.start()
        t.join()
        self.assertEqual([r[0] for r in results], [202, 202])
        await self.until(lambda: self.status("r1") == "success")
        actions = [c for c in self.commands if c.code == CommandCode.ACTION]
        self.assertEqual(len(actions), 1)
        self.assertEqual(len(self.runtime.asked), 1)
        self.assertEqual(self.pet()["sleeping"], 1)
        final = lambda: [p for t, p in self.messages if t == "boodi/chat/out" and p.get("request_id") == "r1"]
        await self.until(lambda: bool(final()))                         # 발행은 커밋 뒤 이벤트 루프에서
        out = final()
        self.assertEqual(out[-1]["execution_status"], "success")
        self.assertTrue(out[-1]["text"])
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            code, result = chat_result(db, "r1", 1)
        self.assertEqual((code, result["text"]), (200, out[-1]["text"]))  # MQTT와 GET 일치

    async def test_pending_before_connect_runs_on_connect(self):
        self.runtime.calls, self.runtime.text = [SLEEP], "잘게 부기… 쿨."
        intake = CommandProcessor(self.path, self.bell.ring)
        self.assertEqual(intake.submit("r1", "재워줘")[0], 202)          # 세션 없음: 알림만 유실, 요청은 DB에 남음
        await self.connect()
        await self.until(lambda: self.status("r1") == "success")
        self.assertEqual(len([c for c in self.commands if c.code == CommandCode.ACTION]), 1)

    async def test_optional_ttl_expires_old_pending(self):
        self.runtime.calls, self.runtime.text = [SLEEP], "잘게 부기… 쿨."
        intake = CommandProcessor(self.path, self.bell.ring)
        intake.submit("old", "재워줘")
        self.sql("UPDATE game_events SET created_at=DATETIME('now','+9 hours','-300 seconds') WHERE request_id='old'")
        intake.submit("new", "재워줘")
        await self.connect(pending_ttl=60)
        await self.until(lambda: self.status("new") == "success")
        self.assertEqual(self.status("old"), "failed")
        self.assertEqual(len([c for c in self.commands if c.code == CommandCode.ACTION]), 1)
        expired = [p for t, p in self.messages if t == "boodi/chat/out" and p.get("request_id") == "old"]
        self.assertEqual(expired[0]["execution_status"], "failed")

    async def test_stale_environment_not_used(self):
        self.runtime.calls = [{"name": "feed", "arguments": {"food": "banana"}}]
        session = await self.connect(env_max_age=.05)
        await asyncio.sleep(.1)
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.FEED),)))
        await self.until(lambda: bool(self.sql("SELECT 1 FROM game_events WHERE event_type='feed' AND execution_status!='processing'")))
        row = self.sql("SELECT execution_status,input_json FROM game_events WHERE event_type='feed'")[0]
        self.assertEqual(row["execution_status"], "failed")
        self.assertIn("input_invalid:env.temp,env.humidity", json.loads(row["input_json"])["ai_result"]["correction_reason"][0])
        self.assertEqual(self.pet()["satiety"], 30)
        self.assertTrue(any(a[0] == "env_stale" for a, _ in self.logs))

    async def test_fresh_environment_feeds_and_reports(self):
        self.runtime.calls, self.runtime.text = [{"name": "feed", "arguments": {"food": "banana"}}], "바나나 냠냠 부기!"
        session = await self.connect(env_max_age=5)
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.FEED),)))
        await self.until(lambda: bool(self.sql("SELECT 1 FROM game_events WHERE event_type='feed' AND execution_status='success'")))
        self.assertEqual(self.pet()["satiety"], 50)
        self.assertEqual(self.runtime.reports[0]["satiety_after"], 50)
        text = self.sql("SELECT report_text FROM game_events WHERE event_type='feed'")[0]["report_text"]
        self.assertIn("50", text)                                       # 2차 응답 없음 → 실제 수치 템플릿


if __name__ == "__main__":
    unittest.main(verbosity=2)
