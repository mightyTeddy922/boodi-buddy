"""가상 검증용 BLE 문서 예시 패킷을 검증하고 변환한다."""

from dataclasses import dataclass
from enum import IntEnum
from struct import error as StructError
from struct import pack, unpack
from typing import Final

MAX_PACKET: Final[int] = 20
WALK_HEADER: Final[str] = "<QBBH"
PLACES_PER_FRAGMENT: Final[int] = 8


class EventCode(IntEnum):
    ENV = 1
    SHAKE = 2
    MENU_SELECT = 3
    EXEC_ACK = 4
    ACTION_STARTED = 5
    WALK_PROGRESS = 6
    PLAY_SHAKE = 7


class MenuId(IntEnum):
    FEED = 1
    WALK = 2
    STATUS = 3
    SLEEP = 4
    WAKE = 5
    SELECT_BOOGI = 6
    SELECT_NYANGI = 7
    SELECT_SANGJJI = 8


CHARACTER_MENU = {MenuId.SELECT_BOOGI: 1, MenuId.SELECT_NYANGI: 2, MenuId.SELECT_SANGJJI: 3}


class CommandCode(IntEnum):
    ACTION = 1
    STATE = 2
    WALK_ACK = 3
    WALK_START = 4
    WALK_FINISH = 5
    PLAY_WAIT = 6


@dataclass(frozen=True)
class Command:
    cmd_id: int
    code: CommandCode
    args: tuple[int, ...]


@dataclass(frozen=True)
class WalkFragment:
    session_id: int
    index: int
    count: int
    minutes: int
    places: tuple[int, ...]


COMMAND_FORMATS: Final[dict[CommandCode, str]] = {
    CommandCode.ACTION: "<BBB",
    CommandCode.PLAY_WAIT: "<",
    CommandCode.STATE: "<BBBBB",
    CommandCode.WALK_ACK: "<Q",
    CommandCode.WALK_START: "<",
    CommandCode.WALK_FINISH: "<Q",
}
COMMAND_LIMITS: Final[dict[CommandCode, tuple[tuple[int, int], ...]]] = {
    CommandCode.ACTION: ((0, 7), (0, 23), (0, 4)),
    CommandCode.PLAY_WAIT: (),
    CommandCode.STATE: ((1, 3), (0, 100), (0, 100), (0, 100), (0, 1)),
    CommandCode.WALK_ACK: ((1, 2**64 - 1),),
    CommandCode.WALK_START: (),
    CommandCode.WALK_FINISH: ((1, 2**64 - 1),),
}
EVENT_FORMATS: Final[dict[EventCode, str]] = {
    EventCode.ENV: "<hH",
    EventCode.SHAKE: "<",
    EventCode.MENU_SELECT: "<B",
    EventCode.EXEC_ACK: "<IB",
    EventCode.ACTION_STARTED: "<I",
    EventCode.PLAY_SHAKE: "<I",
    EventCode.WALK_PROGRESS: "<QIB",
}
EVENT_LIMITS: Final[dict[EventCode, tuple[tuple[int, int], ...]]] = {
    EventCode.ENV: ((-32768, 32767), (0, 1000)),
    EventCode.SHAKE: (),
    EventCode.MENU_SELECT: ((MenuId.FEED, MenuId.SELECT_SANGJJI),),
    EventCode.EXEC_ACK: ((0, 2**32 - 1), (0, 1)),
    EventCode.PLAY_SHAKE: ((0, 2**32 - 1),),
    EventCode.ACTION_STARTED: ((0, 2**32 - 1),),
    EventCode.WALK_PROGRESS: ((1, 2**64 - 1), (0, 65535 * 60 + 59), (0, 3)),
}


def validate_args(args: tuple[int, ...], limits: tuple[tuple[int, int], ...]) -> None:
    if len(args) != len(limits) or any(
        type(value) is not int or not low <= value <= high
        for value, (low, high) in zip(args, limits)
    ):
        raise ValueError("패킷 인자가 규격의 범위를 벗어났습니다.")


def encode_event(sequence: int, code: EventCode, args: tuple[int, ...]) -> bytes:
    validate_args(args, EVENT_LIMITS[code])
    return pack("<HB", sequence, code) + pack(EVENT_FORMATS[code], *args)


