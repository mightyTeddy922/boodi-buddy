from dataclasses import dataclass

from ble_codec import Command, CommandCode, WalkFragment, encode_command, parse_walk


@dataclass(frozen=True)
class WalkSummary:
    session_id: int
    minutes: int
    places: tuple[int, ...]


class VirtualJetson:
    def __init__(self, place_codes: frozenset[int] = frozenset()) -> None:
        self.place_codes = place_codes
        self.last_summary: WalkSummary | None = None
        self.last_command: Command | None = None
        self._fragments: dict[int, WalkFragment] = {}

    def disconnect(self) -> None:
        self._fragments.clear()

    def command(self, code: CommandCode, args: tuple[int, ...]) -> bytes:
        cmd_id = 1 if self.last_command is None else self.last_command.cmd_id + 1
        command = Command(cmd_id, code, args)
        packet = encode_command(command)
        self.last_command = command
        return packet

    def resend_command(self) -> bytes:
        if self.last_command is None:
            raise ValueError("재시도할 명령이 없습니다.")
        return encode_command(self.last_command)

    def receive_walk(self, data: bytes) -> WalkSummary | None:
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
        summary = WalkSummary(part.session_id, part.minutes, places)
        if self.last_summary and self.last_summary.session_id == summary.session_id:
            if self.last_summary != summary:
                raise ValueError("이전에 받은 산책과 내용이 다릅니다.")
            return self.last_summary
        self.last_summary = summary
        return summary
