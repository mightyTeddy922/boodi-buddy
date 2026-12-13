"""시연 보고 방식(방법 B) 검증. GPU·실물 장비 불필요.

방법 B: 1회차 LLM이 함수와 캐릭터 대사를 내고, Guard(validate)가 검증하고, 기존 BLE 세션이 실행해 ACK를 확인하고,
DB에 반영한 뒤, ACK로 확인된 경우에만 1회차 대사를 내보내며 실제 행동·DB 확정 상태를 Python이 붙인다.
실패·ACK 유실은 시스템 문구, 부분 실행은 확인된 결과만 기록한다. 2회차 LLM 호출은 하지 않는다(JETSON_AI_REPORT=0).

모델 출력은 정해 둔 값(ScriptedRuntime)이나 가짜 llama-server를 쓴다. 모델 정확도 시험이 아니다.
"""
import asyncio
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "simulator"))
from jetson.ai_bridge import AIEventBridge
from jetson.command_processor import CommandProcessor
from jetson.game_data import chat_result
from jetson.runtime_session import GameSession, PendingBell
from jetson.runtime_store import CommandIds, RuntimeStore
from jetson.vision_result import VisionResult
from llm.guard import Guard
from llm.report import check_report, confirmed_note
from jetson.runtime_status import STATUS_FILE, read_runtime_status
from llm.runtime import LLMRuntime
from simulator.arduino.device import AckMode, VirtualArduino
from simulator.ble_codec import CommandCode, EventCode, parse_command

FEED = {"name": "feed", "arguments": {"food": "banana"}}
SLEEP_ON = {"name": "set_sleep", "arguments": {"on": True}}
SLEEP_OFF = {"name": "set_sleep", "arguments": {"on": False}}
REFUSE = {"name": "react", "arguments": {"emotion": "refuse", "led": "green", "pattern": "slow", "sound": "refuse"}}
HAPPY = {"name": "react", "arguments": {"emotion": "happy", "led": "green", "pattern": "slow", "sound": "happy"}}
PLAY = {"name": "react", "arguments": {"emotion": "play", "led": "purple", "pattern": "fast", "sound": "happy"}}
SUCCESS_WORDS = ("먹었", "냠냠", "잘게", "잠들기 완료", "깨어남", "먹기 완료", "반응 표시")


class ScriptedRuntime:
    """정해 둔 1회차 출력을 실제 Guard(validate)에 넣는다. report()가 불리면 기록한다(불리면 안 됨)."""
    version = "exp03"

    def __init__(self, calls=(), text=""):
        self.guard = Guard(self.version, mode="validate")
        self.calls, self.text = list(calls), text
        self.asked, self.reports = [], []

    def ask(self, situation):
        self.asked.append(situation)
        return self.guard.check(situation, self.calls, self.text)

    def report(self, *a, **k):
        self.reports.append(a)
        return None, {}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "boodi.db"
        with closing(sqlite3.connect(self.path)) as db, db:
            for name in ("ddl.sql", "seed-prod.sql"):
                db.executescript((ROOT / "docs/specifications" / name).read_text(encoding="utf-8"))
        self.published, self.sent = [], []

    def sql(self, q, args=()):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(q, args).fetchall()]

    def pet(self):
        return self.sql("SELECT * FROM pets WHERE pet_id=1")[0]

    def set_pet(self, **kw):
        self.sql("UPDATE pets SET " + ",".join(f"{k}=?" for k in kw) + " WHERE pet_id=1", tuple(kw.values()))

    def publish(self, topic, payload):
        self.published.append((topic, payload))

    def chat_out(self):
        return [p for t, p in self.published if t == "boodi/chat/out"]

    def sender(self, *outcomes):
        """명령마다 결과를 차례로 돌려준다 (마지막 값 반복)."""
        seq = list(outcomes) or ["success"]

        def send(code, args):
            self.sent.append((int(code), tuple(args)))
            o = seq.pop(0) if len(seq) > 1 else seq[0]
            return {"status": o, "cmd_id": len(self.sent)}
        return send

    def bridge(self, runtime, report=False):
        return AIEventBridge(self.path, runtime, report=report)

    def food(self, bridge, send, eid="f1", food="banana"):
        return bridge.run_event(eid, "food_seen", send, environment=(24, 55),
                                vision={"food": food, "conf": .9, "person": True}, publish=self.publish)

    def row(self, eid):
        return self.sql("SELECT * FROM game_events WHERE event_id=?", (eid,))[0]

    def web(self, bridge, request_id, text, send):
        notified = []
        status, _ = CommandProcessor(self.path, notified.append).submit(request_id, text)
        self.assertEqual(status, 202)
        return bridge.run_pending_event(notified[0], send, environment={"temp": 24, "humidity": 55},
                                        publish=self.publish)


