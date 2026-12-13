"""실물/GPU 없는 통합 검사. 기존 가상 Arduino의 실제 패킷 코덱 및 SQLite 사용."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "simulator"))
from arduino.device import AckMode, VirtualArduino
from ble_codec import CommandCode, EventCode, parse_event
from jetson.peer import VirtualJetson
from jetson.game import SimulatorGame
from control import ControlPanel
from jetson.ai_bridge import AIEventBridge, binary_action, build_situation
from llm.guard import Guard


class MockRuntime:
    """정확도 시험이 아님: 일부러 함수 누락/서버 오류를 넣어 Guard와 연결 확인."""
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


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "test.db"
        with closing(sqlite3.connect(self.path)) as db:
            for name in ("ddl.sql", "seed-dev.sql"):
                db.executescript((ROOT / "docs/specifications" / name).read_text(encoding="utf-8"))
        self.game = SimulatorGame(self.path, {1: "statue"})
        self.arduino = VirtualArduino(frozenset({1}))
        self.arduino.connected = True
        self.peer = VirtualJetson(frozenset({1}))
        self.sent = []
        self.published = []
        self.runtime = MockRuntime()
        self.bridge = AIEventBridge(self.path, self.runtime, allow_degraded=True)

    def send(self, code, args):
        self.sent.append((int(code), args))
        packet = self.peer.command(CommandCode(int(code)), args)
        execution = self.arduino.receive(packet)
        if execution.packet is None:
            return "unknown"
        _, kind, ack = parse_event(execution.packet)
        self.assertEqual(kind, EventCode.EXEC_ACK)
        self.assertEqual(ack[0], self.peer.last_command.cmd_id)
        return "success" if ack[1] == 0 else "failed"

    def food(self, eid="e1", food="banana", conf=.9, env=(24, 55)):
        return self.bridge.run_event(eid, "food_seen", self.send, environment=env,
                                     vision={"food":food,"conf":conf,"person":True},
                                     publish=lambda topic, payload: self.published.append((topic,payload)))

    def row(self, eid):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return dict(db.execute("SELECT * FROM game_events WHERE event_id=?", (eid,)).fetchone())

    def test_input_and_mapping(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            x = build_situation(db.execute("SELECT * FROM pets WHERE pet_id=1").fetchone(), "e", "food_seen", environment=(24,55))
        self.assertEqual(x["pet"]["character"], "boogi")
        self.assertEqual(x["pet"]["traits"], {"appetite":80,"active":30,"grumpy":20})
        self.assertIsNone(x["pet"]["adult"])
        self.assertIsNone(x["pet"]["intimacy"])
        call = {"name":"react","arguments":{"emotion":"refuse","led":"yellow","pattern":"slow","sound":"warn"}}
        with self.assertRaises(ValueError): binary_action(call)
        self.assertEqual(binary_action(call, allow_degraded=True)[0], (5,2,2))
        self.assertTrue(binary_action(call, allow_degraded=True)[1])

    def test_feed_and_duplicate(self):
        rec = self.food()
        self.assertEqual(rec["expected_rule"], "F8")
        self.assertEqual(rec["validation_status"], "corrected")
        self.assertEqual(rec["db_status"], "success")
        self.assertEqual(self.sent, [(1,(3,1,1)), (2,(1,50,50,50,0))])
        self.assertEqual(self.game.state().satiety, 50)
        row = self.row("e1")
        self.assertEqual(row["function_name"], "feed")
        self.assertEqual(row["validation_status"], "fallback")  # DB contract
        self.assertEqual(row["report_text"], rec["output_text"])
        self.assertEqual(json.loads(row["input_json"])["ai_result"]["validation_status"], "corrected")
        self.assertTrue(self.food()["duplicate"])
        self.assertEqual(self.runtime.count, 1)
        self.assertEqual(self.arduino.action_runs, 1)

    def test_refuse_and_low_conf(self):
        rec = self.food(food="broccoli")
        self.assertEqual(rec["expected_rule"], "F5")
        self.assertEqual(self.sent, [(1,(5,2,2))])
        self.assertEqual(self.game.state().satiety, 30)
        self.sent.clear()
        rec = self.food("e2", conf=.4999)
        self.assertEqual(rec["expected_rule"], "F4")
        self.assertEqual(self.sent, [])
        self.assertEqual(self.game.state().satiety, 30)

    def test_failure_and_unknown(self):
        for mode, status in [(AckMode.FAILURE,"failed"), (AckMode.LOST,"unknown")]:
            self.arduino.ack_mode = mode
            rec = self.food(status)
            self.assertEqual(rec["db_status"], status)
            self.assertEqual(rec["output_text"], "")
            self.assertEqual(self.game.state().satiety, 30)
            self.assertIsNone(self.row(status)["report_text"])
            self.assertIsNone(self.row(status)["function_name"])
            self.assertTrue(self.food(status)["duplicate"])
        self.assertEqual(self.arduino.action_runs, 1)  # lost may really execute, not recorded as confirmed

    def test_wake_then_feed(self):
        self.game.set_test_state(30,50,50,1)
        rec = self.food()
        self.assertTrue(rec["wake_before"])
        self.assertEqual(self.sent, [(1,(0,0,0)),(2,(1,30,50,50,0)),(1,(3,1,1)),(2,(1,50,50,50,0))])
        self.assertEqual(self.game.state().sleeping, 0)
        self.assertEqual(self.game.state().satiety, 50)

    def test_wake_failed(self):
        self.game.set_test_state(30,50,50,1)
        self.arduino.ack_mode = AckMode.FAILURE
        rec = self.food()
        self.assertEqual(rec["execution_results"]["call"], "skipped")
        self.assertEqual(self.sent, [(1,(0,0,0))])
        self.assertEqual(self.game.state().sleeping, 1)
        self.assertEqual(rec["output_text"], "")

    def test_partial_wake(self):
        self.game.set_test_state(30,50,50,1)
        def send(code,args):
            self.arduino.ack_mode = AckMode.FAILURE if args==(3,1,1) else AckMode.SUCCESS
            return self.send(code,args)
        rec = self.bridge.run_event("partial", "food_seen", send, environment=(24,55), vision={"food":"banana","conf":.9})
        self.assertEqual(rec["db_status"], "failed")
        self.assertEqual(self.game.state().sleeping, 0)
        self.assertEqual(self.game.state().satiety, 30)
        self.assertEqual(rec["output_text"], "")

    def test_wake_state_ack_failure(self):
        self.game.set_test_state(30,50,50,1)
        def send(code,args):
            self.arduino.ack_mode = AckMode.FAILURE if int(code)==2 else AckMode.SUCCESS
            return self.send(code,args)
        rec = self.bridge.run_event("w", "food_seen", send, environment=(24,55), vision={"food":"banana","conf":.9})
        self.assertEqual(rec["execution_results"]["call"], "skipped")
        self.assertEqual(self.game.state().sleeping, 1)
        self.assertEqual(self.game.state().satiety, 30)

    def test_feed_state_ack_failure(self):
        def send(code,args):
            self.arduino.ack_mode = AckMode.FAILURE if int(code)==2 else AckMode.SUCCESS
            return self.send(code,args)
        rec = self.bridge.run_event("f", "food_seen", send, environment=(24,55), vision={"food":"banana","conf":.9})
        self.assertEqual(rec["db_status"], "failed")
        self.assertEqual(rec["state_sync_status"], "failed")
        self.assertEqual(rec["output_text"], "")
        self.assertEqual(self.game.state().satiety, 50)  # confirmed ACTION cannot be undone
        self.assertEqual(self.row("f")["function_name"], "feed")

    def test_no_env_blocks(self):
        rec = self.food(env=None)
        self.assertEqual(rec["db_status"], "failed")
        self.assertEqual(self.sent, [])

    def test_user_status_and_dedupe(self):
        self.runtime.calls = [{"name":"get_status","arguments":{}}]
        rec = self.bridge.run_event("e", "user_command", self.send, user="기분 어때?", request_id="r1", environment=(24,55))
        self.assertEqual(rec["db_status"], "success")
        self.assertEqual(self.sent, [])
        self.assertEqual(self.row("e")["function_name"], "get_status")
        self.assertTrue(self.bridge.run_event("e2", "user_command", self.send, user="기분 어때?", request_id="r1")["duplicate"])

    def test_user_server_error(self):
        self.runtime.error = "timeout"
        rec = self.bridge.run_event("e", "user_command", self.send, user="놀자", request_id="r1")
        self.assertEqual(rec["db_status"], "failed")
        self.assertEqual(self.sent, [])
        self.assertEqual(rec["output_text"], "")
        self.assertEqual(self.row("e")["report_text"], rec["system_report"])

    def test_server_model_mismatch(self):
        with patch.object(self.runtime,"ask",side_effect=RuntimeError("model mismatch")):
            rec = self.food()
        self.assertEqual(rec["db_status"], "failed")
        self.assertEqual(self.sent, [])

    def test_walk_not_settled_twice(self):
        # 엔진이 이미 50 -> 75 정산한 상황; AI는 보고만 수행.
        self.game.set_test_state(30,50,75,0)
        rec = self.bridge.run_event("walk", "walk_return", self.send, environment=(24,55),
              walk={"session_id":"w1","campus_minutes":10,"place_ids":["statue"],"hp_gain":25}, pre_walk_energy=50)
        self.assertEqual(rec["expected_rule"], "W1")
        self.assertEqual(self.game.state().energy, 75)

    def test_strict_effect_mapping(self):
        self.bridge.allow_degraded = False
        rec = self.food(food="broccoli")
        self.assertEqual(rec["db_status"], "failed")
        self.assertEqual(self.sent, [])
        self.assertEqual(rec["output_text"], "")

    def test_simulator_control_feed(self):
        panel = ControlPanel(self.arduino,self.peer,self.game,ai_bridge=self.bridge)
        panel.dispatch("env",{"temperature":24,"humidity":55})
        panel.dispatch("vision",{"food":"banana","confidence_percent":70,"latency_ms":10})
        # 기존 가상 0.8 임계값을 재적용하지 않음 (Guard 0.5 기준).
        panel.dispatch("menu",{"menu_id":1})
        self.assertEqual(self.game.state().satiety, 50)
        self.assertEqual(self.arduino.action_runs, 1)
        self.assertFalse(panel.snapshot()["can_resend_command"])
        with self.assertRaises(ValueError): panel.dispatch("resend-command",{})

    def test_legacy_default_unchanged(self):
        panel = ControlPanel(self.arduino,self.peer,self.game)
        panel.dispatch("env",{"temperature":24,"humidity":55})
        panel.dispatch("vision",{"food":"banana","confidence_percent":70,"latency_ms":10})
        panel.dispatch("menu",{"menu_id":1})
        self.assertEqual(self.game.state().satiety, 30)


if __name__ == "__main__":
    unittest.main(verbosity=2)
