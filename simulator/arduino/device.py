from collections import OrderedDict
from dataclasses import dataclass
from enum import Enum
from secrets import randbits
from struct import unpack
from time import monotonic
from typing import Final

from ble_codec import CommandCode, EventCode, encode_event, encode_walk, parse_command

COMMAND_CACHE_SIZE: Final[int] = 128


class AckMode(str, Enum):
    SUCCESS = "success"
    FAILURE = "failure"
    LOST = "lost"


class GpsFix(str, Enum):
    CAMPUS = "campus"
    OUTSIDE = "outside"
    UNAVAILABLE = "unavailable"


class WalkMode(str, Enum):
    MANUAL = "manual"
    GPS = "gps"


@dataclass(frozen=True)
class Execution:
    packet: bytes | None
    duplicate: bool
    result: int | None


class VirtualArduino:
    def __init__(self, place_codes: frozenset[int] = frozenset()) -> None:
        self.connected: bool = False
        self.ack_mode: AckMode = AckMode.SUCCESS
        self.sequence: int = 0
        self.play_wait: tuple[int, float] | None = None
        self.action_runs: int = 0
        self.last_action: tuple[int, ...] | None = None
        self.state_args: tuple[int, ...] | None = None
        self.status_view_open: bool = False
        self.walk_id: int | None = None
        self.walk_mode: WalkMode | None = None
        self.walk_packets: tuple[bytes, ...] = ()
        self.gps_fix: GpsFix | None = None
        self.gps_seconds: int = 0
        self.gps_places: set[int] = set()
        self.last_acknowledged_walk: int | None = None
        self.place_codes = place_codes
        self._latest_cmd_id: int = -1
        self._results: OrderedDict[int, tuple[bytes, int]] = OrderedDict()

    def require_connection(self) -> None:
        if not self.connected:
            raise ValueError("가상 Arduino가 연결되어 있지 않습니다.")

    def notify(self, code: EventCode, args: tuple[int, ...]) -> bytes:
        self.require_connection()
        if code == EventCode.SHAKE and self.play_wait:
            cmd_id, deadline = self.play_wait
            self.play_wait = None
            if monotonic() < deadline:
                code, args = EventCode.PLAY_SHAKE, (cmd_id,)
        next_sequence = (self.sequence + 1) % 65536
        data = encode_event(next_sequence, code, args)
        self.sequence = next_sequence
        return data

    def start_walk(self, mode: WalkMode = WalkMode.MANUAL) -> int:
        if self.walk_id is not None:
            raise ValueError("기록 중이거나 WALK_ACK를 기다리는 산책이 있습니다.")
        session_id = randbits(64)
        while session_id == 0 or session_id == self.last_acknowledged_walk:
            session_id = randbits(64)
        self.walk_id = session_id
        self.walk_mode = mode
        self.gps_fix = None
        self.gps_seconds = 0
        self.gps_places.clear()
        return session_id

    def record_gps(self, fix: GpsFix, seconds: int, place: int | None) -> None:
        if self.walk_id is None or self.walk_packets:
            raise ValueError("기록 중인 산책이 없습니다.")
        if self.walk_mode != WalkMode.GPS:
            raise ValueError("GPS 산책에서만 샘플을 입력할 수 있습니다.")
        if not 1 <= seconds <= 65535 * 60 + 59:
            raise ValueError("GPS 경과 초가 범위를 벗어났습니다.")
        if place is not None and (fix != GpsFix.CAMPUS or place not in self.place_codes):
            raise ValueError("교내 위치에 등록된 방문 코드만 사용할 수 있습니다.")
        if fix == GpsFix.CAMPUS:
            if (self.gps_seconds + seconds) // 60 > 65535:
                raise ValueError("유효 시간이 산책 요약의 범위를 벗어났습니다.")
            self.gps_seconds += seconds
            if place is not None:
                self.gps_places.add(place)
        self.gps_fix = fix

    def finish_walk(self, minutes: int, places: tuple[int, ...]) -> tuple[bytes, ...]:
        if self.walk_id is None or self.walk_packets:
            raise ValueError("기록 중인 산책이 없습니다.")
        if not set(places) <= self.place_codes:
            raise ValueError("개발 환경에 등록된 방문 코드만 사용할 수 있습니다.")
        self.walk_packets = encode_walk(self.walk_id, minutes, places)
        return self.walk_packets if self.connected else ()

    def resend_walk(self) -> tuple[bytes, ...]:
        self.require_connection()
        if not self.walk_packets:
            raise ValueError("재전송할 산책이 없습니다.")
        return self.walk_packets

    def receive(self, packet: bytes) -> Execution:
        self.require_connection()
        if len(packet) < 4:
            return Execution(None, False, None)
        cmd_id = unpack("<I", packet[:4])[0]
        previous = self._results.get(cmd_id)
        if previous is not None:
            data, result = previous
            return self._ack(cmd_id, result if data == packet else 1, duplicate=True)
        if cmd_id <= self._latest_cmd_id:
            return self._ack(cmd_id, 1, duplicate=True)

        result = self._execute(packet)
        self._latest_cmd_id = cmd_id
        self._results[cmd_id] = (packet, result)
        if len(self._results) > COMMAND_CACHE_SIZE:
            self._results.popitem(last=False)
        return self._ack(cmd_id, result, duplicate=False)

    def _execute(self, packet: bytes) -> int:
        try:
            command = parse_command(packet)
        except ValueError:
            return 1
        if self.ack_mode == AckMode.FAILURE:
            return 1
        if command.code == CommandCode.PLAY_WAIT:
            if (self.walk_id is not None or not self.state_args or self.state_args[4] or self.status_view_open
                    or self.play_wait and monotonic() < self.play_wait[1]):
                return 1
            self.play_wait = (command.cmd_id, monotonic() + 5)
            return 0
        self.play_wait = None
        if command.code == CommandCode.ACTION:
            self.action_runs += 1
            self.last_action = command.args
        elif command.code == CommandCode.STATE:
            self.state_args = command.args
        elif command.code == CommandCode.WALK_START:
            if self.walk_id is not None or not self.state_args or self.state_args[4] or self.status_view_open:
                return 1
            self.start_walk(WalkMode.GPS)
        elif command.code == CommandCode.WALK_FINISH:
            if self.walk_packets or self.walk_id != command.args[0] or self.walk_mode != WalkMode.GPS:
                return 1
            self.finish_walk(self.gps_seconds // 60, tuple(sorted(self.gps_places)))
        elif command.code == CommandCode.WALK_ACK:
            session_id = command.args[0]
            if self.walk_packets and session_id == self.walk_id:
                self.walk_id = None
                self.walk_mode = None
                self.walk_packets = ()
                self.gps_fix = None
                self.gps_seconds = 0
                self.gps_places.clear()
                self.last_acknowledged_walk = session_id
            elif session_id != self.last_acknowledged_walk:
                return 1
        else:
            return 1
        return 0

    def _ack(self, cmd_id: int, result: int, *, duplicate: bool) -> Execution:
        if self.ack_mode == AckMode.LOST:
            return Execution(None, duplicate, result)
        return Execution(self.notify(EventCode.EXEC_ACK, (cmd_id, result)), duplicate, result)