class SuccessReportTests(Base):
    def play_sender(self, result="shaken", action_status="success"):
        send = self.sender("success", action_status)
        def answer(code, args):
            response = send(code, args)
            if code == CommandCode.PLAY_WAIT:
                response["play_result"] = result
            return response
        return answer

    def test_play_shaken_reports_once_in_both_modes(self):
        for index, report in enumerate((False, True)):
            rt = ScriptedRuntime([PLAY], "같이 놀자 부기~")
            rec = self.web(self.bridge(rt, report=report), f"play{index}", "놀자", self.play_sender())
            self.assertEqual(rec["executed_call"], PLAY)
            self.assertIn("같이 노니까 신난다 부기!", rec["output_text"])
            self.assertNotIn("흔들어 줘", rec["output_text"])
            self.assertEqual(self.chat_out()[-1]["text"], rec["output_text"])
            self.assertEqual(self.pet()["happiness"], 55 + index * 5)
            self.assertEqual(len(rt.reports), int(report))
            if report:
                facts = rt.reports[0][0]
                self.assertEqual((facts["play_result"], facts["happiness_before"], facts["happiness_after"]),
                                 ("shaken", 55, 60))
                self.assertIn("play_already_finished", check_report("살짝 흔들어 줘 부기!", facts))
                self.assertFalse(check_report("같이 노니까 신난다 부기!", facts))

    def test_no_play_reward_without_action_ack_and_cap(self):
        self.set_pet(happiness=98)
        for outcome in ("unknown", "failed"):
            rec = self.web(self.bridge(ScriptedRuntime([PLAY])), outcome, "놀자",
                           self.play_sender(action_status=outcome))
            self.assertEqual(rec["db_status"], outcome)
            self.assertEqual(self.pet()["happiness"], 98)
        for i in range(2):
            rec = self.web(self.bridge(ScriptedRuntime([PLAY])), f"cap{i}", "놀자", self.play_sender())
            self.assertEqual(self.pet()["happiness"], 100)
            self.assertEqual("98→100" in rec["output_text"], i == 0)
        self.assertEqual(sum(c == CommandCode.STATE for c, _ in self.sent), 1)

    def test_play_timeout_matches_active_character(self):
        for pet_id, tail in [(1, "부기"), (2, "냥"), (3, "찌")]:
            self.sql("UPDATE active_pet SET pet_id=?", (pet_id,))
            rt = ScriptedRuntime([PLAY], f"좋아 {tail}~")
            rec = self.web(self.bridge(rt), f"pet{pet_id}", "놀자", self.play_sender("timeout"))
            self.assertEqual(rec["output_text"], f"다음에 같이 놀자 {tail}~")
            self.assertEqual(rec["executed_call"]["arguments"]["sound"], "none")
            self.assertEqual(self.sent, [(CommandCode.PLAY_WAIT, ())] * pet_id)

    def test_no_invitation_when_play_not_executed(self):
        for index, (sleeping, energy, outcome) in enumerate([
            (1, 50, "success"), (0, 10, "success"), (0, 50, "unknown"), (0, 50, "failed"),
        ]):
            self.set_pet(sleeping=sleeping, energy=energy)
            rt = ScriptedRuntime([PLAY], "같이 놀자 부기~")
            self.web(self.bridge(rt, report=True), f"skip{index}", "놀자", self.sender(outcome))
            self.assertNotIn("흔들어", self.chat_out()[-1]["text"])
            self.assertEqual(self.pet()["happiness"], 50)

    def test_feed_keeps_character_line_and_adds_db_values(self):
        rt = ScriptedRuntime([FEED], "좋아하는 바나나다! 냠냠 부기~")
        rec = self.food(self.bridge(rt), self.sender("success"))
        expected = "좋아하는 바나나다! 냠냠 부기~ (먹기 완료 · 포만감 30→50)"
        self.assertEqual(self.row("f1")["report_text"], expected)          # 파인튜닝 대사 그대로 + 실제 결과
        self.assertEqual(self.pet()["satiety"], 50)                          # DB 확정값과 같은 수치
        self.assertEqual(self.chat_out()[-1]["text"], expected)              # MQTT도 같은 문장
        self.assertEqual(rec["report"]["source"], "first_call")
        self.assertEqual(rt.reports, [])                                    # 2차 LLM 호출 없음

    def test_validate_keeps_valid_refusal(self):
        # 배고프고 좋아하는 바나나지만 모델이 거절: validate는 판단을 유지하고 먹이지 않는다.
        self.set_pet(satiety=10)
        rt = ScriptedRuntime([REFUSE], "지금은 안 먹을래 부기.")
        rec = self.food(self.bridge(rt), self.sender("success"))
        self.assertEqual((rec["executed_call"], rec["validation_status"]), (REFUSE, "accepted"))
        self.assertIn("rule_mismatch_allowed", rec["correction_reason"])
        self.assertEqual(self.row("f1")["report_text"], "지금은 안 먹을래 부기. (거절 반응 표시)")
        self.assertEqual(self.pet()["satiety"], 10)

    def test_wake_then_feed_reports_both(self):
        self.set_pet(sleeping=1)
        rt = ScriptedRuntime([FEED], "하암… 바나나다! 냠냠 부기~")
        self.food(self.bridge(rt), self.sender("success"))
        self.assertEqual(self.row("f1")["report_text"], "하암… 바나나다! 냠냠 부기~ (잠에서 깸 · 먹기 완료 · 포만감 30→50)")

    def test_web_sleep_and_wake(self):
        b = self.bridge(ScriptedRuntime([SLEEP_ON], "졸려, 잘게 부기… 쿨."))
        self.web(b, "r1", "재워줘", self.sender("success"))
        self.assertEqual(self.sql("SELECT report_text FROM game_events WHERE request_id='r1'")[0]["report_text"],
                         "졸려, 잘게 부기… 쿨. (잠들기 완료)")
        self.assertEqual(self.pet()["sleeping"], 1)
        b.runtime = ScriptedRuntime([SLEEP_OFF], "하암, 잘 잤다 부기!")
        self.web(b, "r2", "깨워줘", self.sender("success"))
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            code, body = chat_result(db, "r2", 1)
        self.assertEqual((code, body["text"]), (200, "하암, 잘 잤다 부기! (깨어남)"))   # GET 결과도 같은 문장
        self.assertEqual(self.pet()["sleeping"], 0)

    def test_env_change_reports_actual_sensor_values(self):
        rt = ScriptedRuntime([{"name": "react", "arguments": {"emotion": "refuse", "led": "yellow", "pattern": "slow",
                                                               "sound": "warn"}}], "너무 더워… 시원한 데 없나 부기?")
        self.bridge(rt).run_event("e1", "env_change", self.sender("success"), environment=(31.5, 55), publish=self.publish)
        self.assertEqual(self.row("e1")["report_text"],
                         "너무 더워… 시원한 데 없나 부기? (거절 반응 표시 · 온도 31.5℃ · 습도 55%)")

    def test_walk_return_reports_engine_settlement(self):
        self.set_pet(energy=75)     # 엔진이 50 → 75로 이미 정산
        rt = ScriptedRuntime([HAPPY], "산책 즐거웠어 부기~")
        self.bridge(rt).run_event("w1", "walk_return", self.sender("success"), environment=(24, 55),
                                  walk={"session_id": "s1", "campus_minutes": 10, "place_ids": ["statue"], "hp_gain": 25},
                                  pre_walk_energy=50, publish=self.publish)
        self.assertEqual(self.row("w1")["report_text"], "산책 즐거웠어 부기~ (기쁨 반응 표시 · 산책 정산: 교내 10분 · 체력 +25)")
        self.assertEqual(self.pet()["energy"], 75)                           # 보고만 하고 재정산하지 않음

    def test_contradicting_line_replaced_by_reviewed_line(self):
        # 먹는데 거절 대사 → Guard가 학습 데이터의 검수 대사(fallback_lines)로 바꾼다. 수치는 Python.
        rt = ScriptedRuntime([FEED], "바나나 안 먹을래 부기.")
        rec = self.food(self.bridge(rt), self.sender("success"))
        text = self.row("f1")["report_text"]
        self.assertTrue(text.endswith(" (먹기 완료 · 포만감 30→50)"), text)
        self.assertNotIn("안 먹", text)
        self.assertEqual(rec["report"]["source"], "first_call")

    def test_empty_first_line_uses_character_template(self):
        # 규칙과 다른 판단(거절)은 유지했지만 대사가 모순(먹는다는 말) → 대사만 비움 → 캐릭터 기본 문장
        rt = ScriptedRuntime([REFUSE], "바나나 잘 먹을게 부기!")
        rec = self.food(self.bridge(rt), self.sender("success"))
        self.assertEqual(self.row("f1")["report_text"], "바나나는 지금 안 먹을래 부기. (거절 반응 표시)")
        self.assertEqual(rec["report"]["source"], "template")


