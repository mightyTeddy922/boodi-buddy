"""제작한 TFT 파일, 캠퍼스 판정, I/O 보드 드라이버를 모의한다."""

import sys
from struct import pack

from ble_smoke import Bluetooth, Policy
from geofence import Geofence
from hansung_campus import HANSUNG_MAIN_BOUNDARY, MAX_FIX_GAP_MS
from nano_io import CommonAnodeLed, DhtReading, LSM9DS1, NanoIO, PassiveTone
from nano_profile import assemble
from protocol import FEED, STATE, STATUS
from tft import FRAME_BYTES, SpritePlayer
from tft_ui import STATS_COLORS, TftMenu


class Screen:
    width, height = 128, 160

    def __init__(self):
        self.fills = []
        self.writes = []

    def fill(self, x, y, width, height, color):
        assert 0 <= x < x + width <= self.width and 0 <= y < y + height <= self.height
        self.fills.append((x, y, width, height, color))

    def blit(self, x, y, width, height, pixels):
        assert 0 <= x < x + width <= self.width and 0 <= y < y + height <= self.height
        assert len(pixels) == width * height * 2
        self.writes.append(bytes(pixels))


class Bus:
    def __init__(self):
        self.writes = []
        self.ready = False
        self.identity = b"\x68"

    def readfrom_mem(self, address, register, length):
        assert address == 0x6b
        if (register, length) == (0x0f, 1):
            return self.identity
        if (register, length) == (0x17, 1):
            return bytes((self.ready,))
        assert (register, length) == (0x28, 6)
        return pack("<hhh", 8192, -8192, 4096)

    def writeto_mem(self, address, register, value):
        assert address == 0x6b
        self.writes.append((register, value))


class PWM:
    def __init__(self):
        self.calls = []

    def freq(self, value):
        self.calls.append(("freq", value))

    def duty_u16(self, value):
        self.calls.append(("duty", value))


class Pin:
    IN, OUT, PULL_UP = 0, 1, 2

    def __init__(self, name, mode=0, pull=None, value=0):
        self.level = 1 if pull else value

    def __call__(self, value):
        self.level = value

    def value(self):
        return self.level


class ADC:
    def __init__(self, pin):
        pass

    def read_u16(self):
        return 32768


class Machine:
    Pin = Pin
    ADC = ADC


class UART:
    def any(self):
        return 0


class Spi:
    def write(self, data):
        assert data


class Clock:
    def sleep_ms(self, ms):
        pass

    def ticks_ms(self):
        return 0

    def ticks_diff(self, now, before):
        return now - before


class DHT:
    class DHT11:
        def __init__(self, pin):
            pass

        def measure(self):
            pass

        def temperature(self):
            return 24

        def humidity(self):
            return 60


def check_io():
    bus, delays = Bus(), []
    imu = LSM9DS1(bus, delays.append)
    assert delays == [10] and bus.writes == [(0x22, b"\x05"), (0x22, b"\x44"), (0x1f, b"\x38"), (0x20, b"\x70")]
    assert imu() is None
    bus.ready = True
    assert imu() == (1, -1, 0.5)
    bus.identity = b"\x00"
    try:
        LSM9DS1(bus, delays.append)
    except OSError:
        pass
    else:
        raise AssertionError("장치 ID 오류를 거절해야 합니다.")
    rgb = [[], [], []]
    led = CommonAnodeLed(*(channel.append for channel in rgb))
    led(1)
    assert tuple(channel[-1] for channel in rgb) == (1, 0, 1)
    led(2)
    assert tuple(channel[-1] for channel in rgb) == (0, 1, 1)
    pwm = PWM()
    tone = PassiveTone(pwm)
    tone(1500)
    tone(0)
    assert pwm.calls == [("duty", 0), ("duty", 0), ("freq", 1500), ("duty", 32768), ("duty", 0)]
    probe = type("Dht", (), {"measure": lambda self: None, "temperature": lambda self: 24,
                            "humidity": lambda self: 60})()
    assert DhtReading(probe)() == (240, 600)


