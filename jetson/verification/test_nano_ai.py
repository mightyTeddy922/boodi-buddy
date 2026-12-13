"""Nano GameSession + AIEventBridge + 실제 Guard/SQLite/패킷. GPU와 실물 장비 불필요."""
import asyncio
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock, Mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "simulator"))
from jetson.ai_bridge import AIEventBridge
from jetson.game_data import history
from jetson.command_processor import CommandProcessor
from jetson.runtime_session import GameSession, PendingBell
from jetson.runtime_status import STATUS_FILE, read_runtime_status
from jetson.runtime_store import RuntimeStore, CommandIds
from jetson.satiety import SatietyClock
from jetson.vision_result import VisionResult, VisionClient, VisionUnavailable
from jetson.yolo.vision_server import Detector, VisionHTTPServer
from llm.guard import Guard
from llm.runtime import LLMRuntime
from simulator.arduino.device import AckMode, VirtualArduino
from simulator.ble_codec import CommandCode, EventCode, MenuId, parse_command


class MockRuntime:
    version = "exp03"

    def __init__(self):
        self.guard = Guard(self.version)
        self.inputs = []
        self.started = threading.Event()
        self.release = None

    def ask(self, situation):
        self.inputs.append(situation)
        self.started.set()
        if self.release is not None:
            self.release.wait(3)
        # Deliberately missing model call; this is a wiring test, not model accuracy.
        return self.guard.check(situation, [], "")