class FailureReportTests(Base):
    def assert_no_success(self, text):
        self.assertFalse(text and any(w in text for w in SUCCESS_WORDS), text)

    def test_failed_and_lost_ack_for_game_events(self):
        for eid, outcome in (("f1", "failed"), ("f2", "unknown")):
            rt = ScriptedRuntime([FEED], "바나나다! 냠냠 부기~")
            rec = self.food(self.bridge(rt), self.sender(outcome), eid=eid)
            self.assertEqual(rec["db_status"], outcome)
            self.assertIsNone(self.row(eid)["report_text"])                  # 게임기 이벤트는 대사 없음(기존 동작)
            self.assertEqual(self.pet()["satiety"], 30)
        self.assertEqual(self.chat_out(), [])                                # 성공 대사 발행 없음

    def test_failed_and_lost_ack_for_web_requests(self):
        for rid, outcome, expected in (("r1", "failed", "요청을 완료하지 못했습니다."),
                                       ("r2", "unknown", "기기 실행 결과를 확인하지 못했습니다.")):
            b = self.bridge(ScriptedRuntime([SLEEP_ON], "잘게 부기… 쿨."))
            self.web(b, rid, "재워줘", self.sender(outcome))
            text = self.sql("SELECT report_text FROM game_events WHERE request_id=?", (rid,))[0]["report_text"]
            self.assertEqual(text, expected)
            self.assert_no_success(text)
        self.assertEqual(self.pet()["sleeping"], 0)

    def test_partial_execution_reports_only_confirmed(self):
        # 깨우기(ACTION·STATE ACK)는 성공, 먹기 ACTION은 실패 → 깨어난 것만 확정
        self.set_pet(sleeping=1)
        rt = ScriptedRuntime([FEED], "하암… 바나나다! 냠냠 부기~")
        rec = self.food(self.bridge(rt), self.sender("success", "success", "failed"))
        self.assertEqual(rec["db_status"], "failed")
        self.assertEqual(self.pet()["sleeping"], 0)
        self.assertEqual(self.pet()["satiety"], 30)
        self.assertEqual(rec["confirmed_note"], "확인된 결과: 잠에서 깸")
        self.assertIsNone(self.row("f1")["report_text"])                     # 먹었다는 말 없음

    def test_feed_done_but_display_unconfirmed(self):
        # 먹기 ACK 성공 → DB 반영, STATE 표시 동기화 ACK 유실 → 성공 대사 대신 확인된 결과만
        rt = ScriptedRuntime([FEED], "바나나다! 냠냠 부기~")
        rec = self.food(self.bridge(rt), self.sender("success", "unknown"))
        self.assertEqual(rec["db_status"], "unknown")
        self.assertEqual(self.pet()["satiety"], 50)
        self.assertEqual(rec["confirmed_note"], "확인된 결과: 먹기 완료 · 포만감 30→50")
        self.assertIsNone(self.row("f1")["report_text"])
        self.assertEqual(confirmed_note({"execution_results": {"wake": "failed", "call": None}}, {}, {}), "")


