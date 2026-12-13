"""MicroPython GATT API를 모의해 등록, 인증 및 구독 경계를 확인한다."""

from ble_link import BleLink, COMMAND, EVENT, SERVICE, WALK


class FakeRadio:
    def __init__(self):
        self.notifications = []
        self.disconnected = []
        self.adverts = []
        self.packet = b""

    def active(self, enabled):
        self.enabled = enabled

    def config(self, **settings):
        assert settings == {"bond": True, "mitm": True, "le_secure": True}

    def gatts_register_services(self, services):
        assert services == ((SERVICE, ((EVENT, 0x10), (COMMAND, 0x3008), (WALK, 0x10))),)
        return ((4, 8, 12),)

    def gatts_set_buffer(self, handle, size, append):
        assert (handle, size, append) == (8, 20, False)

    def irq(self, handler):
        self.handler = handler

    def gap_advertise(self, interval, adv_data):
        self.adverts.append((interval, adv_data))

    def gap_disconnect(self, handle):
        self.disconnected.append(handle)

    def gatts_read(self, handle):
        assert handle == 8
        return self.packet

    def gatts_notify(self, connection, handle, packet):
        self.notifications.append((connection, handle, packet))


class Bluetooth:
    UUID = str
    BLE = FakeRadio


class Policy:
    def __init__(self):
        self.subscriptions = set()

    def registered_peer(self, kind, address):
        return (kind, address) == (0, b"ABCDEF")

    def get_secret(self, kind, index, key):
        return None

    def subscribed(self, connection, handle):
        return (connection, handle) in self.subscriptions


def check():
    policy = Policy()
    link = BleLink(Bluetooth, policy, 125000)
    radio = link._radio
    assert link.session is None
    advert = b"\x02\x01\x06\x09\x09BOODI-12\x11\x07\x1a\xa9\x66\xdf\x5d\x04\x23\xa9\xd8\x45\xbc\x92\x00\x30\xd2\xf3"
    assert radio.adverts == [(125000, advert)]
    radio.handler(1, (3, 0, b"UNKNWN"))
    radio.handler(28, (3, True, True, True, 16))
    assert radio.disconnected == [3] and link.session is None
    radio.handler(1, (1, 0, b"ABCDEF"))
    radio.packet = b"data"
    radio.handler(3, (1, 8))
    radio.handler(28, (1, True, False, True, 16))
    assert link.session is None and link.read_command(1) is None
    radio.handler(28, (1, True, True, True, 16))
    assert link.session == 1 and not link.send_event(1, b"e")
    radio.handler(3, (1, 8))
    assert link.read_command(1) is None
    policy.subscriptions.add((1, 4))
    assert link.read_command(1) == b"data"
    assert link.send_event(1, b"e") and not link.send_walk(1, b"w")
    policy.subscriptions.add((1, 12))
    assert link.send_walk(1, b"w") and radio.notifications == [(1, 4, b"e"), (1, 12, b"w")]
    radio.handler(28, (1, False, False, True, 16))
    assert not link.send_event(1, b"e") and link.session is None
    radio.handler(2, (1, 0, b"ABCDEF"))
    radio.handler(1, (1, 0, b"ABCDEF"))
    radio.handler(28, (1, True, True, True, 16))
    assert link.session == 2 and not link.send_event(1, b"e")
    assert radio.handler(30, (0, b"key", b"secret")) is False


if __name__ == "__main__":
    check()
    print("Arduino GATT checks passed (advertisement, authorization, subscriptions)")
