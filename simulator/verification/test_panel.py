import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from app import create_app
from arduino.device import AckMode, GpsFix, VirtualArduino
from ble_codec import (
    Command,
    CommandCode,
    EventCode,
    encode_command,
    encode_event,
    encode_walk,
    parse_event,
)
from control import ControlPanel
from jetson.game import SimulatorGame
from jetson.peer import VirtualJetson


class PacketTests(unittest.TestCase):
    def test_specification_vectors(self) -> None:
        self.assertEqual(parse_event(bytes.fromhex("07000303")), (7, EventCode.MENU_SELECT, (3,)))
        self.assertEqual(encode_event(8, EventCode.MENU_SELECT, (4,)).hex(), "08000304")
        self.assertEqual(parse_event(bytes.fromhex("09000305")), (9, EventCode.MENU_SELECT, (5,)))
        self.assertEqual(encode_event(1, EventCode.ENV, (240, 600)).hex(), "010001f0005802")
        self.assertEqual(encode_command(Command(17, CommandCode.ACTION, (3, 1, 1))).hex(), "1100000001030101")
        self.assertEqual(encode_event(2, EventCode.EXEC_ACK, (17, 0)).hex(), "0200041100000000")
        self.assertEqual(encode_walk(1, 25, (1,))[0].hex(), "01000000000000000001190001")

    def test_fragments_out_of_order_and_conflict(self) -> None:
        codes = frozenset(range(1, 11))
        peer = VirtualJetson(codes)
        packets = encode_walk(17, 25, tuple(sorted(codes)))
        self.assertTrue(all(len(data) <= 20 for data in packets))
        self.assertIsNone(peer.receive_walk(packets[1]))
        self.assertIsNone(peer.receive_walk(packets[1]))
        self.assertEqual(peer.receive_walk(packets[0]).places, tuple(sorted(codes)))
        peer.receive_walk(packets[1])
        with self.assertRaises(ValueError):
            peer.receive_walk(encode_walk(17, 26, tuple(sorted(codes)))[0])
        peer.disconnect()
        self.assertIsNone(peer.receive_walk(packets[0]))
        self.assertEqual(peer.receive_walk(packets[1]).session_id, 17)

    def test_invalid_values(self) -> None:
        with self.assertRaises(ValueError):
            encode_event(1, EventCode.ENV, (240, 1001))
        with self.assertRaises(ValueError):
            encode_walk(17, 20, (1, 1))
        with self.assertRaises(ValueError):
            parse_event(b"\x01\x00\x02\x00")


class DeviceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.arduino = VirtualArduino()
        self.arduino.connected = True
        self.peer = VirtualJetson()

    def test_lost_ack_and_identical_retry(self) -> None:
        packet = self.peer.command(CommandCode.ACTION, (3, 1, 1))
        self.arduino.ack_mode = AckMode.LOST
        self.assertIsNone(self.arduino.receive(packet).packet)
        self.assertEqual(self.arduino.action_runs, 1)
        self.arduino.connected = False
        self.arduino.connected = True
        self.arduino.ack_mode = AckMode.SUCCESS
        replay = self.arduino.receive(self.peer.resend_command())
        self.assertTrue(replay.duplicate)
        self.assertEqual(parse_event(replay.packet)[2], (1, 0))
        conflict = self.arduino.receive(encode_command(Command(1, CommandCode.ACTION, (4, 1, 1))))
        self.assertEqual(parse_event(conflict.packet)[2], (1, 1))
        self.assertEqual(self.arduino.action_runs, 1)

    def test_failure_and_sequence_wrap(self) -> None:
        self.arduino.sequence = 65535
        self.arduino.ack_mode = AckMode.FAILURE
        packet = self.peer.command(CommandCode.ACTION, (3, 1, 1))
        execution = self.arduino.receive(packet)
        self.assertEqual(parse_event(execution.packet), (0, EventCode.EXEC_ACK, (1, 1)))
        self.assertEqual(self.arduino.action_runs, 0)

    def test_offline_walk_and_walk_ack(self) -> None:
        self.arduino.connected = False
        session_id = self.arduino.start_walk()
        self.assertEqual(self.arduino.finish_walk(10, ()), ())
        with self.assertRaises(ValueError):
            self.arduino.start_walk()
        with self.assertRaises(ValueError):
            self.arduino.resend_walk()
        self.arduino.connected = True
        first = self.arduino.resend_walk()
        self.assertEqual(self.arduino.resend_walk(), first)
        self.assertEqual(self.peer.receive_walk(first[0]).session_id, session_id)
        unknown = self.peer.command(CommandCode.WALK_ACK, (session_id % (2**64 - 1) + 1,))
        self.assertEqual(self.arduino.receive(unknown).result, 1)
        self.assertTrue(self.arduino.walk_packets)
        ack = self.peer.command(CommandCode.WALK_ACK, (session_id,))
        self.assertEqual(self.arduino.receive(ack).result, 0)
        self.assertFalse(self.arduino.walk_packets)
        self.assertEqual(self.arduino.receive(ack).result, 0)


