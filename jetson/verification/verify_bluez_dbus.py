"""장비 없이 실제 Bleak Linux 백엔드와 Arduino 게임 코어를 검증한다."""

import asyncio
import os
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from dbus_fast import Message, MessageType, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.constants import RequestNameReply

from device import Device
from protocol import SLEEP, WAKE

from jetson.ble_transport import COMMAND, EVENT, SERVICE, WALK, BluezTransport
from jetson.runtime_session import GameSession
from jetson.runtime_store import CommandIds, RuntimeStore
from simulator.ble_codec import CommandCode, parse_command

ADAPTER = "/org/bluez/hci1"
ADDRESS = "02:00:00:00:00:01"
DEVICE = ADAPTER + "/dev_" + ADDRESS.replace(":", "_")
GATT = DEVICE + "/service0010"
EVENT_PATH, COMMAND_PATH, WALK_PATH = (GATT + f"/char{handle:04x}" for handle in (17, 19, 21))
DEVICE_IFACE = "org.bluez.Device1"
CHAR_IFACE = "org.bluez.GattCharacteristic1"
PROPS = "org.freedesktop.DBus.Properties"
SQL = Path(__file__).resolve().parents[2] / "docs" / "specifications"


class VirtualBluez:
    def __init__(self, bus: MessageBus) -> None:
        self.bus = bus
        self.arduino = Device()
        self.subscribed: set[str] = set()
        self.commands: list[CommandCode] = []
        self.connections = 0
        self.drop_action_ack = False
        self.device_props = {
            "Address": Variant("s", ADDRESS), "Alias": Variant("s", "BOODI-12"), "Adapter": Variant("o", ADAPTER),
            "Paired": Variant("b", True), "Trusted": Variant("b", True), "Connected": Variant("b", False),
            "ServicesResolved": Variant("b", False), "UUIDs": Variant("as", [SERVICE]),
        }
        self.objects = {
            ADAPTER: {"org.bluez.Adapter1": {"Powered": Variant("b", True)}},
            DEVICE: {DEVICE_IFACE: self.device_props},
            GATT: {"org.bluez.GattService1": {"Device": Variant("o", DEVICE), "UUID": Variant("s", SERVICE)}},
        }
        for path, uuid, flags in ((EVENT_PATH, EVENT, ["notify"]), (COMMAND_PATH, COMMAND, ["write"]),
                                  (WALK_PATH, WALK, ["notify"])):
            self.objects[path] = {
                CHAR_IFACE: {"Service": Variant("o", GATT), "UUID": Variant("s", uuid), "Flags": Variant("as", flags)},
            }

    def changed(self, path: str, interface: str, change: dict[str, Variant]) -> None:
        self.objects[path][interface].update(change)
        self.bus.send(Message.new_signal(path, PROPS, "PropertiesChanged", "sa{sv}as", [interface, change, []]))

    def notify(self, path: str, data: bytes) -> None:
        if path not in self.subscribed:
            raise AssertionError("Notify 전에 특성을 구독해야 합니다.")
        self.changed(path, CHAR_IFACE, {"Value": Variant("ay", data)})

    def disconnect(self) -> None:
        self.subscribed.clear()
        self.changed(DEVICE, DEVICE_IFACE, {"Connected": Variant("b", False),
                                            "ServicesResolved": Variant("b", False)})

    def handle(self, request: Message) -> Message | None:
        if request.message_type != MessageType.METHOD_CALL:
            return None
        if request.member == "GetManagedObjects":
            return Message.new_method_return(request, "a{oa{sa{sv}}}", [self.objects])
        if request.interface == PROPS and request.member == "GetAll" and request.path == DEVICE:
            return Message.new_method_return(request, "a{sv}", [self.device_props])
        if request.path == ADAPTER:
            if request.member == "StartDiscovery":
                asyncio.get_running_loop().call_later(
                    0.03, self.changed, DEVICE, DEVICE_IFACE, {"RSSI": Variant("n", -45)},
                )
            if request.member in {"StartDiscovery", "StopDiscovery", "SetDiscoveryFilter"}:
                return Message.new_method_return(request)
        if request.path == DEVICE and request.interface == DEVICE_IFACE:
            if request.member == "Connect":
                self.connections += 1
                self.changed(DEVICE, DEVICE_IFACE, {"Connected": Variant("b", True),
                                                    "ServicesResolved": Variant("b", True)})
                return Message.new_method_return(request)
            if request.member == "Disconnect":
                self.disconnect()
                return Message.new_method_return(request)
        if request.path in {EVENT_PATH, WALK_PATH} and request.member == "StopNotify":
            self.subscribed.discard(request.path)
            return Message.new_method_return(request)
        if request.path in {EVENT_PATH, WALK_PATH} and request.member == "StartNotify":
            self.subscribed.add(request.path)
            return Message.new_method_return(request)
        if request.path == COMMAND_PATH and request.member == "WriteValue":
            packet, options = request.body
            if options["type"].value != "request" or self.subscribed != {EVENT_PATH, WALK_PATH}:
                return Message.new_error(request, "org.bluez.Error.NotPermitted", "Fixture GATT contract mismatch")
            command = parse_command(bytes(packet))
            self.commands.append(command.code)
            ack = self.arduino.receive_command(packet)
            if ack is None:
                ack = self.arduino.finish_command(command.cmd_id, True)
            if command.code is CommandCode.ACTION and self.drop_action_ack:
                self.drop_action_ack = False
            else:
                self.notify(EVENT_PATH, ack)
            return Message.new_method_return(request)
        return Message.new_error(request, "org.freedesktop.DBus.Error.UnknownMethod", "Unknown fixture method")


class BluezIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_actual_dbus_notify_write_and_reconnect(self) -> None:
        private = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
        self.assertTrue(private.startswith("unix:") and private == os.environ.get("DBUS_SYSTEM_BUS_ADDRESS"),
                        "검증용 격리 D-Bus에서만 실행하세요.")
        bus = await MessageBus(bus_address=private).connect()
        self.addAsyncCleanup(bus.wait_for_disconnect)
        self.addCleanup(bus.disconnect)
        self.assertEqual(await bus.request_name("org.bluez"), RequestNameReply.PRIMARY_OWNER)
        bluez = VirtualBluez(bus)
        bus.add_message_handler(bluez.handle)
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        database = Path(root.name) / "boodi.db"
        with closing(sqlite3.connect(database)) as db:
            for filename in ("ddl.sql", "seed-prod.sql"):
                db.executescript((SQL / filename).read_text(encoding="utf-8"))
        store = RuntimeStore(database)
        ids = CommandIds(database.with_name("ble-command-id"))
        transport = BluezTransport(ADDRESS, "hci1", 1)
        messages = []

        def new_session() -> GameSession:
            return GameSession(store, ids, {}, 0.2, lambda *item: messages.append(item), lambda *_, **__: None)

        async def connect() -> tuple[GameSession, asyncio.Task]:
            session = new_session()
            ready = asyncio.Event()
            task = asyncio.create_task(transport.run(session, ready.set))

            async def stop() -> None:
                session.close()
                await asyncio.gather(task, return_exceptions=True)

            self.addAsyncCleanup(stop)
            await asyncio.wait_for(ready.wait(), 3)
            return session, task

        async def until(condition) -> None:
            async def poll() -> None:
                while not condition():
                    await asyncio.sleep(0.01)
            await asyncio.wait_for(poll(), 2)

        bluez.device_props["Trusted"] = Variant("b", False)
        with self.assertRaises(PermissionError):
            await transport.run(new_session(), lambda: None)
        self.assertEqual(bluez.connections, 0)
        bluez.device_props["Trusted"] = Variant("b", True)
        session, task = await connect()
        self.assertEqual(bluez.arduino.state, (1, 30, 50, 50, 0))
        board = bluez.arduino
        bluez.notify(EVENT_PATH, board.environment_event(240, 600))
        bluez.notify(EVENT_PATH, board.menu_event(SLEEP))
        await until(lambda: board.state[4] == 1)
        bluez.notify(EVENT_PATH, board.menu_event(WAKE))
        await until(lambda: board.state[4] == 0)
        self.assertEqual(session.environment, {"temp": 24.0, "humidity": 60.0})

        board.start_walk(0x1234)
        board.record_gps(True, 900)
        with self.assertRaises(ValueError):
            board.menu_event(SLEEP)
        board.finish_walk()
        with self.assertRaises(ValueError):
            board.menu_event(SLEEP)
        fragments = tuple(board.walk_fragments())
        bluez.notify(WALK_PATH, fragments[0])
        await until(lambda: board.state[3] == 65)
        self.assertFalse(board.awaiting_walk_ack)

        bluez.drop_action_ack = True
        bluez.notify(EVENT_PATH, board.shake_event())
        await asyncio.wait_for(task, 3)
        self.assertTrue(session.closed)
        self.assertEqual(bluez.connections, 1)
        with closing(sqlite3.connect(database)) as db:
            self.assertEqual(db.execute("SELECT execution_status FROM game_events WHERE event_type = 'shake'").fetchone(),
                             ("unknown",))

        reconnected, connection = await connect()
        self.assertTrue(reconnected.connected)
        self.assertEqual(bluez.connections, 2)
        self.assertEqual(board.state, (1, 30, 55, 65, 0))
        counters = bluez.commands.count(CommandCode.WALK_ACK)
        bluez.notify(WALK_PATH, fragments[0])
        await until(lambda: bluez.commands.count(CommandCode.WALK_ACK) == counters + 1)
        self.assertEqual(store.state().energy, 65)
        self.assertEqual(bluez.commands.count(CommandCode.ACTION), 1)
        self.assertEqual(sum(topic == "boodi/event/walk" for topic, _ in messages), 1)
        bluez.disconnect()
        await asyncio.wait_for(connection, 3)
        self.assertTrue(reconnected.closed)


if __name__ == "__main__":
    unittest.main()