def check_geofence():
    vertices = ((0, 0), (0, 10000), (4000, 10000), (4000, 4000), (10000, 4000), (10000, 0))
    campus = Geofence(vertices + (vertices[0],), {2: ((1000, 1000), 20), 1: ((1000, 1000), 10)})
    assert campus.classify((-1, 0)) is None
    assert campus.classify(None) is None
    assert campus.classify((8000, 8000)) is None
    assert campus.classify((10000, 4000)) == ()
    assert campus.classify((1000, 1000)) == (1, 2)
    assert campus.classify((1000, 1120)) == (2,)
    assert campus.classify((1000, 1200)) == ()
    assert campus.segment_inside((1000, 1000), (1000, 8000))
    assert not campus.segment_inside((8000, 1000), (1000, 8000))
    hansung = Geofence(HANSUNG_MAIN_BOUNDARY, {})
    assert hansung.classify((37582112, 127010540)) == ()
    assert hansung.classify((37587810, 127012793)) is None
    assert MAX_FIX_GAP_MS == 2500
    for bad in (((0, 0), (3000, 3000), (0, 4000), (2000, 0)), ((0, 0), (1, 1), (2, 2))):
        try:
            Geofence(bad, {})
        except ValueError:
            pass
        else:
            raise AssertionError("유효하지 않은 캠퍼스 경계를 거절해야 합니다.")


def check_assets(directory):
    screen = Screen()
    menu = TftMenu(screen, directory + "/labels.bin", 40, 55)
    menu(None, None, (STATUS,), 0, True, False, False)
    assert len(screen.writes) == 4
    state = (1, 0, 50, 100, 0)
    menu(state, 2, (FEED, STATUS), 0, True, False, True)
    full = [fill for fill in screen.fills if fill[4] in STATS_COLORS]
    assert [fill[2] for fill in full] == [58, 116]
    assert [fill[4] for fill in full] == list(STATS_COLORS[1:])
    before = len(screen.writes), len(screen.fills)
    menu(state, 2, (FEED, STATUS), 0, True, False, True)
    assert before == (len(screen.writes), len(screen.fills))
    for character, name in enumerate(("boogi", "nyangi", "sangjji"), 1):
        path = directory + "/" + name + ".rgb565"
        with open(path, "rb") as sheet:
            sheet.seek(0, 2)
            assert sheet.tell() == 32 * FRAME_BYTES
        sprites = SpritePlayer(screen, {character: path}, 40, 55, 50, lambda new, old: new - old)
        sprites.show_base(character, 7, 0)
        sprites.poll_base(50)
        assert len(screen.writes[-1]) == FRAME_BYTES
        assert screen.writes[-1] != screen.writes[-2]


def check_profile_assembly(directory):
    clock = Clock()
    profile = type("Profile", (), {})()
    pins = {name: index for index, name in enumerate(("D2", "D3", "D5", "D6", "D7", "D8", "D9", "D10", "A0", "A3"))}
    profile.io = NanoIO(Machine, DHT, pins, Spi(), UART(), lambda: (0, 0, 1), lambda _: PWM(), "A0")
    profile.boundary = ((0, 0), (0, 10000), (10000, 10000), (10000, 0))
    profile.places = {1: ((200, 400), 5)}
    profile.labels_file = directory + "/labels.bin"
    profile.sprite_files = {index: directory + "/" + name + ".rgb565"
                            for index, name in enumerate(("boogi", "nyangi", "sangjji"), 1)}
    profile.panel = {"width": 128, "height": 160, "madctl": 0xc8}
    profile.sprite_x, profile.sprite_y, profile.frame_ms = 40, 55, 50
    profile.input_timing = {"axis_low": 23000, "axis_high": 43000, "debounce_ms": 30, "dht_ms": 2200,
                            "imu_ms": 25, "shake_threshold": 1.25, "shake_refractory_ms": 300}
    profile.sounds = {1: [(1400, 100)], 2: [(2400, 40)]}
    profile.peer_policy = Policy()
    profile.advertising_us = 125000
    profile.walk_retry_ms, profile.character_timeout_ms, profile.gps_max_gap_ms = 1000, 500, 1500
    game = assemble(profile, Bluetooth, clock, lambda length: b"\x01" * length)
    game.step(0)
    assert game.device.state is None
    radio = game.link._radio
    profile.peer_policy.subscriptions.add((1, 4))
    radio.handler(1, (1, 0, b"ABCDEF"))
    radio.handler(28, (1, True, True, True, 16))
    radio.packet = pack("<IBBBBBB", 1, STATE, 3, 30, 60, 70, 0)
    radio.handler(3, (1, 8))
    game.step(1)
    assert game.device.state == (3, 30, 60, 70, 0)
    assert radio.notifications[-1][2] == pack("<HBIB", 1, 4, 1, 0)


if __name__ == "__main__":
    check_io()
    check_geofence()
    check_assets(sys.argv[1])
    check_profile_assembly(sys.argv[1])
    print("Arduino profile checks passed (TFT assets, status rendering, geofence and I/O drivers)")
