"""실물 없이 생산 부팅 경로와 BLE→Jetson→SQLite 흐름을 검증한다."""

import asyncio
import os
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from dbus_fast import Message, MessageType, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.constants import RequestNameReply

import main
from jetson.ble_transport import BluezTransport
from jetson.game_data import read_game_data
from jetson.runtime_session import GameSession
from jetson.runtime_store import CommandIds, RuntimeStore
from jetson.verification.verify_bluez_dbus import (
    ADDRESS, COMMAND_PATH, DEVICE, DEVICE_IFACE, EVENT_PATH, SQL, WALK_PATH, VirtualBluez,
)
from jetson.vision_result import VisionResult
from protocol import STATE
from simulator.ble_codec import CommandCode, EventCode, parse_command, parse_event
from virtual_nano import PEER, VirtualNano

ASSETS = str(Path(__file__).resolve().parents[1] / "build" / "tft-assets")


class NanoBluez(VirtualBluez):
    """기존 BlueZ 가상 서비스를 실제 Nano 펌웨어의 GATT 핸들에 연결한다."""

    def __init__(self, bus, board):
        super().__init__(bus)
        self.replace_board(board)
        self.drop_next_walk_write = False
        self.drop_action_ack_id = None

    def replace_board(self, board):
        self.board = board
        self.board.radio.ended = lambda handle: self.disconnect() if handle == 1 else None

    def disconnect(self):
        self.board.policy.subscriptions.clear()
        self.board.radio.detach(1)
        self.board.radio.notifications.clear()
        super().disconnect()

    def handle(self, request):
        if request.message_type != MessageType.METHOD_CALL:
            return None
        if request.path == DEVICE and request.interface == DEVICE_IFACE and request.member == "Connect":
            self.board.radio.attach(1, PEER, (False, False, False) if self.board.demo else (True, True, True))
        if request.member == "StartNotify":
            if request.path == EVENT_PATH:
                self.board.policy.subscriptions.add((1, 4))
            elif request.path == WALK_PATH:
                self.board.policy.subscriptions.add((1, 12))
        if request.path == COMMAND_PATH and request.member == "WriteValue":
            packet, options = request.body
            if options["type"].value != "request" or self.subscribed != {EVENT_PATH, WALK_PATH}:
                return Message.new_error(request, "org.bluez.Error.NotPermitted", "Fixture GATT contract mismatch")
            command = parse_command(bytes(packet))
            self.commands.append(command.code)
            if command.code == CommandCode.ACTION and self.drop_action_ack:
                self.drop_action_ack = False
                self.drop_action_ack_id = command.cmd_id
            if command.code == CommandCode.WALK_ACK and self.drop_next_walk_write:
                self.drop_next_walk_write = False
            else:
                self.board.radio.write(1, packet)
            return Message.new_method_return(request)
        return super().handle(request)

    async def drive(self):
        while True:
            self.board.step()
            for _, handle, packet in self.board.radio.notifications:
                if handle == 4:
                    _, event, args = parse_event(packet)
                    if event == EventCode.EXEC_ACK and args[0] == self.drop_action_ack_id:
                        self.drop_action_ack_id = None
                        continue
                    self.notify(EVENT_PATH, packet)
                else:
                    self.notify(WALK_PATH, packet)
            self.board.radio.notifications.clear()
            await asyncio.sleep(0.002)


class VirtualBoot(unittest.TestCase):
    def test_main_boots_with_board_profile_and_rejects_untrusted_peer(self):
        board = VirtualNano(ASSETS)
        radio = board.radio

        class EndOfTrial(Exception):
            pass

        polls = 0

        def sleep(milliseconds):
            nonlocal polls
            board.now += milliseconds
            if milliseconds != 5:
                return
            polls += 1
            if polls > 10:
                raise AssertionError("가상 부팅에서 STATE ACK가 나오지 않았습니다.")
            if radio.adverts and not radio.disconnected:
                radio.attach(2, b"DENIED", (True, True, True))
                radio.write(2, pack("<IBBBBBB", 1, STATE, 3, 1, 2, 3, 0))
            elif radio.disconnected and not radio.notifications:
                radio.attach(1, PEER, (True, True, True))
                board.policy.subscriptions.add((1, 4))
                radio.write(1, pack("<IBBBBBB", 2, STATE, 2, 30, 50, 50, 0))
            else:
                raise EndOfTrial

        clock = SimpleNamespace(ticks_ms=lambda: board.now, ticks_diff=board.clock.ticks_diff, sleep_ms=sleep)
        settings = SimpleNamespace(create_profile=lambda: board.profile, POLL_MS=5)
        with patch.dict(sys.modules, {"board_config": settings, "bluetooth": board.bluetooth, "time": clock}):
            with self.assertRaises(EndOfTrial):
                main.main()
        self.assertEqual(radio.disconnected, [2])
        self.assertEqual([parse_event(packet)[2] for _, _, packet in radio.notifications], [(2, 0)])
        self.assertGreater(board.spi.frame_writes, 0)