class NanoAITests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "boodi.db"
        with closing(sqlite3.connect(self.path)) as db, db:
            for name in ("ddl.sql", "seed-prod.sql"):
                db.executescript((ROOT / "docs/specifications" / name).read_text(encoding="utf-8"))
            db.execute("INSERT INTO campus_places(place_id,name,latitude,longitude,radius_m) VALUES('statue','동상',0,0,1)")
        self.store = RuntimeStore(self.path)
        self.ids = CommandIds(self.path.with_name("ids"))
        self.device = VirtualArduino(frozenset({1}))
        self.device.connected = True
        self.runtime = MockRuntime()
        self.seconds = 0
        self.clock = SatietyClock(lambda: self.seconds * 1_000_000_000)
        self.bridge = AIEventBridge(self.path, self.runtime, allow_degraded=True)
        self.messages, self.commands, self.logs = [], [], []
        self.tasks = []
        self.addAsyncCleanup(self.cleanup_sessions)

    async def cleanup_sessions(self):
        if self.runtime.release is not None:
            self.runtime.release.set()
        for session, task in self.tasks:
            session.close()
            await asyncio.wait_for(task, 5)

    def sql(self, sql):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(sql).fetchall()

    def records(self):
        return [(status, func, text, json.loads(raw).get("ai_result")) for status, func, text, raw in self.sql(
            "SELECT execution_status,function_name,report_text,input_json FROM game_events WHERE event_type IN ('feed','shake','env_change','walk_return','tick') ORDER BY rowid")]

    async def until(self, predicate):
        async def poll():
            while not predicate():
                await asyncio.sleep(.01)
        await asyncio.wait_for(poll(), 4)

    async def connect(self, result=VisionResult("banana", .91, 5, True), *, extra=False,
                      fail_stage=None, lost_stage=None, env=True, ai=True, on_action=None):
        async def detect():
            if isinstance(result, Exception):
                raise result
            return result
        session = GameSession(self.store, self.ids, {1:"statue"}, .12,
                              lambda *e:self.messages.append(e), lambda *a, **k:self.logs.append((a,k)),
                              detect, self.bridge if ai else None, extra, .01, satiety=self.clock)
        ready = asyncio.Event()
        async def write(packet):
            cmd = parse_command(packet)
            self.commands.append(cmd)
            # Stage by index after initial STATE. A dropped ACK may still mean execution occurred.
            index = len(self.commands)-1
            self.device.ack_mode = AckMode.FAILURE if index == fail_stage else AckMode.SUCCESS
            if on_action and cmd.code == CommandCode.ACTION:
                on_action(session, cmd)
            execution = self.device.receive(packet)
            if execution.packet and index != lost_stage:
                session.receive_event(execution.packet)
        task = asyncio.create_task(session.run(write, ready.set))
        self.tasks.append((session, task))
        await asyncio.wait_for(ready.wait(), 2)
        if env:
            session.receive_event(self.device.notify(EventCode.ENV, (240,550)))
            await self.until(lambda:session.environment is not None)
        return session, task

    def feed(self, session):
        packet = self.device.notify(EventCode.MENU_SELECT, (int(MenuId.FEED),))
        session.receive_event(packet)
        return packet

    async def advance(self, session, seconds):
        self.seconds += seconds
        session.notify_tick()
        session.notify_tick()  # 점검 신호가 겹쳐도 중복 차감하지 않는다.
        # 다음 ENV 처리를 확인해 앞선 tick의 추론과 ACK까지 기다린다.
        previous = session.environment
        session.receive_event(self.device.notify(EventCode.ENV, (240, 550)))
        await self.until(lambda: session.environment is not previous)

    async def test_tick_threshold_rearms_after_feeding(self):
        self.bridge.allow_degraded = False
        self.sql("UPDATE pets SET satiety=31 WHERE pet_id=1")
        s, _ = await self.connect(extra=True)
        await self.advance(s, 59)
        self.assertEqual(self.store.state().satiety, 31)
        await self.advance(s, 1)
        self.assertEqual(self.device.state_args[1], 30)
        self.assertFalse(self.runtime.inputs)
        await self.advance(s, 60)
        self.assertEqual(self.device.state_args[1], 29)
        self.assert_web_action((2, 10, 0))
        self.assertEqual(self.records()[0][3]["expected_rule"], "T2")
        self.assertEqual(self.runtime.inputs[0]["pet"]["satiety"], 29)
        self.assertEqual(self.runtime.inputs[0]["env"]["temp"], 24)
        self.assertIn(("boodi/pet/state", self.store.state().mqtt_state()), self.messages)
        await self.advance(s, 120)
        self.assertEqual(self.store.state().satiety, 27)
        self.assertEqual(len(self.records()), 1)
        self.feed(s)
        await self.until(lambda: len(self.records()) == 2 and self.records()[-1][0] == "success")
        self.assertEqual(self.store.state().satiety, 47)
        await self.advance(s, 18 * 60)
        self.assertEqual([x["event"] for x in self.runtime.inputs], ["tick", "food_seen", "tick"])
        self.assertEqual(self.store.state().satiety, 29)

    async def test_tick_sleep_and_wake(self):
        s, _ = await self.connect(extra=True)
        await self.advance(s, 30)
        s.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.SLEEP),)))
        await self.advance(s, 0)
        await self.advance(s, 59)
        self.assertEqual(self.store.state().satiety, 30)
        await self.advance(s, 1)
        self.assertEqual(self.store.state().satiety, 29)
        await self.advance(s, 120)
        self.assertEqual(self.store.state().satiety, 28)
        self.assertFalse(self.runtime.inputs)
        s.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.WAKE),)))
        await self.advance(s, 0)
        await self.advance(s, 0)
        self.assertEqual([x["event"] for x in self.runtime.inputs], ["tick"])
        self.assertFalse(self.store.state().sleeping)

    async def test_tick_walk_does_not_change_reward(self):
        s, _ = await self.connect(extra=True)
        self.device.start_walk()
        s.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.WALK),)))
        await self.until(lambda: s.walking)
        await self.advance(s, 60)
        self.assertEqual(self.device.state_args[1], 28)
        self.assertFalse(self.runtime.inputs)
        packet = self.device.finish_walk(2, ())[0]
        s.receive_walk(packet)
        await self.advance(s, 0)
        await self.advance(s, 0)
        self.assertEqual(self.store.state().energy, 52)
        self.assertEqual([x["event"] for x in self.runtime.inputs], ["walk_return", "tick"])

    async def test_tick_character_and_reconnect_preserve_remainder(self):
        s, task = await self.connect(extra=True)
        await self.advance(s, 40)
        s.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.SELECT_NYANGI),)))
        await self.advance(s, 0)
        await self.advance(s, 70)
        self.assertEqual(self.store.state().pet_id, 2)
        self.assertEqual(self.store.state().satiety, 29)
        s.close()
        await task
        self.seconds += 600
        s, _ = await self.connect(extra=True)
        await self.advance(s, 50)
        self.assertEqual(self.store.state().satiety, 28)
        s.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.SELECT_BOOGI),)))
        await self.advance(s, 0)
        self.assertEqual(self.store.state().satiety, 30)
        await self.advance(s, 20)
        self.assertEqual(self.store.state().satiety, 29)
        self.assertEqual([x["pet"]["pet_id"] for x in self.runtime.inputs], [2, 1])

    async def test_tick_waits_for_environment_and_clamps_at_zero(self):
        s, _ = await self.connect(extra=True, env=False)
        await self.advance(s, 3600)
        self.assertEqual(self.store.state().satiety, 0)
        self.assertFalse(self.runtime.inputs)
        await self.advance(s, 0)
        self.assertEqual(len(self.records()), 1)
        sent = len(self.commands)
        await self.advance(s, 655)
        self.assertEqual(len(self.commands), sent)
        self.feed(s)
        await self.until(lambda: len(self.records()) == 2 and self.records()[-1][0] == "success")
        self.assertEqual(self.store.state().satiety, 20)
        # DB 완료 직후에도 세션이 포만감 시계를 갱신 중일 수 있다. 가상 시간 이동 전 큐를 비운다.
        await self.advance(s, 0)
        await self.advance(s, 59)
        self.assertEqual(self.store.state().satiety, 20)
        await self.advance(s, 1)
        self.assertEqual(self.store.state().satiety, 19)

    async def test_tick_behind_running_feed_does_not_overwrite_it(self):
        self.runtime.release = threading.Event()
        s, _ = await self.connect(extra=True)
        self.feed(s)
        await self.until(self.runtime.started.is_set)
        self.seconds = 60
        s.notify_tick()
        s.notify_tick()
        self.assertEqual(self.store.state().satiety, 30)
        self.runtime.release.set()
        await self.advance(s, 0)
        self.assertEqual(self.store.state().satiety, 49)
        self.assertEqual(self.device.state_args[1], 49)
        self.assertEqual([x["event"] for x in self.runtime.inputs], ["food_seen"])

    async def test_tick_retries_only_uncommitted_loss(self):
        s, _ = await self.connect(extra=True)
        decay = self.store.decay_satiety
        self.store.decay_satiety = Mock(side_effect=sqlite3.OperationalError("locked"))
        await self.advance(s, 60)
        self.assertEqual(self.store.state().satiety, 30)
        self.store.decay_satiety = decay
        await self.advance(s, 0)
        await self.advance(s, 0)
        self.assertEqual(self.store.state().satiety, 29)
        self.assertEqual(len(self.runtime.inputs), 1)

    async def test_tick_sync_failure_keeps_committed_state(self):
        s, task = await self.connect(extra=True, lost_stage=1)
        self.seconds += 60
        s.notify_tick()
        await asyncio.wait_for(task, 3)
        self.assertFalse(self.runtime.inputs)
        self.assertEqual(self.store.state().satiety, 29)
        s, _ = await self.connect(extra=True)
        await self.advance(s, 0)
        self.assertEqual(self.device.state_args[1], 29)
        self.assertEqual(len(self.records()), 1)

    async def test_tick_without_ai_still_updates_state(self):
        s, _ = await self.connect(ai=False)
        await self.advance(s, 180)
        self.assertEqual(self.store.state().satiety, 27)
        self.assertEqual(self.device.state_args[1], 27)
        self.assertFalse(self.runtime.inputs)
        self.assertEqual(self.records(), [])
        with self.assertRaises(ValueError):
            self.store.decay_satiety(2, 1)
        with self.assertRaises(ValueError):
            self.store.decay_satiety(1, -1)

    async def test_tick_tired_once_then_sleep_rate(self):
        self.sql("UPDATE pets SET satiety=60,energy=19 WHERE pet_id=1")
        s, _ = await self.connect(extra=True)
        await self.advance(s, 60)
        self.assertEqual(self.records()[0][3]["expected_rule"], "T3")
        self.assertTrue(self.store.state().sleeping)
        await self.advance(s, 60)
        self.assertEqual(self.store.state().satiety, 59)
        await self.advance(s, 60)
        self.assertEqual(self.store.state().satiety, 58)
        self.assertEqual(len(self.runtime.inputs), 1)

    async def test_tick_unhappy_once(self):
        self.sql("UPDATE pets SET satiety=50,happiness=29 WHERE pet_id=1")
        s, _ = await self.connect(extra=True)
        await self.advance(s, 60)
        await self.advance(s, 60)
        self.assertEqual(self.records()[0][3]["expected_rule"], "T4")
        self.assertEqual(len(self.runtime.inputs), 1)

    async def wait_record(self):
        await self.until(lambda: bool(self.records()) and self.records()[-1][0] != "processing")
        return self.records()[-1]

    def assert_web_action(self, expected):
        self.assertEqual(self.device.last_action, expected)
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            event = history(db, 1, 1)["events"][0]
        self.assertEqual(event["execution_status"], "success")
        self.assertEqual(event["animation_id"], expected[0])

    async def test_start_signal_does_not_complete_action(self):
        path = self.path.with_name(STATUS_FILE)
        samples = []
        def started(session, cmd):
            for cid in [cmd.cmd_id + 1, cmd.cmd_id, cmd.cmd_id]:
                session.receive_event(self.device.notify(EventCode.ACTION_STARTED, (cid,)))
            samples.append((read_runtime_status(path)[0].get("action"), self.store.state().satiety,
                            self.records()[-1][0]))
        s, _ = await self.connect(on_action=started)
        self.feed(s)
        await self.wait_record()
        display, satiety, status = samples[0]
        self.assertEqual((display["animation_id"], display["pet_id"], satiety, status), (3, 1, 30, "processing"))
        self.assertEqual(self.store.state().satiety, 50)
        self.assertNotIn("action", read_runtime_status(path)[0])
        signals = [p for t,p in self.messages if t == "boodi/chat/out" and p.get("phase") == "started"]
        self.assertEqual(signals, [{"event_id": display["event_id"], "phase": "started"}])
        self.assertEqual(self.sql("SELECT event_id FROM game_events WHERE event_type='feed'")[0][0],
                         display["event_id"])

    async def test_lost_final_ack_after_start(self):
        def started(session, cmd):
            session.receive_event(self.device.notify(EventCode.ACTION_STARTED, (cmd.cmd_id,)))
        s, _ = await self.connect(on_action=started, lost_stage=1)
        self.feed(s)
        status, _, text, _ = await self.wait_record()
        self.assertEqual((status, text, self.store.state().satiety), ("unknown", None, 30))
        self.assertNotIn("action", read_runtime_status(self.path.with_name(STATUS_FILE))[0])

    async def test_web_camera_uses_one_food_event_per_feed_message(self):
        session, _ = await self.connect()
        session._detect = AsyncMock(side_effect=[
            VisionResult(None, 0, 5, photo=b"private-scene", photo_id="a"*32),
            VisionResult("banana", .9, 5, photo=b"private-food", photo_id="b"*32),
        ])
        bell = PendingBell()
        bell.attach(asyncio.get_running_loop(), session)
        processor = CommandProcessor(self.path, bell.ring, camera_session=bell.camera_session)

        def completed(key):
            return any(topic == "boodi/chat/out" and payload.get("request_id") == key
                       for topic, payload in self.messages)

        self.assertEqual(processor.submit("plain", "밥 먹었어?")[0], 202)
        await self.until(lambda: completed("plain"))
        session._detect.assert_not_awaited()
        self.assertEqual(processor.submit("plain", "밥주기")[0], 409)
        for key, text in (("miss", "밥 먹자!"), ("hit", "밥주기")):
            self.assertEqual(processor.submit(key, text)[0], 202)
            self.assertEqual(processor.submit(key, text)[0], 202)
            await self.until(lambda: completed(key))
            self.assertEqual(processor.submit(key, text)[0], 202)
            self.assertEqual(processor.submit(key, "재워줘")[0], 409)
        self.assertEqual(session._detect.await_count, 2)
        self.assertEqual([v["event"] for v in self.runtime.inputs], ["user_command", "food_seen", "food_seen"])
        self.assertIsNone(self.runtime.inputs[1]["vision"]["food"])
        self.assertEqual(self.runtime.inputs[2]["vision"]["food"], "banana")
        self.assertEqual(self.store.state().satiety, 50)
        self.assertEqual(bell.food_photo("a"*32), b"private-scene")
        self.assertEqual(bell.food_photo("b"*32), b"private-food")
        rows = self.sql("SELECT input_json FROM game_events")
        self.assertEqual(len(rows), 3)
        self.assertNotIn("private-", str(rows) + str(self.runtime.inputs) + str(self.messages))
        bell.detach(session)
        self.assertEqual(processor.submit("offline", "밥 줄게")[0], 503)

    async def test_web_camera_unavailable_explains_the_failure(self):
        processor = CommandProcessor(self.path, lambda _: None, camera_session=lambda: "session")
        processor.submit("offline-test", "밥주기")
        rec = self.bridge.run_pending_event(self.bridge.pending_events()[0], Mock(), camera_session="session",
                                            capture_food=lambda: (None, "vision_unavailable"))
        self.assertEqual(rec["db_status"], "failed")
        self.assertIn("웹캠", self.sql("SELECT report_text FROM game_events")[0][0])
        self.assertFalse(self.runtime.inputs)

    async def test_web_camera_does_not_fire_after_delay_or_reconnect(self):
        processor = CommandProcessor(self.path, lambda _: None, camera_session=lambda: "first")
        capture = Mock()
        for key, current in (("old", "first"), ("changed", "second")):
            processor.submit(key, "밥 줄게")
            if key == "old":
                self.sql("UPDATE game_events SET created_at='2000-01-01 12:00:00'")
            rec = self.bridge.run_pending_event(self.bridge.pending_events()[0], Mock(),
                                                camera_session=current, capture_food=capture)
            self.assertEqual(rec["db_status"], "failed")
        capture.assert_not_called()

    async def test_feed_success_and_duplicate(self):
        s,_ = await self.connect()
        packet = self.feed(s)
        s.receive_event(packet)
        status,func,text,rec = await self.wait_record()
        self.assertEqual((status,func), ("success","feed"))
        self.assert_web_action((3, 1, 1))
        self.assertEqual(self.store.state().satiety,50)
        self.assertEqual(self.device.state_args,(1,50,50,50,0))
        self.assertEqual(len(self.runtime.inputs),1)
        self.assertTrue(self.runtime.inputs[0]["vision"]["person"])
        self.assertEqual([r["cmd_id"] for r in rec["transport_results"]], [c.cmd_id for c in self.commands[1:]])
        self.assertEqual(text,rec["output_text"])
        await self.until(lambda: any(t=="boodi/chat/out" and p["text"]==text for t,p in self.messages))

    async def test_refusal(self):
        s,_=await self.connect(VisionResult("broccoli",.9,5))
        self.feed(s)
        status,func,_,rec=await self.wait_record()
        self.assertEqual((status,func,rec["expected_rule"]),("success","react","F5"))
        self.assert_web_action((5, 2, 2))
        self.assertEqual(self.store.state().satiety,30)

    async def test_low_conf(self):
        s,_=await self.connect(VisionResult("banana",.4999,5))
        self.feed(s)
        status,func,_,rec=await self.wait_record()
        self.assertEqual((status,func,rec["expected_rule"]),("success",None,"F4"))
        self.assertEqual(len(self.commands),1)

    async def test_multiple(self):
        s,_=await self.connect(VisionResult("multiple",.9,5,False))
        self.feed(s)
        _,func,_,rec=await self.wait_record()
        self.assertEqual((func,rec["expected_rule"]),(None,"F3"))
        self.assertIsNone(s.vision)
        self.assertFalse(any(t=="boodi/ai/vision" for t,_ in self.messages))

    async def test_no_food(self):
        s,_=await self.connect(VisionResult(None,0,5,True))
        self.feed(s)
        _,func,_,rec=await self.wait_record()
        self.assertEqual((func,rec["expected_rule"]),(None,"F2"))
        self.assertTrue(self.runtime.inputs[0]["vision"]["person"])

    async def test_vision_unavailable(self):
        s,_=await self.connect(VisionUnavailable())
        self.feed(s)
        status,func,text,rec=await self.wait_record()
        self.assertEqual((status,func,text),("failed",None,None))
        self.assertIn("vision_unavailable",rec["correction_reason"])
        self.assertFalse(self.runtime.inputs)
        self.assertEqual(len(self.commands),1)

    async def test_missing_environment(self):
        s,_=await self.connect(env=False)
        self.feed(s)
        status,func,text,rec=await self.wait_record()
        self.assertEqual((status,func,text),("failed",None,None))
        self.assertEqual(len(self.commands),1)
        self.assertEqual(self.store.state().satiety,30)

    async def test_failed_ack(self):
        s,_=await self.connect(fail_stage=1)
        self.feed(s)
        status,func,text,rec=await self.wait_record()
        self.assertEqual((status,func,text),("failed",None,None))
        self.assertEqual(self.store.state().satiety,30)
        self.assertEqual(rec["output_text"],"")

    async def test_lost_ack(self):
        s,task=await self.connect(lost_stage=1)
        self.feed(s)
        await asyncio.wait_for(task,3)
        status,func,text,rec=await self.wait_record()
        self.assertEqual((status,func,text),("unknown",None,None))
        self.assertEqual(self.store.state().satiety,30)
        self.assertEqual(rec["output_text"],"")
        self.assertEqual(self.device.action_runs,1)

    async def test_state_sync_failure_after_feed(self):
        s,_=await self.connect(fail_stage=2)
        self.feed(s)
        status,func,text,rec=await self.wait_record()
        self.assertEqual((status,func,text),("failed","feed",None))
        self.assertEqual(self.store.state().satiety,50)
        self.assertEqual(rec["output_text"],"")

    async def test_wake_before_feed(self):
        self.sql("UPDATE pets SET sleeping=1 WHERE pet_id=1")
        s,_=await self.connect()
        self.feed(s)
        status,func,_,rec=await self.wait_record()
        self.assertEqual((status,func),("success","feed"))
        self.assertTrue(rec["wake_before"])
        self.assertEqual(self.store.state().sleeping,0)
        self.assertEqual(self.store.state().satiety,50)
        self.assertEqual([cmd.code for cmd in self.commands], [CommandCode.STATE,CommandCode.ACTION,CommandCode.STATE,CommandCode.ACTION,CommandCode.STATE])

    async def test_wake_failure(self):
        self.sql("UPDATE pets SET sleeping=1 WHERE pet_id=1")
        s,_=await self.connect(fail_stage=1)
        self.feed(s)
        status,func,text,rec=await self.wait_record()
        self.assertEqual((status,func,text),("failed",None,None))
        self.assertEqual(rec["execution_results"]["call"],"skipped")
        self.assertEqual(self.store.state().sleeping,1)
        self.assertEqual(self.store.state().satiety,30)

    async def test_disconnect_during_llm(self):
        self.runtime.release=threading.Event()
        s,task=await self.connect()
        self.feed(s)
        await self.until(self.runtime.started.is_set)
        s.close()
        self.runtime.release.set()
        await asyncio.wait_for(task,3)
        status,func,text,rec=await self.wait_record()
        self.assertEqual((status,func,text),("failed",None,None))
        self.assertEqual(rec["execution_error"],"session_closed")
        self.assertEqual(len(self.commands),1)

    async def test_real_runtime_http_contract(self):
        requests_seen=[]
        class FakeLLM(BaseHTTPRequestHandler):
            def send_json(self, obj):
                body=json.dumps(obj).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Length",str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def do_GET(self):
                self.send_json({"data":[{"id":"boodi-exp03"}]})
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests_seen.append(body)
                self.send_json({"choices":[{"message":{"tool_calls":[{"function":{"name":"feed","arguments":"{\"food\":\"banana\"}"}}],"content":"좋아하는 바나나다! 잘 먹을게 부기~"},"finish_reason":"stop"}]})
        with HTTPServer(("127.0.0.1",0),FakeLLM) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                self.bridge.runtime=LLMRuntime(version="exp03",url=f"http://127.0.0.1:{server.server_port}",timeout=2)
                session,_=await self.connect()
                self.feed(session)
                status,func,text,rec=await self.wait_record()
                self.assertEqual((status,func),("success","feed"))
                self.assertEqual(rec["model_version"],"exp03")
                self.assertEqual(rec["predicted_call"][0]["name"],"feed")
                self.assertEqual(len(requests_seen),1)
                sent=json.loads(requests_seen[0]["messages"][1]["content"])
                self.assertIn("hint",sent)
                self.assertEqual(sent["vision"]["food"],"banana")
                self.assertEqual(self.store.state().satiety,50)
            finally:
                server.shutdown()
                thread.join(2)

    async def test_runtime_exception_no_action(self):
        self.bridge.runtime.ask=Mock(side_effect=RuntimeError("model mismatch"))
        s,_=await self.connect()
        self.feed(s)
        status,func,text,rec=await self.wait_record()
        self.assertEqual((status,func,text),("failed",None,None))
        self.assertEqual(rec["correction_reason"],["runtime:RuntimeError"])
        self.assertEqual(len(self.commands),1)

    async def test_legacy_mode(self):
        s,_=await self.connect(ai=False)
        self.feed(s)
        await self.until(lambda:any(t=="boodi/chat/out" for t,_ in self.messages))
        self.assertFalse(self.runtime.inputs)
        self.assertEqual(self.device.last_action,(5,2,2))
        self.assertEqual(self.store.state().satiety,30)

    async def test_extra_shake(self):
        self.bridge.allow_degraded = False
        s,_=await self.connect(extra=True)
        s.receive_event(self.device.notify(EventCode.SHAKE,()))
        _,func,_,rec=await self.wait_record()
        self.assertEqual((func,rec["expected_rule"]),("react","S6"))
        self.assert_web_action((1, 9, 3))
        self.assertEqual(self.store.state().happiness,55)
        self.assertEqual(self.device.state_args,(1,30,55,50,0))

    async def test_extra_env_threshold_and_duplicate(self):
        self.bridge.allow_degraded = False
        s,_=await self.connect(extra=True)
        s.receive_event(self.device.notify(EventCode.ENV,(310,750)))
        _,func,_,rec=await self.wait_record()
        self.assertEqual((func,rec["expected_rule"]),("react","E2"))
        self.assert_web_action((5, 20, 2))
        s.receive_event(self.device.notify(EventCode.ENV,(320,760)))
        await asyncio.sleep(.06)
        self.assertEqual(len(self.runtime.inputs),1)

    async def test_web_walk_controls_and_live_status(self):
        session, _ = await self.connect(extra=True)
        bell = PendingBell()
        bell.attach(asyncio.get_running_loop(), session)
        self.addCleanup(bell.detach, session)
        processor = CommandProcessor(self.path, bell.ring, camera_session=bell.camera_session,
                                     walk_target=bell.walk_target)
        path = self.path.with_name(STATUS_FILE)
        self.assertEqual(processor.submit("none", "산책 종료")[0], 503)
        self.assertEqual(processor.submit("start", "산책 가자!")[0], 202)
        await self.until(lambda: self.device.walk_id is not None)
        walk_id = self.device.walk_id
        self.assertEqual(self.commands[-1].code, CommandCode.WALK_START)
        for zone, name in enumerate(("no_data", "campus", "outside", "no_fix")):
            session.receive_event(self.device.notify(EventCode.WALK_PROGRESS, (walk_id, 0, zone)))
            await self.until(lambda: read_runtime_status(path)[0].get("walk_zone") == name)
            self.assertEqual(self.messages[-1], ("boodi/system/status", read_runtime_status(path)[0]))
        self.assertEqual(processor.submit("active", "산책 시작")[0], 503)
        self.assertEqual(processor.submit("finish", "산책종료")[0], 202)
        await self.until(lambda: bool(self.device.walk_packets))
        self.assertEqual(self.commands[-1].code, CommandCode.WALK_FINISH)
        self.assertEqual(self.commands[-1].args, (walk_id,))
        self.assertFalse(self.runtime.inputs)
        session.receive_walk(self.device.walk_packets[0])
        status, _, _, result = await self.wait_record()
        self.assertEqual(status, "success")
        self.assertNotEqual(result.get("report", {}).get("reason"), "short_campus_walk")
        self.assertFalse(read_runtime_status(path)[0]["walking"])
        self.assertNotIn("walk_zone", read_runtime_status(path)[0])
        self.assertIsNone(bell.walk_target())
        self.assertEqual(self.sql("SELECT execution_status FROM game_events WHERE request_id IS NOT NULL"),
                         [("success",), ("success",)])

    async def test_walk_request_does_not_follow_a_new_walk_or_connection(self):
        processor = CommandProcessor(self.path, lambda _: None, walk_target=lambda: ("current", 42))
        send = Mock()
        for key, session, walk_id in (("other", "current", 43), ("new", "next", 42), ("old", "current", 42)):
            self.assertEqual(processor.submit(key, "산책 종료")[0], 202)
            if key == "old":
                self.sql("UPDATE game_events SET created_at='2000-01-01 12:00:00'")
            rec = self.bridge.run_pending_event(self.bridge.pending_events()[0], send, walking=True,
                                                camera_session=session, walk_id=walk_id)
            self.assertEqual(rec["db_status"], "failed")
            self.assertEqual(rec["output_text"], "")
        send.assert_not_called()

    async def test_walk_start_requires_successful_ack(self):
        processor = CommandProcessor(self.path, lambda _: None, camera_session=lambda: "current")
        for status in ("unknown", "failed"):
            self.assertEqual(processor.submit(status, "산책 시작")[0], 202)
            rec = self.bridge.run_pending_event(self.bridge.pending_events()[0], lambda *_: {"status": status},
                                                camera_session="current")
            self.assertEqual(rec["db_status"], status)
            self.assertEqual(rec["output_text"], "")
        self.assertFalse(self.runtime.inputs)

    async def test_short_walk_report_for_each_character(self):
        for character, ending, seconds in ((1, "부기!", 1), (2, "냥!", 30), (3, "찌!", 59)):
            before = self.store.select_character(character)
            session, task = await self.connect(extra=True)
            walk_id = self.device.start_walk()
            session.receive_event(self.device.notify(EventCode.WALK_PROGRESS, (walk_id, seconds, 1)))
            session.receive_walk(self.device.finish_walk(0, ())[0])
            await self.until(lambda: len(self.records()) == character)
            status, _, text, result = await self.wait_record()
            self.assertEqual(status, "success")
            self.assertTrue(text.endswith(ending), text)
            self.assertEqual(result["report"]["reason"], "short_campus_walk")
            self.assertEqual(self.store.state().energy, before.energy)
            self.assertNotIn("_report", self.runtime.inputs[-1])
            session.close()
            await task

    async def test_long_walk_settles_only_the_summary_once(self):
        session, _ = await self.connect(extra=True)
        walk_id = self.device.start_walk()
        seconds = 65536
        session.receive_event(self.device.notify(EventCode.WALK_PROGRESS, (walk_id, seconds, 1)))
        await self.until(lambda: session.walk_id == walk_id)
        self.assertEqual(read_runtime_status(self.path.with_name(STATUS_FILE))[0]["walk_seconds"], seconds)
        self.assertEqual(self.store.state().energy, 50)
        packet = self.device.finish_walk(seconds // 60, ())[0]
        session.receive_walk(packet)
        await self.wait_record()
        session.receive_walk(packet)
        await self.until(lambda: sum(c.code == CommandCode.WALK_ACK for c in self.commands) == 2)
        self.assertEqual(self.store.state().energy, 90)
        self.assertEqual(len(self.runtime.inputs), 1)

    async def test_extra_walk(self):
        self.bridge.allow_degraded = False
        s,_=await self.connect(extra=True)
        self.device.start_walk()
        packets=self.device.finish_walk(25,(1,))
        s.receive_walk(packets[0])
        _,func,_,rec=await self.wait_record()
        self.assertEqual((func,rec["expected_rule"]),("react","W1"))
        self.assert_web_action((1, 17, 3))
        self.assertEqual(self.store.state().energy,90)
        self.assertEqual(self.runtime.inputs[0]["pet"]["energy"],50)
        self.assertEqual(self.runtime.inputs[0]["walk"]["hp_gain"],40)
        s.receive_walk(packets[0])
        await asyncio.sleep(.1)
        self.assertEqual(self.store.state().energy,90)
        self.assertEqual(len(self.runtime.inputs),1)


class VisionHTTPTests(unittest.TestCase):
    def test_http_contract(self):
        model = Mock()
        camera=Mock()
        camera.s=None
        model.wait_for_food.side_effect=[
            {"food":"banana","conf":.4999,"latency_ms":3,"person":True,
             "photo":b"\xff\xd8\xff" + b"x"*2048 + b"\xff\xd9"},
            {"food":"multiple","conf":.9,"latency_ms":4,"person":False,"photo":b"\xff\xd8\xffmany\xff\xd9"},
            {"food":None,"conf":0,"latency_ms":3,"person":None,"photo":b"\xff\xd8\xffnone\xff\xd9"},
            {"food":None,"conf":0,"latency_ms":None,"person":None},
            ValueError("camera failure")]
        detector=Detector(model,"0",3,Mock(return_value=camera))
        with VisionHTTPServer(("127.0.0.1",0),detector) as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                client=VisionClient(2,"127.0.0.1",server.server_port)
                a,b,c=client.detect(),client.detect(),client.detect()
                self.assertEqual((a.food,a.conf,a.person),("banana",.4999,True))
                self.assertEqual(len(a.photo),2053)
                self.assertNotIn("photo",a.detection_payload())
                self.assertNotIn("photo_id",a.payload())
                self.assertEqual(b.photo,b"\xff\xd8\xffmany\xff\xd9")
                self.assertEqual(c.photo,b"\xff\xd8\xffnone\xff\xd9")
                self.assertNotIn("photo",c.detection_payload())
                self.assertEqual((b.food,b.person),("multiple",False))
                self.assertIsNone(c.food)
                self.assertGreaterEqual(c.latency_ms,0)
                self.assertNotIn("person",a.payload())
                self.assertTrue(a.detection_payload()["person"])
                with self.assertRaises(VisionUnavailable):client.detect()
                with self.assertRaises(VisionUnavailable):client.detect()
                self.assertEqual(camera.release.call_count,5)
            finally:
                server.shutdown()
                worker.join(2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
