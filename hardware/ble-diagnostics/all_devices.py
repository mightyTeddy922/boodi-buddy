"""Interactive Boodi Buddy bench test. BLE only."""
import asyncio
import struct
import sys
import time
from contextlib import AsyncExitStack

from gps_detail import Sky
from check import SERVICE, EVENT, GPS, DHT, camera, decode

COMMAND = SERVICE.replace("3000-", "3002-")


def ask(message):
    return input(message + " [y/N] ").strip().lower() in ("y", "yes", "네", "ㅇ")


def packet(data):
    return len(data) == 20 and data[1] in (0xD2, 0xD3) and (data[2] & 0xE0) == 0x60


async def bluetooth(stack, gps=False):
    from bleak import BleakScanner, BleakClient
    print("BLE BOODI-12 검색 중…")
    for attempt in range(2):
        found = await BleakScanner.discover(timeout=5, return_adv=True)
        boards = [d for d, a in found.values()
                  if (a.local_name or d.name) == "BOODI-12" or SERVICE in a.service_uuids]
        if boards:
            break
        if not attempt:
            print("BLE 광고 재검색 중…")
    if len(boards) != 1:
        raise RuntimeError(f"BOODI-12 {len(boards)}대. 전원과 다른 BLE 연결을 확인하세요.")
    client = await stack.enter_async_context(BleakClient(boards[0], timeout=10))
    service = client.services.get_service(SERVICE)
    if not service or not service.get_characteristic(EVENT) or not service.get_characteristic(COMMAND):
        raise RuntimeError("진단 명령 특성 없음")
    queue = asyncio.Queue()
    await client.start_notify(EVENT, lambda _, data: queue.put_nowait(bytes(data)))

    async def read():
        return await asyncio.wait_for(queue.get(), 9)

    async def outputs(command):
        await client.write_gatt_char(COMMAND, command, response=True)

    first = await read()
    if not packet(first) or (gps and first[1] != 0xD3):
        raise RuntimeError("진단 펌웨어 업데이트 필요")
    return read, outputs


def summary(rows):
    rows = [row[1:] for row in rows]  # drop sequence number
    result = {}
    last = rows[-1]
    # Several notifications reuse one DHT sample. Do not count them as separate reads.
    good = [r for r in rows if (r[2] & 7) == 1]
    errors = sorted({r[2] & 7 for r in rows if (r[2] & 7) > 1})
    issues = ", ".join(DHT[c] if c < len(DHT) else "미상 오류" for c in errors)
    if good:
        sample = good[-1]
        state = f"간헐 오류 ({issues})" if errors else "정상"
        result["DHT11"] = f"{state} 최근 유효값 {sample[3]/10:.1f}°C {sample[4]/10:.1f}%"
    else:
        result["DHT11"] = "확인 필요 " + (issues or "측정 대기")
    imu = [r for r in rows if r[1] & 16]
    moved = any(max(axis)-min(axis)>250 for axis in zip(*(r[5:8] for r in imu)))
    result["IMU"] = ("동작 감지" if moved and last[1] & 16 else
                     "기울임 재검사" if last[1] & 16 else "응답 확인 필요")
    for i, label in [(8,"조이스틱 X"), (9,"조이스틱 Y")]:
        values = [r[i] for r in rows]
        ok = min(values)<250 and max(values)>770 and any(350<v<674 for v in values)
        result[label] = ("양방향 감지" if ok else "재검사") + f" ({min(values)}~{max(values)})"
    result["D5 버튼"] = ("눌림·해제 감지" if len({r[2]>>4 for r in rows})>1
                       and not last[1]&4 else "재검사")
    gps = last[1] & 3
    result["GPS 통신"] = "정상" if gps>=2 else GPS[gps]
    if gps == 0:
        result["GPS 통신"] += " (전원·공통 GND·GPS TX → Nano RX 확인)"
    result["GPS 위치"] = ("판정 보류 (통신 먼저 확인)" if gps < 2 else
                        "좌표 확정" if gps == 3 else "미확정 (실외에서 재검사)")
    return result


async def execute(read, outputs, command):
    await outputs(command)

    async def ack():
        while await read() != b'DONE':
            pass

    await asyncio.wait_for(ack(), 10)


async def buzzers(read, outputs, result):
    if not await asyncio.to_thread(ask, "Nano D3 부저 배선을 확인했나요? 3핀 모듈은 S → D3, VCC → 정격 전원, − → 공통 GND. S는 3.3V 제어 가능하고 D3로 5V가 들어오지 않아야 합니다. 2핀은 직접 구동 가능 시에만 연결하세요."):
        return
    for name, command, pattern, question in [
        ("능동형", b"ACTV", "같은 높이로 두 번", "딸깍 소리 외에 삐 소리가 두 번 들렸나요?"),
        ("수동형", b"PASV", "1 → 2 → 3 kHz", "음높이가 올라가는 세 음이 들렸나요?"),
    ]:
        print(f"{name} 신호 재생 중 — {pattern}", flush=True)
        await execute(read, outputs, command)
        heard = await asyncio.to_thread(ask, question)
        result["부저 "+name] = "청취 확인" if heard else "패턴 미확인"
    result.pop("부저", None)


