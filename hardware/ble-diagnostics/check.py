"""Jetson BLE sensor monitor. No firmware writes or serial port needed."""
import asyncio
from pathlib import Path
import struct
import subprocess
import sys

SERVICE = "f3d23000-92bc-45d8-a923-045ddf66a91a"
EVENT = SERVICE.replace("3000-", "3001-")
GPS = ["수신 없음", "수신 중, 유효 GGA/RMC 대기", "좌표 미확정", "좌표 확정"]
DHT = ["대기", "정상", "응답 없음", "시간 초과", "체크섬 오류", "범위 오류"]


def decode(data):
    if len(data) != 20 or data[1] not in (0xD1, 0xD2, 0xD3):
        return "기존 펌웨어 이벤트 (형식 미확인) " + data.hex()
    seq, _, flags, status, t, h, ax, ay, az, x, y, peak = struct.unpack("<4B8h", data)
    code = status & (7 if data[1] in (0xD2, 0xD3) else 15)
    env = DHT[code] if code < len(DHT) else "알 수 없음"
    if code == 1:
        env = f"{t/10:.1f}°C {h/10:.1f}%"
    imu = "새 값 없음" if flags & 8 else "초기화 실패"
    if flags & 16:
        imu = f"({ax/1000:.2f},{ay/1000:.2f},{az/1000:.2f})g 최대 {peak/1000:.2f}g"
    return (f"#{seq} DHT11 {env} | IMU {imu} | X={x} Y={y} | "
            f"D5 {'누름' if flags & 4 else '뗌'} 누적(16회 순환)={status>>4} | GPS {GPS[flags&3]}")


def camera():
    devices = sorted(Path('/dev').glob('video[0-9]*'))
    for dev in devices:
        try:
            subprocess.run(["v4l2-ctl", "-d", str(dev), "--stream-mmap",
                            "--stream-count=3", "--stream-to=/dev/null"],
                           timeout=6, check=True, capture_output=True)
            print(f"웹캠 {dev} 3프레임 수신")
            return True
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"{dev} 검사 실패 {exc}")
    if not devices:
        print("웹캠 장치 없음 (/dev/video*)")


async def monitor():
    from bleak import BleakClient, BleakScanner
    print("BOODI-12 검색 중")
    found = await BleakScanner.discover(timeout=6, return_adv=True)
    matches = [dev for dev, adv in found.values()
               if (adv.local_name or dev.name) == "BOODI-12" or SERVICE in adv.service_uuids]
    if len(matches) != 1:
        print(f"후보 {len(matches)}대. BOODI-12 한 대만 광고 중인지 확인하세요.")
        return 1
    count = 0

    def receive(_, data):
        nonlocal count
        count += 1
        print(decode(data), flush=True)

    async with BleakClient(matches[0]) as client:
        service = client.services.get_service(SERVICE)
        if not service or not service.get_characteristic(EVENT):
            print("기획안의 서비스 또는 event 특성이 없습니다.")
            return 1
        await client.start_notify(EVENT, receive)
        print("구독 완료. 조이스틱을 움직이고 D5를 누른 뒤 보드를 가볍게 기울이세요. Ctrl+C 종료")
        while client.is_connected:
            before = count
            await asyncio.sleep(5)
            if count == before:
                print("5초간 알림 없음. 이벤트 발생 조건이나 펌웨어를 확인하세요.")
    print("BLE 연결 종료")
    return 1


if __name__ == "__main__":
    camera()
    try:
        sys.exit(asyncio.run(monitor()))
    except KeyboardInterrupt:
        pass
    except PermissionError as exc:
        sys.exit(f"BLE 접근 거부 (BlueZ/D-Bus) {exc}")
    except Exception as exc:
        sys.exit(f"BLE 검사 실패 {type(exc).__name__} {exc}")