class PanelTests(unittest.TestCase):
    def test_dashboard_qr_requires_local_session_and_private_url(self) -> None:
        host = "http://127.0.0.1:15010"
        route = "/api/dashboard-qr.svg"
        control = ControlPanel(VirtualArduino(), VirtualJetson())
        preview = create_app(control, 15010).test_client()
        preview_session = preview.get("/api/session", base_url=host).json
        self.assertTrue(preview_session["dashboard_test"])
        self.assertEqual(preview_session["dashboard_url"], "http://127.0.0.1:5000/")
        self.assertEqual(preview.get(route, base_url=host).status_code, 200)
        for invalid in ("http://127.0.0.1/", "http://8.8.8.8/", "http://user@192.168.10.20/",
                        "ftp://192.168.10.20/", "http://192.168.10.20:0/", "http://192.168.10.20/?token=foo"):
            with self.subTest(url=invalid), self.assertRaises(ValueError):
                create_app(control, 15010, dashboard_url=invalid)
        dashboard_url = "http://192.168.10.20:5000/"
        client = create_app(control, 15010, dashboard_url=dashboard_url).test_client()
        self.assertEqual(client.get(route, base_url=host).status_code, 403)
        configured_session = client.get("/api/session", base_url=host).json
        self.assertEqual(configured_session["dashboard_url"], dashboard_url)
        self.assertFalse(configured_session["dashboard_test"])
        qr = client.get(route, base_url=host)
        self.assertEqual(qr.status_code, 200)
        self.assertEqual(qr.mimetype, "image/svg+xml")
        self.assertEqual(qr.headers["Cache-Control"], "no-store")
        self.assertEqual(client.get(route, base_url="http://example.test").status_code, 403)

    def test_menu_walk_validates_duration_and_preserves_pending_summary(self) -> None:
        panel = ControlPanel(VirtualArduino(), VirtualJetson())
        for minutes in (-1, 65536, True, "5"):
            with self.assertRaises(ValueError):
                panel.dispatch("menu", {"menu_id": 2, "minutes": minutes})
            self.assertIsNone(panel.snapshot()["walk_id"])
        panel.dispatch("start-walk", {"mode": "gps"})
        before = panel.snapshot()["walk_id"]
        with self.assertRaises(ValueError):
            panel.dispatch("menu", {"menu_id": 2, "minutes": 5})
        self.assertEqual(panel.snapshot()["walk_id"], before)
        self.assertEqual(panel.snapshot()["walk_mode"], "gps")

        panel = ControlPanel(VirtualArduino(), VirtualJetson())
        started = panel.dispatch("menu", {"menu_id": 2, "walk_phase": "start"})
        self.assertEqual(started["walk_mode"], "manual")
        self.assertFalse(started["walk_waiting"])
        self.assertIsNone(started["last_summary"])
        with self.assertRaises(ValueError):
            panel.dispatch("finish-walk", {"minutes": -1, "places": []})
        self.assertEqual(panel.snapshot()["walk_id"], started["walk_id"])
        self.assertFalse(panel.snapshot()["walk_waiting"])
        offline = panel.dispatch("finish-walk", {"minutes": 5, "places": []})
        self.assertEqual(offline["walk_id"], started["walk_id"])
        self.assertTrue(offline["walk_waiting"])
        self.assertIsNone(offline["last_summary"])
        with self.assertRaises(ValueError):
            panel.dispatch("menu", {"menu_id": 2, "minutes": 10})
        panel.dispatch("connection", {"connected": True})
        received = panel.dispatch("resend-walk", {})["last_summary"]
        self.assertEqual(received, {"session_id": offline["walk_id"], "minutes": 5, "places": ()})
        panel.dispatch("command", {"code": "walk_ack"})
        panel.dispatch("menu", {"menu_id": 2, "walk_phase": "start"})
        direct = panel.dispatch("finish-walk", {"minutes": 7, "places": []})
        self.assertEqual(direct["last_summary"]["minutes"], 7)
        self.assertIn("menu_select", [event["event"] for event in direct["events"]])

    def test_feeding_checks_conditions_and_settles_once_on_success_ack(self) -> None:
        specifications = Path(__file__).resolve().parents[2] / "docs" / "specifications"
        with TemporaryDirectory() as directory:
            database = Path(directory) / "boodi.db"
            with closing(sqlite3.connect(database)) as db:
                for name in ("ddl.sql", "seed-dev.sql"):
                    db.executescript((specifications / name).read_text(encoding="utf-8"))
            game = SimulatorGame(database, {})
            panel = ControlPanel(VirtualArduino(), VirtualJetson(), game)
            with self.assertRaises(ValueError):
                panel.dispatch("menu", {"menu_id": 1})
            panel.dispatch("connection", {"connected": True})

            for food, confidence, temperature, satiety, sleeping in (
                (None, 90, 24, 30, 0), ("banana", 50, 24, 30, 0),
                ("banana", 90, None, 30, 0), ("banana", 90, 35, 30, 0),
                ("broccoli", 90, 24, 30, 0), ("banana", 90, 24, 80, 0),
                ("banana", 90, 24, 30, 1),
            ):
                with self.subTest(food=food, confidence=confidence, temp=temperature, satiety=satiety, sleeping=sleeping):
                    game.set_test_state(satiety, 50, 50, sleeping)
                    panel.dispatch("connection", {"connected": False})
                    panel.dispatch("connection", {"connected": True})
                    panel.dispatch("vision", {"food": food, "confidence_percent": confidence, "latency_ms": 25})
                    if temperature is not None:
                        panel.dispatch("env", {"temperature": temperature, "humidity": 60})
                    if sleeping:
                        with self.assertRaisesRegex(ValueError, "깨우기만"):
                            panel.dispatch("menu", {"menu_id": 1})
                        state = panel.dispatch("command", {
                            "code": "action", "animation_id": 3, "led_id": 1, "sound_id": 1,
                        })
                    else:
                        state = panel.dispatch("menu", {"menu_id": 1})
                    self.assertEqual(state["last_action"], (5, 2, 2))
                    self.assertEqual(game.state().satiety, satiety)

            game.set_test_state(30, 50, 50, 0)
            panel.dispatch("ack-mode", {"mode": "failure"})
            panel.dispatch("menu", {"menu_id": 1})
            self.assertEqual(game.state().satiety, 30)

            panel.dispatch("ack-mode", {"mode": "lost"})
            pending = panel.dispatch("menu", {"menu_id": 1})
            original_packet = panel.jetson.resend_command()
            self.assertEqual(game.state().satiety, 30)
            self.assertEqual(pending["events"][0]["outcome"], "warning")
            panel.dispatch("ack-mode", {"mode": "success"})
            confirmed = panel.dispatch("resend-command", {})
            self.assertEqual(confirmed["action_runs"], pending["action_runs"])
            self.assertEqual(confirmed["state_args"], (1, 50, 50, 50, 0))
            panel._command(original_packet)
            self.assertEqual(game.state().satiety, 50)

            manual = panel.dispatch("command", {"code": "action", "animation_id": 3, "led_id": 1, "sound_id": 1})
            self.assertEqual(manual["state_args"], (1, 70, 50, 50, 0))
            with closing(sqlite3.connect(database)) as db:
                self.assertEqual(db.execute(
                    "SELECT count(*) FROM game_events WHERE event_type = 'feed' "
                    "AND function_name = 'feed' AND execution_status = 'success'",
                ).fetchone(), (2,))

    def test_shake_happiness(self) -> None:
        specifications = Path(__file__).resolve().parents[2] / "docs" / "specifications"
        with TemporaryDirectory() as directory:
            database = Path(directory) / "boodi.db"
            with closing(sqlite3.connect(database)) as db:
                for name in ("ddl.sql", "seed-dev.sql"):
                    db.executescript((specifications / name).read_text(encoding="utf-8"))
            game = SimulatorGame(database, {})
            panel = ControlPanel(VirtualArduino(), VirtualJetson(), game)

            with self.assertRaises(ValueError):
                panel.dispatch("shake", {})
            self.assertEqual(game.state().happiness, 50)
            panel.dispatch("connection", {"connected": True})
            shaken = panel.dispatch("shake", {})
            self.assertEqual(game.state().happiness, 55)
            self.assertEqual(shaken["state_args"], (1, 30, 55, 50, 0))
            self.assertEqual(shaken["last_action"], (6, 0, 0))

            panel.dispatch("ack-mode", {"mode": "lost"})
            panel.dispatch("shake", {})
            self.assertEqual(game.state().happiness, 60)
            panel.dispatch("ack-mode", {"mode": "success"})
            panel.dispatch("resend-command", {})
            panel.dispatch("command", {"code": "action", "animation_id": 6, "led_id": 0, "sound_id": 0})
            self.assertEqual(game.state().happiness, 60)

            game.set_test_state(30, 98, 50, 0)
            panel.dispatch("ack-mode", {"mode": "failure"})
            panel.dispatch("shake", {})
            self.assertEqual(game.state().happiness, 100)
            panel.dispatch("ack-mode", {"mode": "success"})
            panel.dispatch("shake", {})
            self.assertEqual(game.state().happiness, 100)

            game.set_test_state(30, 70, 50, 1)
            action_runs = panel.arduino.action_runs
            panel.dispatch("shake", {})
            self.assertEqual(game.state().happiness, 70)
            self.assertEqual(panel.arduino.action_runs, action_runs)

    def test_sleep_menu_records_and_settles_once(self) -> None:
        specifications = Path(__file__).resolve().parents[2] / "docs" / "specifications"
        with TemporaryDirectory() as directory:
            database = Path(directory) / "boodi.db"
            with closing(sqlite3.connect(database)) as db:
                for name in ("ddl.sql", "seed-dev.sql"):
                    db.executescript((specifications / name).read_text(encoding="utf-8"))
            game = SimulatorGame(database, {})
            panel = ControlPanel(VirtualArduino(), VirtualJetson(), game)
            sleep = {"menu_id": 4}
            wake = {"menu_id": 5}
            with self.assertRaises(ValueError):
                panel.dispatch("menu", sleep)
            panel.dispatch("connection", {"connected": True})
            panel.dispatch("start-walk", {})
            with self.assertRaisesRegex(ValueError, "산책을 정산한 뒤"):
                panel.dispatch("menu", sleep)
            panel.dispatch("finish-walk", {"minutes": 0, "places": []})
            asleep = panel.dispatch("menu", sleep)
            self.assertEqual(asleep["state_args"], (1, 30, 50, 50, 1))
            for menu_id in (1, 2, 3, 4):
                with self.assertRaisesRegex(ValueError, "깨우기만"):
                    panel.dispatch("menu", {"menu_id": menu_id})
            with self.assertRaisesRegex(ValueError, "깨어난 뒤"):
                panel.dispatch("start-walk", {})
            for invalid in (-1, 65536, 10.5, True):
                with self.assertRaises(ValueError):
                    panel.dispatch("menu", {**wake, "sleep_minutes": invalid})
            panel.dispatch("connection", {"connected": False})
            with self.assertRaises(ValueError):
                panel.dispatch("menu", wake)
            panel.dispatch("connection", {"connected": True})
            for minutes, expected in ((9, 50), (10, 51), (25, 53)):
                awake = panel.dispatch("menu", {**wake, "sleep_minutes": minutes})
                self.assertEqual(awake["state_args"], (1, 30, expected, 50, 0))
                panel.dispatch("resend-command", {})
                with self.assertRaisesRegex(ValueError, "이미 깨어"):
                    panel.dispatch("menu", wake)
                self.assertEqual(game.state().happiness, expected)
                panel.dispatch("menu", sleep)

            game.set_test_state(30, 99, 50, 1)
            panel.dispatch("menu", {**wake, "sleep_minutes": 25})
            self.assertEqual(game.state().happiness, 100)

            game.set_test_state(30, 50, 50, 0)
            panel.dispatch("menu", sleep)
            with closing(sqlite3.connect(database)) as db, db:
                db.execute("""UPDATE game_events SET created_at = DATETIME('now', '+9 hours', '-25 minutes')
                              WHERE event_type = 'sleep_started'""")
            restarted = ControlPanel(VirtualArduino(), VirtualJetson(), SimulatorGame(database, {}))
            restarted.dispatch("connection", {"connected": True})
            restarted.dispatch("ack-mode", {"mode": "failure"})
            restarted.dispatch("menu", wake)
            self.assertEqual(game.state().happiness, 52)
            self.assertEqual(game.state().sleeping, 0)
            restarted.dispatch("ack-mode", {"mode": "success"})
            synced = restarted.dispatch("connection", {"connected": True})
            self.assertEqual(synced["state_args"], (1, 30, 52, 50, 0))

    def test_manual_walk_uses_entered_minutes_and_rejects_gps(self) -> None:
        places = frozenset({1})
        panel = ControlPanel(VirtualArduino(places), VirtualJetson(places))
        panel.dispatch("connection", {"connected": True})
        with self.assertRaises(ValueError):
            panel.dispatch("start-walk", {"mode": "unknown"})
        self.assertEqual(panel.dispatch("start-walk", {})["walk_mode"], "manual")
        with self.assertRaisesRegex(ValueError, "GPS"):
            panel.dispatch("gps", {"fix": "campus", "seconds": 120})
        summary = panel.dispatch("finish-walk", {"minutes": 10, "places": [1]})["last_summary"]
        self.assertEqual((summary["minutes"], summary["places"]), (10, (1,)))

    def test_gps_walk_with_only_failed_fix_yields_zero_minutes(self) -> None:
        panel = ControlPanel(VirtualArduino(), VirtualJetson())
        panel.dispatch("connection", {"connected": True})
        panel.dispatch("start-walk", {"mode": "gps"})
        panel.dispatch("gps", {"fix": "unavailable", "seconds": 240})
        summary = panel.dispatch("finish-walk", {})["last_summary"]
        self.assertEqual((summary["minutes"], summary["places"]), (0, ()))

    def test_gps_samples_build_offline_walk_summary(self) -> None:
        places = frozenset({1})
        panel = ControlPanel(VirtualArduino(places), VirtualJetson(places))
        sample = {"fix": GpsFix.CAMPUS.value, "seconds": 35, "place": 1}
        with self.assertRaises(ValueError):
            panel.dispatch("gps", sample)
        self.assertEqual(panel.dispatch("start-walk", {"mode": "gps"})["walk_mode"], "gps")
        with self.assertRaisesRegex(ValueError, "GPS 샘플"):
            panel.dispatch("finish-walk", {"minutes": 999, "places": []})
        panel.dispatch("gps", sample)
        panel.dispatch("gps", sample)
        panel.dispatch("gps", {"fix": "outside", "seconds": 60})
        panel.dispatch("gps", {"fix": "unavailable", "seconds": 60})
        with self.assertRaises(ValueError):
            panel.dispatch("gps", {**sample, "place": 2})
        with self.assertRaises(ValueError):
            panel.dispatch("gps", {**sample, "fix": "outside"})
        with self.assertRaises(ValueError):
            panel.dispatch("gps", {**sample, "seconds": True})
        self.assertEqual(panel.snapshot()["gps"], {"fix": "unavailable", "seconds": 70, "places": [1]})
        waiting = panel.dispatch("finish-walk", {"minutes": 999, "places": []})
        self.assertTrue(waiting["walk_waiting"])
        with self.assertRaises(ValueError):
            panel.dispatch("gps", sample)
        panel.dispatch("connection", {"connected": True})
        summary = panel.dispatch("resend-walk", {})["last_summary"]
        self.assertEqual(summary, {"session_id": waiting["walk_id"], "minutes": 1, "places": (1,)})
        self.assertEqual(summary, panel.dispatch("resend-walk", {})["last_summary"])
        cleared = panel.dispatch("command", {"code": "walk_ack"})
        self.assertIsNone(cleared["gps"])
        self.assertIsNone(cleared["walk_mode"])

    def test_origin_csrf_and_input(self) -> None:
        host = "http://127.0.0.1:15010"
        app = create_app(ControlPanel(VirtualArduino(), VirtualJetson()), 15010)
        client = app.test_client()
        self.assertEqual(client.get("/api/state", base_url="http://bad.example:15010").status_code, 403)
        token = client.get("/api/session", base_url=host).json["csrf_token"]
        headers = {"Origin": host, "X-CSRF-Token": token}
        for wrong in ({}, {**headers, "Origin": "http://bad.example:15010"}):
            self.assertEqual(client.post("/api/actions", base_url=host, headers=wrong,
                                         json={"action": "connection", "connected": True}).status_code, 403)
        ok = client.post("/api/actions", base_url=host, headers=headers,
                         json={"action": "connection", "connected": True})
        self.assertTrue(ok.json["connected"])
        invalid = client.post("/api/actions", base_url=host, headers=headers,
                              json={"action": "env", "temperature": 24, "humidity": 101})
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.headers["Cache-Control"], "no-store")
        vision = client.post("/api/actions", base_url=host, headers=headers,
                             json={"action": "vision", "food": "banana", "confidence_percent": 90, "latency_ms": 25})
        self.assertEqual(vision.json["vision"], {"food": "banana", "conf": 0.9, "latency_ms": 25})


if __name__ == "__main__":
    unittest.main()
