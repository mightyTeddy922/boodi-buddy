"""MicroPython 부팅 진입점. 보드에 설치된 현장 설정으로만 게임을 시작한다."""


def run(firmware, poll_ms, ticks_ms, sleep_ms):
    if type(poll_ms) is not int or poll_ms <= 0:
        raise ValueError("게임 루프 확인 간격을 설정하세요.")
    while True:
        firmware.step(ticks_ms())
        sleep_ms(poll_ms)


def main():
    try:
        import board_config
    except ImportError as error:
        raise RuntimeError("검증된 Nano 장치 설정(board_config.py)이 필요합니다.") from error
    import time
    from os import urandom

    from nano_profile import assemble

    profile = board_config.create_profile()
    mode = getattr(profile, "ble_mode", "secure")
    try:
        import bluetooth
    except ImportError:
        if mode != "demo":
            raise RuntimeError("보호 BLE에는 표준 bluetooth 모듈이 필요합니다.")
        import ubluepy as bluetooth
    firmware = assemble(profile, bluetooth, time, urandom)
    run(firmware, board_config.POLL_MS, time.ticks_ms, time.sleep_ms)


if __name__ == "__main__":
    main()