class Deployment(unittest.IsolatedAsyncioTestCase):
    async def test_nano_controls_vision_gps_and_recovery_through_bluez(self):
        await self.verify_deployment(False)

    async def test_unpaired_classroom_mode_through_bluez(self):
        await self.verify_deployment(True)

    async def verify_deployment(self, demo):
        private = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
        self.assertTrue(private.startswith("unix:") and private == os.environ.get("DBUS_SYSTEM_BUS_ADDRESS"),
                        "검증용 격리 D-Bus에서만 실행하세요.")
        board = VirtualNano(ASSETS, demo=demo)
        bus = await MessageBus(bus_address=private).connect()
        self.addAsyncCleanup(bus.wait_for_disconnect)
        self.addCleanup(bus.disconnect)
        await bus.request_name("org.bluez")
        bluez = NanoBluez(bus, board)
        bus.add_message_handler(bluez.handle)
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        database = Path(temporary.name) / "verify.db"
        with closing(sqlite3.connect(database)) as db, db:
            for name in ("ddl.sql", "seed-prod.sql"):
                db.executescript((SQL / name).read_text(encoding="utf-8"))
            db.execute("INSERT INTO campus_places (place_id, name, latitude, longitude, radius_m) "
                       "VALUES ('statue', '가상 위치', 0.001, 0.001, 10)")
        store = RuntimeStore(database)
        ids = CommandIds(database.with_name("cmd-id"))
        transport = BluezTransport(ADDRESS, "hci1", 1, mode="demo" if demo else "secure")
        messages = []

        async def detect():
            return VisionResult("banana", 0.91, 24.0)

        def new_session():
            return GameSession(store, ids, {1: "statue"}, 0.3,
                               lambda *item: messages.append(item), lambda *_, **__: None, detect)

        async def connect():
            session = new_session()
            ready = asyncio.Event()
            task = asyncio.create_task(transport.run(session, ready.set))

            async def stop():
                session.close()
                await asyncio.gather(task, return_exceptions=True)

            self.addAsyncCleanup(stop)
            await asyncio.wait_for(ready.wait(), 3)
            return session, task

        async def until(condition):
            async def poll():
                while not condition():
                    await asyncio.sleep(0.005)
            await asyncio.wait_for(poll(), 3)

        driver = asyncio.create_task(bluez.drive())

        async def stop_driver():
            driver.cancel()
            await asyncio.gather(driver, return_exceptions=True)

        self.addAsyncCleanup(stop_driver)
        bluez.device_props["Trusted"] = Variant("b", False)
        bluez.device_props["Paired"] = Variant("b", False)
        bluez.device_props["Blocked"] = Variant("b", True)
        with self.assertRaises(PermissionError):
            await transport.run(new_session(), lambda: None)
        bluez.device_props["Blocked"] = Variant("b", False)
        if not demo:
            bluez.device_props["Trusted"] = Variant("b", True)
            bluez.device_props["Paired"] = Variant("b", True)
        session, first = await connect()
        self.assertEqual(board.game.device.state, (1, 30, 50, 50, 0))
        await until(lambda: session.environment == {"temp": 24.0, "humidity": 60.0})

        board.turn(right=False)
        board.press()
        await until(lambda: board.game.device.state[4] == 1)
        board.press()
        await until(lambda: board.game.device.state[4] == 0)

        board.press()  # Character picker, then right to Nyangi.
        board.turn()
        board.press()
        await until(lambda: board.game.device.state[0] == 2)
        self.assertEqual(store.state().character_code, "nyangi")
        board.press()
        board.press()
        await until(lambda: board.game.device.state[0] == 1)

        board.turn()  # Feed.
        board.press()
        await until(lambda: any(topic == "boodi/chat/out" for topic, _ in messages))
        self.assertIn(("boodi/ai/vision", {"food": "banana", "conf": 0.91, "latency_ms": 24.0}), messages)
        self.assertIn(("freq", 2400), board.pwm.calls)
        self.assertEqual(board.pwm.calls[-1], ("duty", 0))
        self.assertEqual(store.state().satiety, 30)

        board.turn()  # Walk. Disconnect after locally starting.
        board.press()
        self.assertTrue(board.game.device.walking)
        bluez.disconnect()
        await asyncio.wait_for(first, 3)
        for second in range(66):
            board.gps_second(second)
        for second in range(66, 72):
            board.gps_second(second, campus=False)
        board.press()
        self.assertTrue(board.game.device.awaiting_walk_ack)

        bluez.drop_next_walk_write = True
        _, second = await connect()
        await asyncio.wait_for(second, 3)
        self.assertTrue(board.game.device.awaiting_walk_ack)
        self.assertEqual(store.state().energy, 66)
        _, last = await connect()
        await until(lambda: not board.game.device.awaiting_walk_ack)
        self.assertEqual(store.state().energy, 66)
        self.assertEqual(sum(topic == "boodi/event/walk" for topic, _ in messages), 1)
        with patch("jetson.game_data.DATABASE", database.as_uri() + "?mode=ro"):
            status, history = read_game_data("/history")
        self.assertEqual(status, 200)
        self.assertEqual(len(history["walks"]), 1)
        self.assertEqual(history["walks"][0]["campus_minutes"], 1)
        self.assertEqual(history["walks"][0]["place_ids"], ["statue"])
        bluez.drop_action_ack = True
        board.imu.raw = (16384, 0, 0)
        await asyncio.wait_for(last, 3)
        with closing(sqlite3.connect(database)) as db:
            self.assertEqual(db.execute("SELECT execution_status FROM game_events WHERE event_type = 'shake'").fetchone(),
                             ("unknown",))
        self.assertEqual(bluez.commands.count(CommandCode.ACTION), 2)

        # Power cycle the virtual Nano. The persisted authoritative state is sent again.
        rebooted = VirtualNano(ASSETS, demo=demo)
        self.assertIsNone(rebooted.game.device.state)
        bluez.replace_board(rebooted)
        _, after_reboot = await connect()
        self.assertEqual(rebooted.game.device.state, (1, 30, 55, 66, 0))
        self.assertEqual(bluez.commands.count(CommandCode.ACTION), 2)
        bluez.disconnect()
        await asyncio.wait_for(after_reboot, 3)


if __name__ == "__main__":
    unittest.main()
