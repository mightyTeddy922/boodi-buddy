"""합성 GPS로 산책 정산을 검사한다. 임시 DB만 사용하며 MQTT로 발행하지 않는다."""

import asyncio
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from jetson.runtime_session import GameSession, Payload
from jetson.runtime_store import CommandIds, RuntimeStore
from simulator.ble_codec import Command, CommandCode, WalkAssembler, parse_command

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "arduino/build"
SQL = ROOT / "docs/specifications"
MOCK_SERVICE = "f3d23f00-92bc-45d8-a923-045ddf66a91a"


def create_store(directory: Path, initial: int = 50) -> RuntimeStore:
    path = directory / "boodi.db"
    with closing(sqlite3.connect(path)) as db, db:
        for name in ("ddl.sql", "seed-prod.sql"):
            db.executescript((SQL / name).read_text(encoding="utf-8"))
        db.execute("UPDATE pets SET energy=? WHERE character_code='sangjji'", (initial,))
    store = RuntimeStore(path)
    store.select_character(3)
    return store


def check_cases() -> None:
    fixture = BUILD / "mock-walk.nmea"
    result = subprocess.run([BUILD / "mock-walk-test", fixture], check=True, stdout=subprocess.PIPE, text=True)
    cases = result.stdout.splitlines()
    assert len(cases) == 8
    for row in cases:
        name, seconds, packet = row.split()
        summary = WalkAssembler(frozenset()).receive(bytes.fromhex(packet))
        assert summary and not summary.places and summary.minutes == int(seconds) // 60
        for initial in (50, 99) if summary.minutes == 45 else (50,):
            with TemporaryDirectory() as directory:
                store = create_store(Path(directory), initial)
                key = f"{summary.session_id:016x}"
                pet, gain = store.settle_walk(key, summary.minutes, ())
                assert pet and gain == min(40, summary.minutes, 100-initial)
                assert store.settle_walk(key, summary.minutes, ()) == (None, gain)
                assert store.state().energy == initial + gain
                assert store.select_character(1).energy == 50
                assert store.select_character(3) == pet
                print(f"{name} 유효 {seconds}초 → {summary.minutes}분, 체력 {initial} → {pet.energy} (중복 지급 없음)")


async def test_board(directory: Path, manual: bool) -> None:
    from bleak.exc import BleakError

    store = create_store(directory)
    ids = CommandIds(directory / "ble-command-id")
    synced = asyncio.Event()
    for attempt in range(3):
        try:
            await run_session(store, ids, manual, synced)
            return
        except (BleakError, ConnectionError, asyncio.TimeoutError) as error:
            if synced.is_set() or attempt == 2:
                raise
            print(f"초기 연결 재시도 {attempt+1}/2 ({type(error).__name__})")
            await asyncio.sleep(2)


async def run_session(store: RuntimeStore, ids: CommandIds, manual: bool, synced: asyncio.Event) -> None:
    from bleak import BleakClient, BleakScanner
    from jetson.ble_transport import COMMAND, EVENT, WALK

    address = os.environ["MOCK_BOARD_ADDRESS"]
    board = await BleakScanner.find_device_by_filter(
        lambda device, adv: device.address == address and MOCK_SERVICE in adv.service_uuids, timeout=20)
    if board is None:
        raise ConnectionError("지정한 Nano의 모의 검사 서비스가 보이지 않습니다.")
    sent: dict[int, Command] = {}
    finished = asyncio.Event()
    walk_ack = False
    started = 0.0
    sensor_count = 0

    def publish(topic: str, payload: Payload) -> None:
        nonlocal sensor_count
        if topic == "boodi/sensor/env" and started and not walk_ack:
            sensor_count += 1
            if sensor_count % 5 == 0:
                print(f"산책 시작 후 {monotonic()-started:.0f}초, 실물 온습도 {sensor_count}건 수신")
        if topic == "boodi/event/walk":
            print(f"임시 DB 정산 완료. 교내 {payload['campus_minutes']}분, 체력 +{payload['hp_gain']}")

    def log(event: str, outcome: str, message: str, **fields: object) -> None:
        nonlocal started, walk_ack
        if outcome != "success":
            print(event, message)
        if event == "ble_input" and fields.get("source") == "WALK":
            started = monotonic()
            print("산책 시작 수신. 좌표 미확정 3초 → 교외 4초 → 교내")
        cmd_id = fields.get("cmd_id")
        if event == "ble_command_ack" and outcome == "success" and isinstance(cmd_id, int):
            command = sent[cmd_id]
            if command.code == CommandCode.WALK_ACK:
                walk_ack = True
            if walk_ack and command.code == CommandCode.STATE:
                assert command.args == store.state().device_state()
                finished.set()

    # BlueZ may abort and retry during connect. Only close an established session.
    session = GameSession(store, ids, {}, 4, publish, log)
    attached = False

    def disconnect(_: BleakClient) -> None:
        if attached:
            session.close()

    async with BleakClient(board, services=[MOCK_SERVICE], timeout=15, disconnected_callback=disconnect) as client:
        attached = True
        service = client.services.get_service(MOCK_SERVICE)
        if service is None:
            raise RuntimeError("모의 검사 GATT 서비스 불일치")
        event, walk, command = (service.get_characteristic(uid) for uid in (EVENT, WALK, COMMAND))
        if not (event and walk and command):
            raise RuntimeError("모의 검사 특성 누락")

        async def write(data: bytes) -> None:
            packet = parse_command(data)
            sent[packet.cmd_id] = packet
            await client.write_gatt_char(command, data, response=True)

        def ready() -> None:
            synced.set()
            print("모의 상찌 체력 50. " + ("산책을 선택하고 D5로 시작, 01:00 이후 D5로 종료하세요."
                                    if manual else "자동 산책 중에는 버튼을 누르지 마세요."))

        await client.start_notify(event, lambda _, data: session.receive_event(bytes(data)))
        await client.start_notify(walk, lambda _, data: session.receive_walk(bytes(data)))
        print("모의 서비스 연결 및 두 알림 구독 완료. 초기 상태 전송 중")
        runner = asyncio.create_task(session.run(write, ready))
        done = asyncio.create_task(finished.wait())
        try:
            await asyncio.wait({runner, done}, timeout=240 if manual else 100, return_when=asyncio.FIRST_COMPLETED)
            if not finished.is_set():
                raise ConnectionError("산책 완료 및 체력 동기화 응답을 확인하지 못했습니다.")
            with closing(sqlite3.connect(store.directory / "boodi.db")) as db:
                rows = db.execute("SELECT campus_minutes, hp_gain FROM walk_sessions").fetchall()
            assert started and len(rows) == 1 and walk_ack
            minutes, gain = rows[0]
            assert minutes >= 1 and gain == min(40, minutes) and store.state().energy == 50 + gain
            if not manual:
                assert minutes == 1 and sensor_count > 0
            print(f"실물 BLE 통과. WALK_ACK 및 STATE 확인, 상찌 체력 50 → {50+gain}, 온습도 {sensor_count}건")
            await asyncio.sleep(2)
        finally:
            done.cancel()
            session.close()
            await asyncio.wait_for(runner, 6)
            if client.is_connected:
                await client.stop_notify(walk)
                await client.stop_notify(event)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("검사에는 Python 기본 모드가 필요합니다.")
    if len(sys.argv) == 1:
        check_cases()
    elif sys.argv[1:] in (["--nano"], ["--manual"]):
        with TemporaryDirectory() as temp:
            asyncio.run(test_board(Path(temp), sys.argv[1] == "--manual"))
    else:
        sys.exit("mock_walk.py [--nano|--manual]")
