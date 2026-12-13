"""실물 없이 MicroPython 게임기 프로필을 조립하는 시험용 Nano와 GPS."""

from struct import pack

from ble_smoke import FakeRadio, Policy
from gps_smoke import nmea
from nano_io import LSM9DS1, NanoIO
from nano_profile import assemble
from profile_smoke import Bus, Clock, DHT, Pin, PWM
from tft import FRAME_BYTES

PEER = b"ABCDEF"


class BufferedUART:
    def __init__(self):
        self.buffer = bytearray()

    def any(self):
        return len(self.buffer)

    def readinto(self, buffer, length):
        # Unaligned reads also exercise NMEA framing.
        size = min(length, 23)
        buffer[:size] = self.buffer[:size]
        del self.buffer[:size]
        return size

    def position(self, second, campus=True):
        minute, second = divmod(second, 60)
        utc = ("12%02d%02d.00" % (minute, second)).encode()
        latitude = b"0000.06000" if campus else b"0006.00000"
        self.buffer.extend(nmea(b"GPRMC," + utc + b",A," + latitude + b",N,00000.06000,E,0,0,230394,,,A"))


class PanelSPI:
    def __init__(self):
        self.frame_writes = 0

    def write(self, data):
        if len(data) == FRAME_BYTES:
            self.frame_writes += 1


class AccelerometerBus(Bus):
    def __init__(self):
        super().__init__()
        self.ready = True
        self.raw = (0, 0, 8192)

    def readfrom_mem(self, address, register, length):
        if register == 0x28 and length == 6:
            assert address == 0x6b
            return pack("<hhh", *self.raw)
        return super().readfrom_mem(address, register, length)


class Radio(FakeRadio):
    def __init__(self):
        super().__init__()
        self.handles = set()
        self.ended = None
        self.policy = None

    def gatts_register_services(self, services):
        if services[0][1][1][1] == 0x0008:
            return ((4, 8, 12),)
        return super().gatts_register_services(services)

    def gatts_write(self, attribute, packet, update):
        assert update
        for handle in self.handles:
            if self.policy.subscribed(handle, attribute):
                self.gatts_notify(handle, attribute, packet)

    def attach(self, handle, address, secure):
        self.handles.add(handle)
        self.handler(1, (handle, 0, address))
        if handle in self.handles:
            self.handler(28, (handle, *secure, 16))

    def detach(self, handle):
        if handle in self.handles:
            self.handles.remove(handle)
            self.handler(2, (handle, 0, PEER))

    def gap_disconnect(self, handle):
        if handle not in self.handles:
            return False
        super().gap_disconnect(handle)
        self.detach(handle)
        if self.ended is not None:
            self.ended(handle)
        return True

    def write(self, handle, packet):
        self.packet = bytes(packet)
        self.handler(3, (handle, 8))


class VirtualNano:
    """테스트 전용 GPIO, UART, TFT 및 BLE API. 운영 프로필에 포함하지 않는다."""

    def __init__(self, assets, demo=False):
        self.now = 0
        self.axis = 32768
        self.pins = {}
        self.spi, self.uart, self.imu, self.pwm = PanelSPI(), BufferedUART(), AccelerometerBus(), PWM()
        self.radio, self.policy = Radio(), Policy()
        self.demo = demo
        self.radio.policy = self.policy
        board = self

        class VirtualPin(Pin):
            def __init__(self, name, mode=0, pull=None, value=0):
                super().__init__(name, mode, pull, value)
                board.pins[name] = self

        class VirtualADC:
            def __init__(self, pin):
                pass

            def read_u16(self):
                return board.axis

        machine = type("Machine", (), {"Pin": VirtualPin, "ADC": VirtualADC})
        bluetooth = type("Bluetooth", (), {"BLE": lambda _: self.radio, "UUID": str})()
        self.clock = Clock()
        self.clock.ticks_ms = lambda: self.now
        profile = type("Profile", (), {})()
        pins = {name: name for name in ("D2", "D3", "D5", "D6", "D7", "D8", "D9", "D10", "A0", "A3")}
        accel = LSM9DS1(self.imu, self.clock.sleep_ms)
        profile.io = NanoIO(machine, DHT, pins, self.spi, self.uart, accel, lambda _: self.pwm, "A0")
        profile.boundary = ((0, 0), (0, 10000), (10000, 10000), (10000, 0))
        profile.places = {1: ((1000, 1000), 10)}
        profile.labels_file = assets + "/labels.bin"
        profile.sprite_files = {index: assets + "/" + name + ".rgb565"
                                for index, name in enumerate(("boogi", "nyangi", "sangjji"), 1)}
        profile.panel = {"width": 128, "height": 160, "madctl": 0xc8}
        profile.sprite_x, profile.sprite_y, profile.frame_ms = 40, 55, 50
        profile.input_timing = {"axis_low": 24000, "axis_high": 40000, "debounce_ms": 30,
                                "dht_ms": 2200, "imu_ms": 25, "shake_threshold": 1.25,
                                "shake_refractory_ms": 300}
        profile.sounds = {1: [(1400, 100)], 2: [(2400, 40)]}
        profile.peer_policy = self.policy
        profile.ble_mode = "demo" if demo else "secure"
        profile.advertising_us = 125000
        profile.walk_retry_ms, profile.character_timeout_ms, profile.gps_max_gap_ms = 1000, 5000, 1500
        self.profile = profile
        self.bluetooth = bluetooth
        self.game = assemble(profile, bluetooth, self.clock, lambda length: b"\xa5" * length)

    def step(self, milliseconds=10):
        self.now += milliseconds
        self.game.step(self.now)

    def turn(self, right=True):
        self.axis = 65535 if right else 0
        self.step()
        self.axis = 32768
        self.step()

    def press(self):
        self.pins["D5"](0)
        self.step()
        self.step(30)
        self.pins["D5"](1)
        self.step()
        self.step(30)

    def gps_second(self, second, campus=True):
        self.uart.position(second, campus)
        self.step(970)
        while self.uart.any():
            self.step()
