"""Arduino 장치에서 사용하는 BLE 바이너리 패킷."""

from struct import pack, unpack

ACTION = 1
STATE = 2
WALK_ACK = 3

FEED = 1
WALK = 2
STATUS = 3
SLEEP = 4
WAKE = 5
SELECT_BOOGI = 6
SELECT_NYANGI = 7
SELECT_SANGJJI = 8
CHARACTER_SELECTIONS = (SELECT_BOOGI, SELECT_NYANGI, SELECT_SANGJJI)

MAX_MINUTES = 65535
MAX_SESSION_ID = (1 << 64) - 1
PLACES_PER_FRAGMENT = 8


def valid_int(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def decode_command(packet):
    """읽을 수 있는 cmd_id 및 검증된 명령을 반환하고, 오류는 None으로 표시한다."""
    size = len(packet)
    if size < 4:
        return None, None
    command_id = unpack("<I", packet[:4])[0]
    if size < 5 or size > 20:
        return command_id, None
    code = packet[4]
    if code == ACTION and size == 8:
        animation, led, sound = packet[5:]
        if animation <= 7 and led <= 2 and sound <= 2:
            return command_id, (code, (animation, led, sound))
    elif code == STATE and size == 10:
        character, satiety, happiness, energy, sleeping = packet[5:]
        if 1 <= character <= 3 and max(satiety, happiness, energy) <= 100 and sleeping <= 1:
            return command_id, (code, (character, satiety, happiness, energy, sleeping))
    elif code == WALK_ACK and size == 13:
        session_id = unpack("<Q", packet[5:])[0]
        if session_id:
            return command_id, (code, (session_id,))
    return command_id, None


def encode_walk(session_id, minutes, places):
    """고정된 산책 요약에서 Notify 값 한 개씩 만든다."""
    count = max(1, (len(places) + PLACES_PER_FRAGMENT - 1) // PLACES_PER_FRAGMENT)
    for index in range(count):
        start = index * PLACES_PER_FRAGMENT
        header = pack("<QBBH", session_id, index, count, minutes)
        yield header + places[start:start + PLACES_PER_FRAGMENT]