class NoExtraLLMRequestTests(Base):
    def test_second_call_uses_committed_state_and_publishes_once(self):
        rt = ScriptedRuntime([FEED], "바나나다! 냠냠 부기~")
        observed = []

        def report(facts, situation, call):
            observed.append((self.pet()["satiety"], [code for code, _ in self.sent],
                             facts["satiety_before"], facts["satiety_after"], facts["ack_received"], call))
            return "좋아하는 바나나라서 먹었어 부기!", {"problems": []}

        rt.report = report
        bridge = self.bridge(rt, report=True)
        rec = self.food(bridge, self.sender())
        self.assertEqual(observed, [(50, [CommandCode.ACTION, CommandCode.STATE], 30, 50, True, FEED)])
        self.assertEqual(rec["report"]["source"], "llm")
        self.assertTrue(self.food(bridge, self.sender())["duplicate"])
        self.assertEqual((len(rt.asked), len(observed), len(self.sent)), (1, 1, 2))
        expected = "좋아하는 바나나라서 먹었어 부기! (먹기 완료 · 포만감 30→50)"
        self.assertEqual(self.row("f1")["report_text"], expected)
        self.assertEqual([item["text"] for item in self.chat_out()], [expected])

    def test_report_timeout_keeps_first_line_and_never_resends_action(self):
        rt = ScriptedRuntime([SLEEP_ON], "이제 잘게 부기~")

        def timeout(*args):
            raise TimeoutError

        rt.report = timeout
        rec = self.web(self.bridge(rt, report=True), "timeout", "재워줘", self.sender())
        self.assertEqual(rec["report"]["source"], "first_call")
        self.assertIn("report_error:TimeoutError", rec["report"]["problems"])
        self.assertEqual([code for code, _ in self.sent], [CommandCode.ACTION, CommandCode.STATE])
        self.assertEqual(self.pet()["sleeping"], 1)
        self.assertEqual([item["text"] for item in self.chat_out()], ["이제 잘게 부기~ (잠들기 완료)"])

    def test_unconfirmed_action_or_display_skips_second_call(self):
        for index, outcomes in enumerate([("unknown",), ("failed",), ("success", "unknown")]):
            rt = ScriptedRuntime([FEED], "바나나다! 냠냠 부기~")
            rec = self.food(self.bridge(rt, report=True), self.sender(*outcomes), eid=f"unconfirmed{index}")
            self.assertEqual(rec["db_status"], outcomes[-1])
            self.assertEqual(rt.reports, [])
        self.assertEqual(self.pet()["satiety"], 50)
        self.assertEqual(self.chat_out(), [])

    def test_one_request_per_event_unless_experiment_enabled(self):
        posts = []

        class FakeLLM(BaseHTTPRequestHandler):
            def reply(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.reply({"data": [{"id": "boodi-exp03"}]})

            def do_POST(self):
                posts.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.reply({"choices": [{"message": {"content": "바나나다! 냠냠 부기~", "tool_calls": [
                    {"function": {"name": "feed", "arguments": "{\"food\":\"banana\"}"}}]}, "finish_reason": "stop"}]})

            def log_message(self, *a):
                pass

        with HTTPServer(("127.0.0.1", 0), FakeLLM) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{server.server_port}"
            rt = LLMRuntime("exp03", url=url, guard_mode="validate")
            self.food(self.bridge(rt, report=False), self.sender("success"), eid="f1")
            self.assertEqual(len(posts), 1)                                    # 방법 B: 1회차만
            self.assertEqual(self.row("f1")["report_text"], "바나나다! 냠냠 부기~ (먹기 완료 · 포만감 30→50)")
            rec = self.food(self.bridge(rt, report=True), self.sender("success"), eid="f2")
            self.assertEqual(len(posts), 3)                                    # 실험용 켜면 1회차 + 2회차
            self.assertEqual(posts[2].get("tool_choice"), "none")
            self.assertEqual(rec["report"]["source"], "first_call")
            self.assertIn("tool_call_in_report", rec["report"]["problems"])
            self.assertEqual(self.row("f2")["report_text"], "바나나다! 냠냠 부기~ (먹기 완료 · 포만감 50→70)")
            self.assertEqual(self.pet()["satiety"], 70)
            self.assertEqual([code for code, _ in self.sent], [CommandCode.ACTION, CommandCode.STATE] * 2)
            server.shutdown()


class SessionReportTests(unittest.IsolatedAsyncioTestCase):
    """실제 GameSession·가상 Nano: 흔들기 보상과 웹 요청 단일 실행을 같은 보고 방식으로 확인."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "boodi.db"
        with closing(sqlite3.connect(self.path)) as db, db:
            for name in ("ddl.sql", "seed-prod.sql"):
                db.executescript((ROOT / "docs/specifications" / name).read_text(encoding="utf-8"))
        self.store = RuntimeStore(self.path)
        self.device = VirtualArduino(frozenset({1}))
        self.device.connected = True
        self.messages, self.commands, self.tasks = [], [], []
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

    def sql(self, q):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(q).fetchall()]

    async def connect(self, runtime, bell=None):
        async def detect():
            return VisionResult("banana", .91, 5, True)
        bridge = AIEventBridge(self.path, runtime)
        session = GameSession(self.store, CommandIds(self.path.with_name("ids")), {1: "statue"}, .2,
                              lambda *e: self.messages.append(e), lambda *a, **k: None, detect, bridge, True, .01)
        if bell:
            bell.attach(asyncio.get_running_loop(), session)
        ready = asyncio.Event()

        async def write(packet):
            self.commands.append(parse_command(packet))
            self.device.ack_mode = AckMode.SUCCESS
            execution = self.device.receive(packet)
            if execution.packet:
                session.receive_event(execution.packet)
        self.tasks.append((session, asyncio.create_task(session.run(write, ready.set))))
        await asyncio.wait_for(ready.wait(), 2)
        session.receive_event(self.device.notify(EventCode.ENV, (240, 550)))
        await self.until(lambda: session.environment is not None)
        return session

    async def invite(self):
        bell = PendingBell()
        rt = ScriptedRuntime([PLAY], "놀자 부기~")
        session = await self.connect(rt, bell)
        intake = CommandProcessor(self.path, bell.ring)
        self.assertEqual(intake.submit("play", "같이 놀자")[0], 202)
        await self.until(lambda: any(p.get("phase") == "started" for _, p in self.messages))
        self.assertEqual(self.commands[-1].code, CommandCode.PLAY_WAIT)
        self.assertEqual(self.store.state().happiness, 50)
        self.assertEqual(self.device.action_runs, 0)
        action = read_runtime_status(self.path.with_name(STATUS_FILE))[0]["action"]
        self.assertTrue(action["play_wait"])
        self.assertEqual((action["duration_ms"], action["animation_id"]), (5000, 6))
        return session, rt

    def replies(self):
        return [p["text"] for t, p in self.messages if t == "boodi/chat/out" and "text" in p]

    async def test_web_play_then_shake_rewards_once(self):
        session, rt = await self.invite()
        cmd = self.commands[-1].cmd_id
        session.receive_event(self.device.notify(EventCode.PLAY_SHAKE, (cmd - 1,)))
        await asyncio.sleep(.05)
        self.assertEqual(self.device.action_runs, 0)
        shake = self.device.notify(EventCode.SHAKE, ())
        session.receive_event(shake)
        session.receive_event(shake)
        session.receive_event(self.device.notify(EventCode.PLAY_SHAKE, (cmd,)))
        await self.until(lambda: len(self.replies()) == 1)
        self.assertIn("행복도 50→55", self.replies()[0])
        self.assertEqual(self.store.state().happiness, 55)
        self.assertEqual(self.device.state_args[2], 55)
        self.assertEqual(self.device.last_action, (1, 22, 3))
        self.assertEqual(self.device.action_runs, 1)
        self.assertEqual([x["event"] for x in rt.asked], ["user_command"])
        self.assertNotIn("action", read_runtime_status(self.path.with_name(STATUS_FILE))[0])

    async def test_play_window_closes_on_disconnect(self):
        session, _ = await self.invite()
        session.close()
        await self.until(lambda: bool(self.replies()))
        self.assertEqual(self.store.state().happiness, 50)
        self.assertEqual(self.device.action_runs, 0)
        self.assertEqual(self.sql("SELECT execution_status FROM game_events WHERE request_id='play'")[0]
                         ["execution_status"], "unknown")

    async def test_timeout_then_independent_shake(self):
        session, rt = await self.invite()
        await asyncio.sleep(5.05)
        await self.until(lambda: bool(self.replies()))
        self.assertEqual(self.replies(), ["다음에 같이 놀자 부기~"])
        self.assertEqual(self.store.state().happiness, 50)
        self.assertEqual(self.device.action_runs, 0)
        self.assertNotIn("action", read_runtime_status(self.path.with_name(STATUS_FILE))[0])
        rt.calls, rt.text = [HAPPY], "흔들흔들 신난다 부기~"
        session.receive_event(self.device.notify(EventCode.SHAKE, ()))
        await self.until(lambda: len(self.replies()) == 2)
        self.assertEqual(self.store.state().happiness, 55)
        self.assertEqual(self.device.last_action, (1, 9, 3))

    async def test_shake_reports_engine_reward(self):
        session = await self.connect(ScriptedRuntime([HAPPY], "흔들흔들… 기분 좋다 부기~"))
        session.receive_event(self.device.notify(EventCode.SHAKE, ()))
        done = lambda: self.sql("SELECT report_text FROM game_events WHERE event_type='shake' AND execution_status='success'")
        await self.until(lambda: bool(done()))
        self.assertEqual(done()[0]["report_text"], "흔들흔들… 기분 좋다 부기~ (기쁨 반응 표시 · 흔들기 행복도 50→55)")
        self.assertEqual(self.store.state().happiness, 55)                 # 보상은 엔진이 한 번만

    async def test_duplicate_web_request_runs_once(self):
        rt = ScriptedRuntime([SLEEP_ON], "졸려, 잘게 부기… 쿨.")
        bell = PendingBell()
        await self.connect(rt, bell)
        intake = CommandProcessor(self.path, bell.ring)
        self.assertEqual([intake.submit("r1", "재워줘")[0] for _ in range(3)], [202, 202, 202])
        await self.until(lambda: self.sql("SELECT execution_status FROM game_events WHERE request_id='r1'")[0]
                         ["execution_status"] == "success")
        await asyncio.sleep(.2)
        self.assertEqual(len([c for c in self.commands if c.code == CommandCode.ACTION]), 1)
        self.assertEqual(len(rt.asked), 1)
        self.assertEqual(len(self.sql("SELECT 1 FROM game_events WHERE request_id='r1'")), 1)
        out = [p for t, p in self.messages if t == "boodi/chat/out" and p.get("request_id") == "r1"]
        self.assertEqual([p["text"] for p in out], ["졸려, 잘게 부기… 쿨. (잠들기 완료)"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