async def run_tests(read, outputs, result):
    if await asyncio.to_thread(ask, "LCD와 공통 양극 LED를 테스트할까요?"):
        print("LCD 삼색 세로줄 → LED 빨강·초록·파랑")
        await execute(read, outputs, b"TEST")
        result["출력 명령"] = "실행 응답 수신"
        for name, question in [("LCD","삼색 세로줄이 동시에 보이나요?"),
                               ("RGB LED","빨강 → 초록 → 파랑으로 켜졌나요?")]:
            result[name] = "직접 확인" if await asyncio.to_thread(ask, name+" "+question) else "확인 필요"
    await buzzers(read, outputs, result)
    print("20초 동안 조이스틱을 중앙에서 상하좌우 끝까지 각각 1초씩 유지하세요.")
    print("D5와 GND 사이의 버튼을 1초 눌렀다 떼고 보드를 약 45도 기울여 2초 유지하세요.")
    rows = []
    start = time.monotonic()
    while time.monotonic()-start < 20:
        data = await read()
        if not packet(data):
            continue
        # Discard queued readings from the visual/audio questions.
        if time.monotonic()-start < .4:
            continue
        rows.append(struct.unpack("<4B8h", data))
        print(decode(data), flush=True)
    if len(rows)<5:
        raise RuntimeError("측정값 부족")
    result.update(summary(rows))


async def dht_test(read, outputs, result):
    print("DHT11 새 측정 10회 검사 중 (약 22초)")
    previous = None
    samples = []
    deadline = time.monotonic() + 32
    while len(samples) < 10 and time.monotonic() < deadline:
        data = await read()
        if not packet(data):
            continue
        toggle = data[3] & 8
        if previous is None:
            previous = toggle
            continue
        if toggle == previous:
            continue
        previous = toggle
        row = struct.unpack("<4B8h", data)
        samples.append(row)
        print(f"{len(samples)}/10", decode(data).split(" |")[0], flush=True)
        ok = sum((r[3] & 7) == 1 for r in samples)
        result["DHT11"] = f"수신한 새 측정 {len(samples)}회 중 {ok}회 성공. " + summary(samples)["DHT11"]
    if len(samples) < 10:
        raise TimeoutError("새 측정 10회 미수신")


async def gps_test(read, outputs, result):
    print("GPS 위성 검사 약 30초. 신호의 — 표시는 값 미보고. 좌표는 화면에만 표시합니다.")
    sky = Sky()
    await outputs(b"GPS?")
    states = []
    previous = {}
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        frame = await read()
        if not packet(frame):
            sky.feed(frame)
            continue
        gps = frame[2] & 3
        states.append(gps)
        info = sky.report(gps)
        for key in previous:
            result.pop(key, None)
        result.update(info)
        if len(states) == 1 or len(states) % 10 == 0 or gps != states[-2]:
            print(GPS[gps], *(f"{k} {v}" for k,v in info.items()), sep=" | ", flush=True)
        previous = info
        result["GPS 통신"] = ("정상 (유효 GGA/RMC 수신)" if gps >= 2 else
                            GPS[gps] if gps else "수신 없음 (전원·공통 GND·GPS TX → Nano RX 확인)")
        if gps < 2 and max(states) >= 2:
            result["GPS 통신"] += " — 유효 데이터 수신 후 끊김"
        result["GPS 위치"] = GPS[gps] if gps >= 2 else "판정 보류"
    if not states:
        raise TimeoutError("Nano 진단 알림 부족")


async def main(buzzer_only=False, dht_only=False, gps_only=False):
    result = {name:"미검사" for name in ["BLE","LCD","RGB LED","부저","DHT11","IMU",
                                       "조이스틱 X","조이스틱 Y","D5 버튼","GPS 통신","GPS 위치"]}
    if gps_only:
        result = {"BLE":"미검사", "GPS 통신":"미검사", "GPS 위치":"미검사"}
    elif dht_only:
        result = {"BLE":"미검사", "DHT11":"미검사"}
    elif buzzer_only:
        result = {"BLE":"미검사", "부저":"미검사"}
    else:
        result["웹캠"] = "3프레임 수신" if camera() else "장치 또는 프레임 확인 필요"
    try:
        async with AsyncExitStack() as stack:
            result["BLE"] = "연결 또는 알림 확인 필요"
            link = await bluetooth(stack, gps_only)
            result["BLE"] = "BLE Notify 수신"
            test = gps_test if gps_only else dht_test if dht_only else buzzers if buzzer_only else run_tests
            await test(*link, result)
            return 0
    except Exception as exc:
        result["BLE"] += " (검사 중단)"
        print(f"검사 중단 {type(exc).__name__} {exc}")
        return 1
    finally:
        print("\n=== 부디버디 검사 결과 ===")
        for label, value in result.items():
            print(f"{label}  {value}")


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main("--buzzer" in sys.argv, "--dht" in sys.argv, "--gps" in sys.argv)))
    except KeyboardInterrupt:
        sys.exit(130)
