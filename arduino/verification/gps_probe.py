"""REPL에서 설정된 GPS UART의 수신과 fix 상태를 좌표 노출 없이 확인한다."""

from gps import GPSReceiver


def sample(uart, duration_ms=10000):
    from time import sleep_ms, ticks_diff, ticks_ms

    receiver = GPSReceiver(uart)
    received = valid = unavailable = 0

    def observe(position):
        nonlocal valid, unavailable
        if position is None:
            unavailable += 1
        else:
            valid += 1

    started = ticks_ms()
    while ticks_diff(ticks_ms(), started) < duration_ms:
        count = receiver.poll(observe)
        received += count
        if not count:
            sleep_ms(10)
    return {"received_bytes": received, "valid_fixes": valid, "unavailable_fixes": unavailable}
