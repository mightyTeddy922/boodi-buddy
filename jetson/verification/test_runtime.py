import asyncio
import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from unittest.mock import AsyncMock, MagicMock, patch

from simulator.arduino.device import AckMode, VirtualArduino
from simulator.ble_codec import CommandCode, EventCode, MenuId, encode_walk, parse_command

from jetson.ble_transport import COMMAND, EVENT, SERVICE, WALK, BluezTransport, registered_peer
from jetson.game_data import history, read_game_data
from jetson.runtime_session import GameSession, PendingBell
from jetson.runtime_status import STATUS_FILE, read_runtime_status, write_runtime_status
from jetson.runtime_store import CommandIds, RuntimeStore
from jetson.vision_result import VisionResult, VisionUnavailable

SQL = Path(__file__).resolve().parents[2] / "docs" / "specifications"


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "boodi.db"
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript((SQL / "ddl.sql").read_text())
            db.executescript((SQL / "seed-prod.sql").read_text())
            db.execute("INSERT INTO campus_places (place_id, name, latitude, longitude, radius_m) "
                       "VALUES ('statue', '동상', 0, 0, 1)")
            db.commit()
        self.store = RuntimeStore(self.path)
        self.ids = CommandIds(self.path.with_name("ble-command-id"))
        self.device = VirtualArduino(frozenset({1}))
        self.device.connected = True
        self.messages = []
        self.commands = []
        self.logs = []
        self.tasks = []
        self.addAsyncCleanup(self.disconnect_all)

    async def disconnect_all(self) -> None:
        for session, task in self.tasks:
            session.close()
            await asyncio.wait_for(task, timeout=2)

    def connection(self, ids: CommandIds | None = None, detect=None) -> GameSession:
        return GameSession(self.store, ids or self.ids, {1: "statue"}, 0.15,
                           lambda *entry: self.messages.append(entry),
                           lambda event, *_, **details: self.logs.append((event, details)), detect)

    async def connect(self, drop: CommandCode | None = None, failure: CommandCode | None = None,
                      ids: CommandIds | None = None, detect=None) -> tuple[GameSession, asyncio.Task]:
        session = self.connection(ids, detect)
        ready = asyncio.Event()

        async def write(packet: bytes) -> None:
            command = parse_command(packet)
            self.commands.append(command)
            self.device.ack_mode = AckMode.FAILURE if failure == command.code else AckMode.SUCCESS
            execution = self.device.receive(packet)
            if drop == command.code:
                # An EXEC_ACK for a different ID must not confirm a command.
                session.receive_event(self.device.notify(EventCode.EXEC_ACK, (0, 0)))
            elif execution.packet:
                session.receive_event(execution.packet)

        task = asyncio.create_task(session.run(write, ready.set))
        self.tasks.append((session, task))
        await asyncio.wait_for(ready.wait(), timeout=2)
        return session, task

    async def until(self, condition) -> None:
        async def poll() -> None:
            while not condition():
                await asyncio.sleep(0.01)
        await asyncio.wait_for(poll(), timeout=2)

    def sql(self, statement: str) -> list[tuple]:
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(statement).fetchall()

    def last_event(self) -> dict:
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return history(db, 1, 1)["events"][0]

    async def test_sync_sensor_shake_and_sequence_wrap(self) -> None:
        self.device.sequence = 65533
        session, _ = await self.connect()
        self.assertEqual(self.device.state_args, (1, 30, 50, 50, 0))
        session.receive_event(b"bad packet")
        session.receive_event(self.device.notify(EventCode.ENV, (240, 600)))
        packet = self.device.notify(EventCode.SHAKE, ())
        session.receive_event(packet)
        session.receive_event(packet)
        await self.until(lambda: self.device.state_args == (1, 30, 55, 50, 0))
        self.assertEqual(self.store.state().happiness, 55)
        self.assertEqual(self.device.last_action, (6, 0, 0))
        self.assertEqual(self.last_event()["animation_id"], 6)
        self.assertEqual(self.device.action_runs, 1)
        self.assertEqual(self.sql("SELECT execution_status FROM game_events"), [("success",)])
        self.assertIn(("boodi/sensor/env", {"temp": 24.0, "humidity": 60.0}), self.messages)
        self.assertEqual(session.environment, {"temp": 24.0, "humidity": 60.0})

    async def test_walk_display_before_settlement(self) -> None:
        session, _ = await self.connect()
        walk_id = self.device.start_walk()
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.WALK),)))
        await self.until(lambda: session.walking)
        status = self.path.with_name(STATUS_FILE)
        self.assertTrue(read_runtime_status(status)[0]["walking"])
        session.update_status()
        self.assertTrue(read_runtime_status(status)[0]["walking"])
        self.assertEqual(self.store.state().energy, 50)
        session.receive_walk(self.device.finish_walk(7, ())[0])
        await self.until(lambda: self.device.state_args[3] == 57)
        self.assertEqual(self.device.last_acknowledged_walk, walk_id)
        self.assertFalse(read_runtime_status(status)[0]["walking"])
        self.assertEqual([p["walking"] for t, p in self.messages if t == "boodi/system/status"], [True, False])

    def test_action_expires_and_disconnect_clears_walk(self) -> None:
        path = self.path.with_name(STATUS_FILE)
        action = {"event_id": "game", "cmd_id": 21, "animation_id": 6, "pet_id": 1, "started_ns": 1_000_000}
        write_runtime_status(path, True, True, None, walking=True, action=action)
        with patch("jetson.runtime_status.monotonic_ns", return_value=161_000_000):
            self.assertEqual(read_runtime_status(path)[0]["action"]["elapsed_ms"], 160)
        with patch("jetson.runtime_status.monotonic_ns", return_value=641_000_000):
            self.assertNotIn("action", read_runtime_status(path)[0])
        write_runtime_status(path, True, False, None, walking=True, action=action)
        self.assertFalse(read_runtime_status(path)[0]["walking"])
        self.assertNotIn("action", read_runtime_status(path)[0])

    async def test_action_timeout_is_unknown_and_reconnect_does_not_replay(self) -> None:
        session, task = await self.connect(drop=CommandCode.ACTION)
        session.receive_event(self.device.notify(EventCode.SHAKE, ()))
        await asyncio.wait_for(task, timeout=2)
        self.assertEqual(self.sql("SELECT execution_status FROM game_events"), [("unknown",)])
        self.assertNotIn("animation_id", self.last_event())
        self.assertTrue(any(event == "ble_ack_unmatched" for event, _ in self.logs))
        old_id = self.commands[-1].cmd_id
        restarted_ids = CommandIds(self.path.with_name("ble-command-id"))
        await self.connect(ids=restarted_ids)
        self.assertGreater(self.commands[-1].cmd_id, old_id)
        self.assertEqual(self.device.action_runs, 1)
        self.assertEqual(self.device.state_args, (1, 30, 55, 50, 0))

    async def test_failed_feed_reports_failure_without_raising_satiety(self) -> None:
        session, _ = await self.connect(failure=CommandCode.ACTION)
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.FEED),)))
        await self.until(lambda: any(topic == "boodi/chat/out" for topic, _ in self.messages))
        self.assertEqual(self.sql("SELECT execution_status FROM game_events"), [("failed",)])
        self.assertNotIn("animation_id", self.last_event())
        self.assertEqual(self.store.state().satiety, 30)
        self.assertEqual(self.commands[-1].args, (5, 2, 2))

    async def test_feed_publishes_confirmed_food_and_clears_on_vision_failure(self) -> None:
        result = VisionResult("banana", 0.8, 5.0, photo=b"private-photo", photo_id="a" * 32)
        detection = AsyncMock(side_effect=(result, VisionUnavailable()))
        session, _ = await self.connect(detect=detection)
        bell = PendingBell()
        bell.attach(asyncio.get_running_loop(), session)
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.FEED),)))
        await self.until(lambda: sum(topic == "boodi/chat/out" for topic, _ in self.messages) == 1)
        self.assertEqual(session.vision, result)
        self.assertEqual(bell.food_photo(result.photo_id), result.photo)
        self.assertIsNone(bell.food_photo("b" * 32))
        status = self.store.directory / STATUS_FILE
        self.assertEqual(read_runtime_status(status)[0]["food_photo_id"], result.photo_id)
        self.assertNotIn("private-photo", status.read_text())
        self.assertNotIn("photo", result.detection_payload())
        self.assertIn(("boodi/ai/vision", result.payload()), self.messages)
        self.assertEqual(self.store.state().satiety, 30)
        self.assertEqual(self.device.last_action, (5, 2, 2))
        self.assertEqual(json.loads(self.sql("SELECT input_json FROM game_events WHERE event_type = 'feed'")[0][0])
                         ["vision"], result.payload())
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.FEED),)))
        await self.until(lambda: sum(topic == "boodi/chat/out" for topic, _ in self.messages) == 2)
        self.assertIsNone(session.vision)
        self.assertIsNone(bell.food_photo(result.photo_id))
        self.assertNotIn("food_photo_id", read_runtime_status(status)[0])
        self.assertEqual(sum(topic == "boodi/ai/vision" for topic, _ in self.messages), 1)
        self.assertEqual(detection.await_count, 2)

    async def test_latest_failed_photo_survives_success_until_expiry(self) -> None:
        results = [
            VisionResult(None, 0, 5, photo=b"private-empty", photo_id="a" * 32),
            VisionResult("multiple", .9, 5, photo=b"private-many", photo_id="b" * 32),
            VisionResult("apple", .36, 5, photo=b"private-low", photo_id="c" * 32),
            VisionResult("apple", .5, 5, photo=b"private-food", photo_id="d" * 32),
        ]
        session, _ = await self.connect(detect=AsyncMock(side_effect=results))
        bell = PendingBell()
        bell.attach(asyncio.get_running_loop(), session)
        status = self.store.directory / STATUS_FILE
        for i, reason in enumerate(["unconfirmed", "multiple", "low_confidence", "low_confidence"]):
            session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.FEED),)))
            await self.until(lambda: sum(topic == "boodi/chat/out" for topic, _ in self.messages) == i+1)
            system = read_runtime_status(status)[0]
            failed = system["failed_food_photo"]
            current = results[min(i, 2)]
            self.assertEqual((failed["id"], failed["reason"]), (current.photo_id, reason))
            self.assertEqual(bell.food_photo(failed["id"]), current.photo)
            self.assertNotIn("private-", status.read_text() + str(self.messages))
            if i < 3:
                self.assertNotIn("food_photo_id", system)
                if i:
                    self.assertIsNone(bell.food_photo(results[i-1].photo_id))
        self.assertEqual(bell.food_photo(system["food_photo_id"]), results[-1].photo)
        with patch("jetson.runtime_status.time", return_value=failed["captured_at"] + 301):
            self.assertIsNone(bell.food_photo(failed["id"]))
            session.update_status()
            self.assertNotIn("failed_food_photo", read_runtime_status(status)[0])
            self.assertIsNone(session.failed_photo)
        session.close()
        self.assertIsNone(bell.food_photo(system["food_photo_id"]))

    async def test_late_vision_result_after_disconnect_does_not_trigger_action(self) -> None:
        started = asyncio.Event()
        completed = asyncio.Event()

        async def detect():
            started.set()
            await completed.wait()
            return VisionResult("banana", 0.8, 5.0)

        session, task = await self.connect(detect=detect)
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.FEED),)))
        await asyncio.wait_for(started.wait(), 2)
        session.close()
        completed.set()
        await asyncio.wait_for(task, 2)
        self.assertIsNone(session.vision)
        self.assertFalse(self.messages)
        self.assertEqual(self.commands[-1].code, CommandCode.STATE)

    async def test_walk_commit_failure_sends_no_ack_and_replay_settles_once(self) -> None:
        session, task = await self.connect()
        walk_id = self.device.start_walk()
        fragments = self.device.finish_walk(25, (1,))
        self.sql("CREATE TRIGGER reject_visit BEFORE INSERT ON walk_visits "
                 "BEGIN SELECT RAISE(ABORT, 'fixture write failure'); END")
        session.receive_walk(fragments[0])
        await self.until(lambda: any(event == "game_input_rejected" for event, _ in self.logs))
        self.assertEqual(self.sql("SELECT count(*) FROM walk_sessions"), [(0,)])
        self.assertEqual(self.store.state().energy, 50)
        self.assertFalse(any(cmd.code == CommandCode.WALK_ACK for cmd in self.commands))
        self.sql("DROP TRIGGER reject_visit")
        session.close()
        await task
        reconnected, _ = await self.connect(failure=CommandCode.WALK_ACK)
        reconnected.receive_walk(self.device.resend_walk()[0])
        await self.until(lambda: reconnected.closed)
        self.assertTrue(self.device.walk_packets)
        recovered, _ = await self.connect()
        recovered.receive_walk(self.device.resend_walk()[0])
        await self.until(lambda: self.device.last_acknowledged_walk == walk_id)
        recovered.receive_walk(encode_walk(walk_id, 24, (1,))[0])
        await self.until(lambda: sum(event == "game_input_rejected" for event, _ in self.logs) == 2)
        self.assertEqual(self.store.state().energy, 90)
        self.assertEqual(self.sql("SELECT session_id, hp_gain FROM walk_sessions"), [(f"{walk_id:016x}", 40)])
        self.assertEqual(len([item for item in self.messages if item[0] == "boodi/event/walk"]), 1)
        self.assertEqual(sum(cmd.code == CommandCode.WALK_ACK for cmd in self.commands), 2)

    async def test_wake_rewards_and_sleep_start_are_recorded_only_once(self) -> None:
        self.sql("UPDATE pets SET sleeping = 1 WHERE pet_id = 1")
        self.sql("INSERT INTO game_events (event_id, pet_id, event_type, input_json, execution_status, created_at) "
                 "VALUES ('fixture', 1, 'sleep_started', '{}', 'success', DATETIME('now', '+9 hours', '-25 minutes'))")
        session, _ = await self.connect()
        session.receive_event(self.device.notify(EventCode.SHAKE, ()))
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.WAKE),)))
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.WAKE),)))
        await self.until(lambda: self.device.state_args == (1, 30, 52, 50, 0))
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.SLEEP),)))
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.SLEEP),)))
        await self.until(lambda: len(self.commands) == 5)
        self.assertEqual(self.device.state_args, (1, 30, 52, 50, 1))
        self.assertEqual(self.sql("SELECT count(*) FROM game_events WHERE event_type = 'sleep_started'"), [(2,)])
        self.assertEqual(self.device.action_runs, 0)

    async def test_character_selection_is_persistent_and_walk_blocks_switch(self) -> None:
        session, task = await self.connect()
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.SELECT_NYANGI),)))
        await self.until(lambda: self.device.state_args[0] == 2)
        self.assertEqual(self.store.state().character_code, "nyangi")
        self.assertIn(("boodi/pet/state", self.store.state().mqtt_state()), self.messages)
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.WALK),)))
        session.receive_event(self.device.notify(EventCode.MENU_SELECT, (int(MenuId.SELECT_SANGJJI),)))
        await self.until(lambda: any(event == "game_input_rejected" for event, _ in self.logs))
        self.assertEqual(self.store.state().character_code, "nyangi")
        session.close()
        await asyncio.wait_for(task, 2)
        await self.connect()
        self.assertEqual(self.device.state_args[0], 2)

    def test_read_only_web_uses_current_runtime_status(self) -> None:
        status_path = self.path.with_name(STATUS_FILE)
        with patch("jetson.game_data.DATABASE", f"{self.path.as_uri()}?mode=ro"), \
                patch("jetson.game_data.DATA_DIRECTORY", self.path.parent):
            self.assertFalse(read_game_data("/state")[1]["system"]["online"])
            vision = VisionResult("apple", 0.9, 8)
            write_runtime_status(status_path, True, True, {"temp": 24.0, "humidity": 60.0}, vision)
            status, view = read_game_data("/state")
            self.assertEqual(status, 200)
            self.assertTrue(view["system"]["arduino_connected"])
            self.assertEqual(view["env"], {"temp": 24.0, "humidity": 60.0})
            self.assertEqual(view["vision"], vision.payload())
            record = json.loads(status_path.read_text())
            record["recorded_at"] = time() - 90
            status_path.write_text(json.dumps(record))
            self.assertFalse(read_runtime_status(status_path)[0]["online"])