def parse_event(data: bytes) -> tuple[int, EventCode, tuple[int, ...]]:
    if not 3 <= len(data) <= MAX_PACKET:
        raise ValueError("이벤트 길이가 올바르지 않습니다.")
    sequence, raw_code = unpack("<HB", data[:3])
    code = EventCode(raw_code)
    try:
        args = unpack(EVENT_FORMATS[code], data[3:])
    except StructError as error:
        raise ValueError("이벤트 payload 길이가 올바르지 않습니다.") from error
    validate_args(args, EVENT_LIMITS[code])
    return sequence, code, args


def encode_command(command: Command) -> bytes:
    validate_args(command.args, COMMAND_LIMITS[command.code])
    return pack("<IB", command.cmd_id, command.code) + pack(
        COMMAND_FORMATS[command.code], *command.args
    )


def parse_command(data: bytes) -> Command:
    if not 5 <= len(data) <= MAX_PACKET:
        raise ValueError("명령 길이가 올바르지 않습니다.")
    cmd_id, raw_code = unpack("<IB", data[:5])
    code = CommandCode(raw_code)
    try:
        args = unpack(COMMAND_FORMATS[code], data[5:])
    except StructError as error:
        raise ValueError("명령 payload 길이가 올바르지 않습니다.") from error
    validate_args(args, COMMAND_LIMITS[code])
    return Command(cmd_id, code, args)


def encode_walk(session_id: int, minutes: int, places: tuple[int, ...]) -> tuple[bytes, ...]:
    validate_args((session_id, minutes), ((1, 2**64 - 1), (0, 65535)))
    validate_args(places, ((1, 255),) * len(places))
    if len(set(places)) != len(places):
        raise ValueError("방문 지점은 한 번만 포함할 수 있습니다.")
    chunks = tuple(places[index:index + PLACES_PER_FRAGMENT]
                   for index in range(0, len(places), PLACES_PER_FRAGMENT)) or ((),)
    return tuple(pack(WALK_HEADER, session_id, index, len(chunks), minutes) + bytes(chunk)
                 for index, chunk in enumerate(chunks))


def parse_walk(data: bytes) -> WalkFragment:
    if not 12 <= len(data) <= MAX_PACKET:
        raise ValueError("산책 패킷 길이가 올바르지 않습니다.")
    session_id, index, count, minutes = unpack(WALK_HEADER, data[:12])
    places = tuple(data[12:])
    if not session_id or not count or index >= count:
        raise ValueError("산책 식별자 또는 분할 번호가 올바르지 않습니다.")
    if (index < count - 1 and len(places) != PLACES_PER_FRAGMENT) or (not places and count != 1):
        raise ValueError("산책 분할의 지점 수가 올바르지 않습니다.")
    if 0 in places or len(set(places)) != len(places):
        raise ValueError("중복되거나 유효하지 않은 방문 지점이 있습니다.")
    return WalkFragment(session_id, index, count, minutes, places)


@dataclass(frozen=True)
class WalkSummary:
    session_id: int
    minutes: int
    places: tuple[int, ...]


class WalkAssembler:
    def __init__(self, place_codes: frozenset[int]) -> None:
        self.place_codes: frozenset[int] = place_codes
        self._fragments: dict[int, WalkFragment] = {}

    def clear(self) -> None:
        self._fragments.clear()

    def receive(self, data: bytes) -> WalkSummary | None:
        part = parse_walk(data)
        if not set(part.places) <= self.place_codes:
            raise ValueError("등록되지 않은 방문 지점입니다.")
        if self._fragments:
            first = next(iter(self._fragments.values()))
            if (part.session_id, part.count, part.minutes) != (
                first.session_id, first.count, first.minutes
            ):
                raise ValueError("산책 분할의 식별자 또는 요약이 충돌합니다.")
        previous = self._fragments.get(part.index)
        if previous is not None and previous != part:
            raise ValueError("같은 분할 번호에 다른 내용이 도착했습니다.")
        self._fragments[part.index] = part
        if len(self._fragments) != part.count:
            return None
        places = tuple(place for index in range(part.count)
                       for place in self._fragments[index].places)
        self._fragments.clear()
        if len(places) != len(set(places)):
            raise ValueError("산책 분할에 중복 방문 지점이 있습니다.")
        return WalkSummary(part.session_id, part.minutes, places)
