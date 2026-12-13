"""Nano 전용 BLE 검사. 게임 런타임을 중지한 뒤 개발 DB의 상태와 ID 범위를 사용한다."""

import asyncio
import fcntl
import sys
from pathlib import Path
from time import monotonic

from bleak import BleakClient, BleakScanner

from jetson.ble_transport import COMMAND, EVENT, SERVICE, WALK
from jetson.runtime_store import CommandIds, RuntimeStore
from simulator.ble_codec import Command, CommandCode, EventCode, encode_command, parse_event

DATA = Path(__file__).resolve().parents[2] / "jetson/data/development/sqlite"


async def discover():
    for _ in range(2):
        devices = await BleakScanner.discover(timeout=5, return_adv=True)
        boards = [device for device, adv in devices.values()
                  if (adv.local_name or device.name) == "BOODI-12" and SERVICE in adv.service_uuids]
        if boards:
            break
    if len(boards) != 1:
        raise RuntimeError(f"BOODI-12 게임 서비스 {len(boards)}대 발견")
    return boards[0]


async def check():
    store = RuntimeStore(DATA / "boodi.db")
    ids = CommandIds(DATA / "ble-command-id")
    board = await discover()
    for attempt in range(2):
        async with BleakClient(board, timeout=12) as client:
            service = client.services.get_service(SERVICE)
            if not service or not all(service.get_characteristic(uuid) for uuid in (EVENT, COMMAND, WALK)):
                raise RuntimeError("게임용 GATT 특성 확인 실패")
            queue = asyncio.Queue()
            await client.start_notify(EVENT, lambda _, data: queue.put_nowait(bytes(data)))
            await client.start_notify(WALK, lambda *_: print("산책 기록 대기 중. 게임 런타임에서 정산하세요."))
            print("BLE event, walk 구독 완료", flush=True)

            async def send(command, expected=0):
                packet = encode_command(command)
                start = monotonic()
                await client.write_gatt_char(COMMAND, packet, response=True)
                while True:
                    data = await asyncio.wait_for(queue.get(), 4 - (monotonic() - start))
                    _, code, args = parse_event(data)
                    if code == EventCode.EXEC_ACK:
                        if args != (command.cmd_id, expected):
                            raise RuntimeError("실행 ACK 불일치")
                        print(command.code.name, "성공" if not expected else "충돌 거절",
                              f"{monotonic() - start:.3f}초", flush=True)
                        return

            state = store.state().device_state()
            await send(Command(ids.next(), CommandCode.STATE, state))
            if not attempt:
                effect = Command(ids.next(), CommandCode.ACTION, (3, 1, 1))
                await send(effect)
                await send(effect)
                await send(Command(effect.cmd_id, CommandCode.ACTION, (5, 2, 2)), expected=1)
                await send(Command(ids.next(), CommandCode.ACTION, (5, 2, 2)))
            count = 0
            deadline = monotonic() + 13
            while count < 3:
                data = await asyncio.wait_for(queue.get(), deadline - monotonic())
                _, code, args = parse_event(data)
                if code == EventCode.ENV:
                    print(f"ENV {args[0]/10:.1f}°C {args[1]/10:.1f}%", flush=True)
                    count += 1
                else:
                    print(code.name, args)
            await client.stop_notify(WALK)
            await client.stop_notify(EVENT)
        await asyncio.sleep(1)
    print("BLE 재접속과 새 STATE 동기화 완료")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        with (DATA / "game-runtime.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            asyncio.run(check())
    elif sys.argv[1:] == ["--address"] and not sys.stdout.isatty():
        print(asyncio.run(discover()).address)
    else:
        sys.exit("실물 출력 검사는 --check 로 실행하세요.")
