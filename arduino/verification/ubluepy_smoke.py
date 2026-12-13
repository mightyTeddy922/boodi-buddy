"""nRF ubluepy 이벤트와 과제 시연용 게임 GATT 순서를 모의한다."""

from struct import pack

from ble_link import COMMAND, EVENT, SERVICE, WALK
from protocol import ACTION, STATE
from ubluepy_link import UbluepyDemoLink


class Characteristic:
    PROP_WRITE, PROP_NOTIFY, ATTR_CCCD = 8, 16, 1

    def __init__(self, uuid, props, attrs=0):
        self.uuid, self.props, self.attrs = uuid, props, attrs
        self.notifications = []

    def write(self, packet):
        self.notifications.append(packet)


class Service:
    def __init__(self, uuid):
        self.uuid, self.endpoints = uuid, []

    def addCharacteristic(self, endpoint):
        self.endpoints.append(endpoint)


class Peripheral:
    def __init__(self):
        self.adverts = 0

    def addService(self, service):
        self.service = service

    def setConnectionHandler(self, handler):
        self.event = handler

    def advertise(self, device_name, services):
        assert device_name == "BOODI-12" and services == [self.service]
        self.adverts += 1


class Constants:
    EVT_GAP_CONNECTED, EVT_GAP_DISCONNECTED, EVT_GATTS_WRITE = 16, 17, 80


class Ubluepy:
    Characteristic, Service, Peripheral = Characteristic, Service, Peripheral
    UUID = str
    constants = Constants()


def check():
    link = UbluepyDemoLink(Ubluepy)
    peripheral = link._peripheral
    assert peripheral.service.uuid == SERVICE
    assert [(item.uuid, item.props, item.attrs) for item in peripheral.service.endpoints] == [
        (EVENT, 16, 1), (COMMAND, 8, 0), (WALK, 16, 1),
    ]
    assert link.session is None and peripheral.adverts == 1
    peripheral.event(16, 0, None)
    assert link.session == 1 and not link.walk_ready(1)
    peripheral.event(80, 9, b"\x01\x00")
    assert link.read_command(1) is None
    peripheral.event(80, 8, pack("<IBBBB", 1, ACTION, 3, 1, 1))
    assert link.read_command(1) is None
    packet = pack("<IBBBBBB", 2, STATE, 1, 30, 50, 50, 0)
    volatile = bytearray(packet)
    peripheral.event(80, 8, volatile)
    volatile[0] = 99
    assert link.read_command(1) == packet
    assert link.send_event(1, b"event") and link.send_walk(1, b"walk")
    assert peripheral.service.endpoints[0].notifications == [b"event"]
    assert peripheral.service.endpoints[2].notifications == [b"walk"]
    peripheral.event(17, 0, None)
    assert link.session is None and peripheral.adverts == 2
    peripheral.event(16, 0, None)
    assert link.session == 2 and not link.send_event(1, b"old") and not link.walk_ready(2)


if __name__ == "__main__":
    check()
    print("Arduino ubluepy demo checks passed")