class BluezTests(unittest.IsolatedAsyncioTestCase):
    address = "02:00:00:00:00:01"

    def test_address_alone_is_not_enrollment(self) -> None:
        self.assertFalse(registered_peer({"Address": self.address}, self.address))
        self.assertFalse(registered_peer(
            {"Address": self.address, "Paired": True, "Trusted": True, "Bonded": False}, self.address,
        ))
        self.assertTrue(registered_peer(
            {"Address": self.address, "Paired": True, "Trusted": True, "Bonded": True}, self.address,
        ))
        self.assertFalse(registered_peer(
            {"Address": self.address, "Paired": True, "Trusted": True, "Blocked": True}, self.address,
        ))

    async def test_unregistered_peer_is_rejected_before_scanning(self) -> None:
        transport = BluezTransport(self.address, "hci0", 1)
        with patch.object(transport, "_check_peer", AsyncMock(side_effect=PermissionError)), \
                patch("jetson.ble_transport.BleakScanner.find_device_by_address", new_callable=AsyncMock) as scan:
            with self.assertRaises(PermissionError):
                await transport.run(MagicMock(), MagicMock())
            scan.assert_not_awaited()

    async def test_pinned_bleak_scans_on_configured_adapter(self) -> None:
        transport = BluezTransport(self.address, "hci1", 0.1)
        manager = MagicMock()
        manager.get_default_adapter.return_value = "/org/bluez/hci0"
        stopped = AsyncMock()
        manager.active_scan = AsyncMock(return_value=stopped)
        with patch.object(transport, "_check_peer", AsyncMock()), \
                patch("bleak.backends.bluezdbus.scanner.get_global_bluez_manager", AsyncMock(return_value=manager)), \
                patch("jetson.ble_transport.BleakClient") as client:
            with self.assertRaises((asyncio.TimeoutError, ConnectionError)):
                await transport.run(MagicMock(), MagicMock())
        self.assertEqual(manager.active_scan.await_args.args[0], "/org/bluez/hci1")
        manager.get_default_adapter.assert_not_called()
        stopped.assert_awaited_once()
        client.assert_not_called()

    async def test_stalled_discovery_is_bounded(self) -> None:
        transport = BluezTransport(self.address, "hci0", 0.05)

        async def stalled(*args, **kwargs) -> None:
            await asyncio.Event().wait()

        with patch.object(transport, "_check_peer", AsyncMock()), \
                patch("jetson.ble_transport.BleakScanner.find_device_by_address",
                      new=AsyncMock(side_effect=stalled)) as scan:
            with self.assertRaises(asyncio.TimeoutError):
                await asyncio.wait_for(transport.run(MagicMock(), MagicMock()), 1)
            scan.assert_awaited_once()

    async def test_diagnostic_service_without_walk_cannot_start_game(self) -> None:
        transport = BluezTransport(self.address, "hci0", 1)
        event, command = MagicMock(properties=["notify"]), MagicMock(properties=["write"])
        client = MagicMock(connect=AsyncMock(), disconnect=AsyncMock(), start_notify=AsyncMock())
        service = client.services.get_service.return_value
        service.get_characteristic.side_effect = {EVENT: event, COMMAND: command}.get
        session, ready = MagicMock(), MagicMock()
        with patch.object(transport, "_check_peer", AsyncMock()), \
                patch("jetson.ble_transport.BleakScanner.find_device_by_address", new_callable=AsyncMock), \
                patch("jetson.ble_transport.BleakClient", return_value=client):
            with self.assertRaises(ConnectionError):
                await transport.run(session, ready)
        client.start_notify.assert_not_awaited()
        client.disconnect.assert_awaited_once()
        session.run.assert_not_called()
        ready.assert_not_called()

    async def test_partial_subscription_still_disconnects(self) -> None:
        transport = BluezTransport(self.address, "hci0", 1, "demo")
        client = MagicMock(connect=AsyncMock(), disconnect=AsyncMock(),
                           start_notify=AsyncMock(side_effect=[None, asyncio.TimeoutError()]),
                           stop_notify=AsyncMock(side_effect=OSError()))
        char = client.services.get_service.return_value.get_characteristic.return_value
        char.properties = ["notify", "write"]
        with patch.object(transport, "_check_peer", AsyncMock()), \
                patch("jetson.ble_transport.BleakScanner.find_device_by_address", new_callable=AsyncMock), \
                patch("jetson.ble_transport.BleakClient", return_value=client):
            with self.assertRaises(asyncio.TimeoutError):
                await transport.run(MagicMock(), MagicMock())
        self.assertEqual(transport.stage, "subscribe_walk")
        client.stop_notify.assert_awaited_once_with(char)
        client.disconnect.assert_awaited_once()

    async def test_connect_retry_does_not_close_new_session(self) -> None:
        transport = BluezTransport(self.address, "hci0", 1, "demo")
        client = MagicMock(start_notify=AsyncMock(), stop_notify=AsyncMock(), disconnect=AsyncMock())
        char = client.services.get_service.return_value.get_characteristic.return_value
        char.properties = ["notify", "write"]
        session = MagicMock()
        with patch.object(transport, "_check_peer", AsyncMock()), \
                patch("jetson.ble_transport.BleakScanner.find_device_by_address", new_callable=AsyncMock), \
                patch("jetson.ble_transport.BleakClient", return_value=client) as factory:
            async def connect():
                factory.call_args.kwargs["disconnected_callback"](client)
                session.close.assert_not_called()
                client.is_connected = True

            async def run(write, ready):
                session.close.assert_not_called()
                client.is_connected = False
                factory.call_args.kwargs["disconnected_callback"](client)
                session.close.assert_called_once()

            client.connect = connect
            session.run = run
            await transport.run(session, MagicMock())

    async def test_subscriptions_write_response_and_cleanup(self) -> None:
        transport = BluezTransport(self.address, "hci0", 1)
        event, command, walk = (MagicMock() for _ in range(3))
        event.properties = walk.properties = ["notify"]
        command.properties = ["write"]
        client = MagicMock()
        client.connect = AsyncMock()
        client.disconnect = AsyncMock()
        client.start_notify = AsyncMock()
        client.stop_notify = AsyncMock()
        client.write_gatt_char = AsyncMock()
        service = client.services.get_service.return_value
        service.get_characteristic.side_effect = {EVENT: event, COMMAND: command, WALK: walk}.__getitem__
        session = MagicMock()

        async def conversation(write, ready) -> None:
            await write(b"command")
            ready()

        session.run = AsyncMock(side_effect=conversation)
        ready = MagicMock()
        with patch.object(transport, "_check_peer", AsyncMock()) as check, \
                patch("jetson.ble_transport.BleakScanner.find_device_by_address", new_callable=AsyncMock), \
                patch("jetson.ble_transport.BleakClient", return_value=client):
            await transport.run(session, ready)
        self.assertEqual(check.await_count, 2)
        check.assert_awaited_with(connected=True)
        client.services.get_service.assert_called_once_with(SERVICE)
        self.assertEqual([call.args[0] for call in client.start_notify.await_args_list], [event, walk])
        self.assertEqual([call.args[0] for call in client.stop_notify.await_args_list], [walk, event])
        client.start_notify.await_args_list[0].args[1](event, bytearray(b"event"))
        session.receive_event.assert_called_once_with(b"event")
        client.write_gatt_char.assert_awaited_once_with(command, b"command", response=True)
        client.disconnect.assert_awaited_once()
        session.close.assert_called_once()
        ready.assert_called_once()


if __name__ == "__main__":
    unittest.main()
