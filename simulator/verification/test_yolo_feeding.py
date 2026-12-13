import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call

from app import create_app
from arduino.device import VirtualArduino
from control import ControlPanel
from jetson.game import GameUnavailable, SimulatorGame
from jetson.peer import VirtualJetson
from yolo_input import YoloInput


class YoloFeedTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        database = Path(temp.name) / "game.db"
        specs = Path(__file__).resolve().parents[2] / "docs" / "specifications"
        with closing(sqlite3.connect(database)) as db:
            for filename in ("ddl.sql", "seed-dev.sql"):
                db.executescript((specs / filename).read_text(encoding="utf-8"))
        self.game = SimulatorGame(database, {})
        self.mqtt = Mock()
        self.result = {"food": "banana", "conf": 0.80678, "latency_ms": 13.2, "person": True}
        self.detect = Mock(return_value=self.result)
        self.panel = ControlPanel(VirtualArduino(), VirtualJetson(), self.game, self.mqtt,
                                  yolo_input=self.detect)
        self.panel.dispatch("connection", {"connected": True})
        self.panel.dispatch("env", {"temperature": 24, "humidity": 60})

    def test_menu_retry_and_direct_action(self) -> None:
        self.assertEqual(self.panel.snapshot()["vision_mode"], "yolo")
        self.detect.assert_not_called()
        self.panel.dispatch("ack-mode", {"mode": "lost"})
        pending = self.panel.dispatch("menu", {"menu_id": 1})
        self.assertEqual(pending["vision"], self.result)
        self.assertEqual(self.game.state().satiety, 30)
        self.mqtt.publish.assert_any_call("boodi/ai/vision", {
            "food": "banana", "conf": 0.80678, "latency_ms": 13.2,
        })
        self.panel.dispatch("ack-mode", {"mode": "success"})
        self.panel.dispatch("resend-command", {})
        self.detect.assert_called_once_with()
        self.assertEqual(self.game.state().satiety, 50)
        self.panel.dispatch("command", {"code": "action", "animation_id": 3, "led_id": 1, "sound_id": 1})
        self.assertEqual(self.detect.call_count, 2)
        self.assertEqual(self.game.state().satiety, 70)
        self.assertIsNone(self.panel.dispatch("connection", {"connected": False})["vision"])

    def test_detection_failure_does_not_reuse_previous_food(self) -> None:
        self.panel.dispatch("menu", {"menu_id": 1})
        self.mqtt.reset_mock()
        for food, confidence in [(None, 0.0), ("multiple", 0.99), ("banana", 0.79999)]:
            self.detect.return_value = dict(self.result, food=food, conf=confidence)
            state = self.panel.dispatch("menu", {"menu_id": 1})
            self.assertEqual(state["last_action"], (5, 2, 2))
            self.assertEqual(self.game.state().satiety, 50)
        published = [c for c in self.mqtt.publish.call_args_list if c.args[0] == "boodi/ai/vision"]
        self.assertEqual(published, [call("boodi/ai/vision", {
            "food": "banana", "conf": 0.79999, "latency_ms": 13.2,
        })])

    def test_automatic_mode_rejects_manual_input_and_reports_camera_error(self) -> None:
        client = create_app(self.panel, 5100).test_client()
        url = "http://127.0.0.1:5100"
        token = client.get("/api/session", base_url=url).json["csrf_token"]
        headers = {"Origin": url, "X-CSRF-Token": token}
        rejected = client.post("/api/actions", base_url=url, headers=headers,
                               json={"action": "vision", "food": "banana"})
        self.assertEqual(rejected.status_code, 400)
        self.detect.assert_not_called()
        self.panel.dispatch("menu", {"menu_id": 1})
        self.detect.side_effect = GameUnavailable("영상 입력 실패")
        failed = client.post("/api/actions", base_url=url, headers=headers,
                             json={"action": "menu", "menu_id": 1})
        self.assertEqual(failed.status_code, 503)
        self.assertIsNone(self.panel.snapshot()["vision"])
        self.assertEqual(self.game.state().satiety, 50)

    def test_ai_receives_fresh_result_without_duplicate_settlement(self) -> None:
        self.panel.ai_bridge = Mock()
        run = self.panel.ai_bridge.run_event
        run.return_value = {"db_status": "success", "event_id": "test"}
        self.panel.dispatch("menu", {"menu_id": 1})
        self.assertEqual(run.call_args.kwargs["vision"], self.result)
        self.assertEqual(self.game.state().satiety, 30)


class YoloSourceTests(unittest.TestCase):
    def test_no_fallback_for_missing_model_or_remote_source(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "missing.pt"
            with self.assertRaises(RuntimeError):
                YoloInput(str(path), "0")
            path.touch()
            with self.assertRaises(RuntimeError):
                YoloInput(str(path), "https://example.org/frame.jpg")

    def test_read_failure_and_inference_error_release_camera(self) -> None:
        detect = YoloInput.__new__(YoloInput)
        detect._source = "0"
        detect._open = Mock()
        detect._vision = Mock()
        detect._vision.wait_for_food.side_effect = [{"latency_ms": None}, RuntimeError("private path")]
        for _ in range(2):
            with self.assertRaises(GameUnavailable) as caught:
                detect()
            self.assertNotIn("private path", str(caught.exception))
        self.assertEqual(detect._open.return_value.release.call_count, 2)
