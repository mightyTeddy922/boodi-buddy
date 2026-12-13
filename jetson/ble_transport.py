"""Linux BlueZ에서 Arduino 게임기와 연결한다."""

import asyncio
import re
from collections.abc import Callable

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakError
from bleak.backends.characteristic import BleakGATTCharacteristic
from dbus_fast.errors import DBusError
from dbus_fast import BusType, Message, MessageType
from dbus_fast.aio import MessageBus

from jetson.runtime_session import GameSession

SERVICE = "f3d23000-92bc-45d8-a923-045ddf66a91a"
EVENT = "f3d23001-92bc-45d8-a923-045ddf66a91a"
COMMAND = "f3d23002-92bc-45d8-a923-045ddf66a91a"
WALK = "f3d23003-92bc-45d8-a923-045ddf66a91a"
DBUS_UNAVAILABLE = frozenset(f"org.freedesktop.DBus.Error.{name}" for name in (
    "ServiceUnknown", "NameHasNoOwner", "NoReply", "Disconnected",
))


def registered_peer(properties: dict[str, object], address: str) -> bool:
    return (properties.get("Address") == address and properties.get("Paired") is True
            and properties.get("Trusted") is True and properties.get("Bonded", True) is True
            and properties.get("Blocked", False) is False)


class BluezUnavailable(ConnectionError):
    """시스템 버스에 BlueZ 서비스가 응답하지 않는 상태."""


class BluezTransport:
    def __init__(self, address: str, adapter: str, timeout: float, mode: str = "secure") -> None:
        if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", address):
            raise ValueError("연결할 Arduino의 BLE 주소가 필요합니다.")
        if not re.fullmatch(r"hci[0-9]+", adapter):
            raise ValueError("BlueZ 어댑터 이름이 올바르지 않습니다.")
        if mode not in {"secure", "demo"}:
            raise ValueError("JETSON_BLE_MODE는 secure 또는 demo여야 합니다.")
        self._address: str = address
        self._adapter: str = adapter
        self._timeout: float = timeout
        self._mode = mode
        self.stage = "idle"

    async def _check_peer(self, *, connected: bool = False) -> None:
        bus: MessageBus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        try:
            reply = await bus.call(Message(
                destination="org.bluez",
                path=f"/org/bluez/{self._adapter}/dev_{self._address.replace(':', '_')}",
                interface="org.freedesktop.DBus.Properties", member="GetAll",
                signature="s", body=["org.bluez.Device1"],
            ))
            if reply is None or reply.error_name in DBUS_UNAVAILABLE:
                raise BluezUnavailable("호스트 BlueZ 서비스에 연결할 수 없습니다.")
            if reply.message_type != MessageType.METHOD_RETURN:
                raise PermissionError("BlueZ에서 Arduino 장치 정보를 확인할 수 없습니다.")
            properties: dict[str, object] = {key: item.value for key, item in reply.body[0].items()}
            if self._mode == "secure" and not registered_peer(properties, self._address):
                raise PermissionError("사전 페어링 및 신뢰 등록한 Arduino가 필요합니다.")
            if self._mode == "demo" and (properties.get("Address") != self._address or
                                         properties.get("Blocked", False) is not False):
                raise PermissionError("시연용 Arduino 주소가 일치하지 않거나 차단 상태입니다.")
            if connected and properties.get("Connected") is not True:
                raise ConnectionError("BlueZ가 Arduino 연결을 확인하지 못했습니다.")
        finally:
            bus.disconnect()
            await bus.wait_for_disconnect()

    async def run(self, session: GameSession, ready: Callable[[], None]) -> None:
        self.stage = "peer"
        if self._mode == "secure":
            await asyncio.wait_for(self._check_peer(), self._timeout)
        self.stage = "scan"
        device = await asyncio.wait_for(
            BleakScanner.find_device_by_address(self._address, timeout=self._timeout, adapter=self._adapter),
            self._timeout,
        )
        if device is None:
            raise ConnectionError("설정된 Arduino 주소의 광고를 찾을 수 없습니다.")
        self.stage = "peer"
        if self._mode == "demo":
            await asyncio.wait_for(self._check_peer(), self._timeout)
        connected = False

        def disconnected(_client) -> None:
            # BlueZ가 connect() 내부에서 첫 시도를 중단하고 재시도할 때도 호출될 수 있다.
            if connected:
                session.close()

        client = BleakClient(device, disconnected_callback=disconnected,
                             services=[SERVICE], timeout=self._timeout)
        subscriptions: list[BleakGATTCharacteristic] = []
        try:
            self.stage = "connect"
            await asyncio.wait_for(client.connect(), self._timeout)
            connected = True
            if not client.is_connected:
                raise ConnectionError("연결 직후 Nano와의 BLE 연결이 해제됐습니다.")
            self.stage = "services"
            await asyncio.wait_for(self._check_peer(connected=True), self._timeout)
            service = client.services.get_service(SERVICE)
            if service is None:
                raise ConnectionError("필수 Arduino GATT 서비스가 없습니다.")
            event, command, walk = (service.get_characteristic(uuid) for uuid in (EVENT, COMMAND, WALK))
            if (event is None or "notify" not in event.properties or
                command is None or "write" not in command.properties or
                walk is None or "notify" not in walk.properties):
                raise ConnectionError("필수 GATT 특성 또는 속성이 일치하지 않습니다.")

            async def write(packet: bytes) -> None:
                try:
                    await client.write_gatt_char(command, packet, response=True)
                except (BleakError, OSError) as error:
                    raise ConnectionError("Arduino GATT Write 실패") from error

            self.stage = "subscribe_event"
            await asyncio.wait_for(client.start_notify(event, lambda _, data: session.receive_event(bytes(data))),
                                   self._timeout)
            subscriptions.append(event)
            self.stage = "subscribe_walk"
            await asyncio.wait_for(client.start_notify(walk, lambda _, data: session.receive_walk(bytes(data))),
                                   self._timeout)
            subscriptions.append(walk)
            self.stage = "game"
            await session.run(write, ready)
        finally:
            connected = False
            session.close()
            try:
                for characteristic in reversed(subscriptions):
                    if not client.is_connected:
                        break
                    try:
                        await asyncio.wait_for(client.stop_notify(characteristic), min(2.0, self._timeout))
                    except (BleakError, DBusError, OSError, asyncio.TimeoutError):
                        # The peripheral may already be out of range. Always attempt disconnect.
                        break
            finally:
                if client.is_connected:
                    await asyncio.wait_for(client.disconnect(), self._timeout)
