"""현장에서 확인한 Nano 설정을 게임기 구현에 연결한다."""

from struct import unpack

from ble_link import BleLink
from device import Device
from firmware import Firmware
from geofence import Geofence
from gps import GPSReceiver, WalkGPS
from hansung_campus import HANSUNG_MAIN_BOUNDARY, MAX_FIX_GAP_MS
from peripherals import Actions, Inputs
from tft import GameDisplay, SpritePlayer, ST7735
from tft_ui import TftMenu
from ubluepy_link import UbluepyDemoLink


def assemble(profile, bluetooth, time, random_bytes):
    """핀과 배포 설정을 확정한 프로필로만 주변 장치를 조립한다."""
    io = profile.io
    boundary = getattr(profile, "boundary", HANSUNG_MAIN_BOUNDARY)
    geofence = Geofence(boundary, getattr(profile, "places", {}))
    device = Device(geofence.place_codes)
    tft = ST7735(io.spi, io.cs, io.dc, io.reset, time.sleep_ms, **profile.panel)
    sprites = SpritePlayer(tft, profile.sprite_files, profile.sprite_x, profile.sprite_y,
                           profile.frame_ms, time.ticks_diff)
    menu = TftMenu(tft, profile.labels_file, profile.sprite_x, profile.sprite_y)
    display = GameDisplay(sprites, menu, time.ticks_ms)
    inputs = Inputs(io.axis, io.button, io.dht, io.acceleration,
                    time.ticks_diff, **profile.input_timing)
    actions = Actions(sprites, io.led, io.tone, time.ticks_diff, profile.sounds)
    gps = WalkGPS(GPSReceiver(io.uart), geofence.classify, time.ticks_diff,
                  getattr(profile, "gps_max_gap_ms", MAX_FIX_GAP_MS), geofence.segment_inside)
    mode = getattr(profile, "ble_mode", "secure")
    if mode == "demo" and hasattr(bluetooth, "Peripheral"):
        link = UbluepyDemoLink(bluetooth)
    elif mode in ("secure", "demo"):
        policy = profile.peer_policy if mode == "secure" else None
        link = BleLink(bluetooth, policy, profile.advertising_us, demo=mode == "demo")
    else:
        raise ValueError("BLE 프로필에는 secure 또는 demo를 지정하세요.")

    def next_session():
        for _ in range(8):
            session = unpack("<Q", random_bytes(8))[0]
            if session:
                return session
        raise RuntimeError("GPS 산책에 필요한 난수 ID를 생성하지 못했습니다.")

    return Firmware(device, link, inputs, display, actions, gps, next_session,
                    time.ticks_diff, profile.walk_retry_ms, profile.character_timeout_ms)
