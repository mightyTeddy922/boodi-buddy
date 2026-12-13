"""전송과 보드 드라이버에 독립적인 게임기 상태 및 실행 ACK."""

from struct import pack

from protocol import (
    ACTION,
    CHARACTER_SELECTIONS,
    FEED,
    MAX_MINUTES,
    MAX_SESSION_ID,
    SLEEP,
    STATE,
    STATUS,
    WAKE,
    SELECT_SANGJJI,
    WALK,
    WALK_ACK,
    decode_command,
    encode_walk,
    valid_int,
)

RECENT_COMMANDS = 8
MAX_WALK_SECONDS = MAX_MINUTES * 60 + 59


class Device:
    """인증·구독 확인은 전송 계층, 명령 결과 판정은 실제 출력 계층이 맡는다."""

    def __init__(self, place_codes=()):
        self.place_codes = frozenset(place_codes)
        if any(not valid_int(code, 1, 255) for code in self.place_codes):
            raise ValueError("방문 코드는 1~255의 정수여야 합니다.")
        self.state = None
        self.sequence = 0
        self._latest_id = -1
        self._recent = []
        self._pending = None
        self._walk_id = None
        self._walk_ms = 0
        self._walk_places = set()
        self._walk_summary = None
        self._last_walk_ack = None

    @property
    def walking(self):
        return self._walk_id is not None and self._walk_summary is None

    @property
    def awaiting_walk_ack(self):
        return self._walk_summary is not None

    def base_animation(self):
        """마지막 STATE를 기준으로 기본 동작 번호를 반환한다."""
        if self.state is not None and self.state[4]:
            return 4
        if self.walking:
            return 7
        if self.state is None:
            return None
        return 2 if self.state[1] < 40 else 0

    def _event(self, event_type, payload=b""):
        self.sequence = (self.sequence + 1) & 0xffff
        return pack("<HB", self.sequence, event_type) + payload

    def environment_event(self, temperature_x10, humidity_x10):
        if not valid_int(temperature_x10, -32768, 32767) or not valid_int(humidity_x10, 0, 1000):
            raise ValueError("온습도 값이 패킷 범위를 벗어났습니다.")
        return self._event(1, pack("<hH", temperature_x10, humidity_x10))

    def shake_event(self):
        return self._event(2)

    def menu_event(self, menu_id):
        if not valid_int(menu_id, FEED, SELECT_SANGJJI):
            raise ValueError("정의되지 않은 BLE 메뉴입니다.")
        if self.state is not None and self.state[4] and menu_id != WAKE:
            raise ValueError("수면 중에는 깨우기만 선택할 수 있습니다.")
        if menu_id == WAKE and (self.state is None or not self.state[4]):
            raise ValueError("수면 상태에서 깨우기를 선택하세요.")
        if menu_id == SLEEP and (self.state is None or self._walk_id is not None):
            raise ValueError("상태 동기화와 산책 정산을 마친 뒤 재우기를 선택하세요.")
        if menu_id in CHARACTER_SELECTIONS and (self.state is None or self._walk_id is not None):
            raise ValueError("상태 동기화와 산책 정산을 마친 뒤 캐릭터를 선택하세요.")
        return self._event(3, bytes((menu_id,)))

    def _execution_ack(self, command_id, result):
        return self._event(4, pack("<IB", command_id, result))

    def start_walk(self, session_id):
        """보드에서 생성한 0이 아닌 식별자로 로컬 산책을 시작한다."""
        if self._walk_id is not None:
            raise ValueError("기록 중이거나 정산 대기 중인 산책이 있습니다.")
        if self.state is not None and self.state[4]:
            raise ValueError("수면 중에는 산책을 시작할 수 없습니다.")
        if not valid_int(session_id, 1, MAX_SESSION_ID) or session_id == self._last_walk_ack:
            raise ValueError("새 산책 식별자가 필요합니다.")
        self._walk_id = session_id

    def record_gps(self, campus_valid, elapsed_seconds, place=None):
        """GPS 계층에서 교내 판정을 마친 경과 시간과 방문 코드만 받는다."""
        if not valid_int(elapsed_seconds, 1, MAX_WALK_SECONDS):
            raise ValueError("GPS 샘플이 올바르지 않습니다.")
        self.record_position(campus_valid, elapsed_seconds * 1000, () if place is None else (place,))

    def record_position(self, campus_valid, elapsed_ms, places):
        """유효 시간과 방문 지점을 누적한다. 첫 fix는 방문만 기록할 수 있다."""
        if not self.walking:
            raise ValueError("기록 중인 산책이 없습니다.")
        maximum_ms = MAX_WALK_SECONDS * 1000 + 999
        if type(campus_valid) is not bool or not valid_int(elapsed_ms, 0, maximum_ms):
            raise ValueError("GPS 샘플이 올바르지 않습니다.")
        places = tuple(places)
        if any(
            not campus_valid or not valid_int(place, 1, 255) or place not in self.place_codes
            for place in places
        ):
            raise ValueError("유효한 교내 위치에 등록된 방문 코드만 사용할 수 있습니다.")
        if campus_valid:
            total_ms = self._walk_ms + elapsed_ms
            if total_ms > maximum_ms:
                raise ValueError("유효 시간이 산책 요약의 범위를 벗어났습니다.")
            self._walk_ms = total_ms
            self._walk_places.update(places)

    def finish_walk(self):
        if not self.walking:
            raise ValueError("기록 중인 산책이 없습니다.")
        places = bytes(sorted(self._walk_places))
        self._walk_summary = (self._walk_id, self._walk_ms // 60000, places)

    def walk_fragments(self):
        if self._walk_summary is None:
            return iter(())
        return encode_walk(*self._walk_summary)

    def _receive_walk_ack(self, session_id):
        if session_id == self._last_walk_ack:
            return True
        if not self.awaiting_walk_ack or session_id != self._walk_id:
            return False
        self._last_walk_ack = session_id
        self._walk_id = None
        self._walk_ms = 0
        self._walk_places.clear()
        self._walk_summary = None
        return True

    @property
    def pending_command(self):
        """실행 대기 중인 명령의 (식별자, 코드, 인자)를 반환한다."""
        if self._pending is None:
            return None
        command_id, _, (code, args) = self._pending
        return command_id, code, args

    def receive_command(self, packet):
        """인증된 전송 계층이 전달한 Write를 확인한다. 즉시 ACK할 때만 값을 반환한다."""
        command_id, command = decode_command(packet)
        if command_id is None:
            return None
        for previous_id, previous_packet, result in self._recent:
            if command_id == previous_id:
                return self._execution_ack(command_id, result if previous_packet == packet else 1)
        if self._pending is not None:
            pending_id, pending_packet, _ = self._pending
            if command_id == pending_id and packet != pending_packet:
                return self._execution_ack(command_id, 1)
            # Central은 한 번에 하나만 전송한다. 실행 중에는 새 작업을 받지 않는다.
            return None
        if command_id <= self._latest_id:
            return self._execution_ack(command_id, 1)
        self._latest_id = command_id
        # 길이 제한을 넘긴 값은 저장하지 않는다. 동일 ID에는 실패만 반환한다.
        retained_packet = bytes(packet) if len(packet) <= 20 else None
        if command is None:
            return self._complete(command_id, retained_packet, False)
        code, args = command
        if code == WALK_ACK:
            return self._complete(command_id, retained_packet, self._receive_walk_ack(args[0]))
        self._pending = (command_id, retained_packet, command)
        return None

    def finish_command(self, command_id, success):
        """실제 ACTION 출력 또는 STATE 표시 결과를 반영하고 실행 ACK를 만든다."""
        if self._pending is None or command_id != self._pending[0] or type(success) is not bool:
            raise ValueError("실행 대기 중인 명령과 실제 성공 여부가 필요합니다.")
        _, packet, (code, args) = self._pending
        if success and code == STATE:
            self.state = args
        self._pending = None
        return self._complete(command_id, packet, success)

    def _complete(self, command_id, packet, success):
        result = 0 if success else 1
        self._recent.append((command_id, packet, result))
        if len(self._recent) > RECENT_COMMANDS:
            self._recent.pop(0)
        return self._execution_ack(command_id, result)
