from ble_codec import Command, CommandCode, WalkAssembler, WalkSummary, encode_command


class VirtualJetson:
    def __init__(self, place_codes: frozenset[int] = frozenset()) -> None:
        self.last_summary: WalkSummary | None = None
        self.last_command: Command | None = None
        self._walk = WalkAssembler(place_codes)

    def disconnect(self) -> None:
        self._walk.clear()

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
        summary = self._walk.receive(data)
        if summary is None:
            return None
        if self.last_summary and self.last_summary.session_id == summary.session_id:
            if self.last_summary != summary:
                raise ValueError("이전에 받은 산책과 내용이 다릅니다.")
            return self.last_summary
        self.last_summary = summary
        return summary
