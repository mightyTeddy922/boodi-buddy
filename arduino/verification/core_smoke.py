"""보드 드라이버 없이 CPython과 MicroPython에서 실행하는 검증."""

from struct import pack, unpack

from device import Device, MAX_WALK_SECONDS
from protocol import ACTION, FEED, SLEEP, STATE, STATUS, WAKE, WALK, WALK_ACK


def assert_rejected(call, *args):
    try:
        call(*args)
    except ValueError:
        return
    raise AssertionError("ValueError가 필요합니다.")


def ack_result(packet, command_id):
    _, code, received_id, result = unpack("<HBIB", packet)
    assert code == 4 and received_id == command_id
    return result


def check_events_and_state():
    device = Device()
    assert device.base_animation() is None
    assert device.environment_event(240, 600) == b"\x01\x00\x01\xf0\x00\x58\x02"
    assert_rejected(device.environment_event, 240, 1001)
    assert device.shake_event() == b"\x02\x00\x02"
    device.sequence = 65535
    assert device.menu_event(STATUS) == b"\x00\x00\x03\x03"
    assert_rejected(device.menu_event, SLEEP)
    assert_rejected(device.menu_event, WAKE)
    for command_id, satiety, sleeping, expected_animation in ((1, 29, 0, 2), (2, 30, 0, 0), (3, 30, 1, 4)):
        args = (1, satiety, 50, 80, sleeping)
        state = pack("<IBBBBBB", command_id, STATE, *args)
        assert device.receive_command(state) is None
        assert device.pending_command == (command_id, STATE, args)
        assert ack_result(device.finish_command(command_id, True), command_id) == 0
        assert device.state == args
        assert device.base_animation() == expected_animation
        if sleeping:
            for menu in (FEED, WALK, STATUS, SLEEP):
                assert_rejected(device.menu_event, menu)
            assert device.menu_event(WAKE)[2:] == bytes((3, WAKE))
        else:
            assert_rejected(device.menu_event, WAKE)
            assert device.menu_event(SLEEP)[2:] == bytes((3, SLEEP))
    assert_rejected(device.start_walk, 42)
    failed_state = pack("<IBBBBBB", 4, STATE, 3, 100, 100, 100, 0)
    device.receive_command(failed_state)
    assert ack_result(device.finish_command(4, False), 4) == 1
    assert device.base_animation() == 4


def check_command_retries():
    device = Device()
    action = pack("<IBBBB", 17, ACTION, 3, 1, 1)
    assert device.receive_command(b"\x11\x00\x00") is None
    assert device.receive_command(action) is None
    assert device.pending_command == (17, ACTION, (3, 1, 1))
    assert device.receive_command(action) is None
    assert_rejected(device.finish_command, 16, True)
    assert ack_result(device.receive_command(action[:-1] + b"\x02"), 17) == 1
    assert ack_result(device.finish_command(17, True), 17) == 0
    assert ack_result(device.receive_command(action), 17) == 0
    assert device.pending_command is None
    malformed = (
        b"", b"\xff", b"\x01\x08\x00\x00", b"\x02\x01\x65\x03\x00\x00",
        b"\x01" * 17,
    )
    for command_id, payload in enumerate(malformed, 18):
        packet = pack("<I", command_id) + payload
        assert ack_result(device.receive_command(packet), command_id) == 1
        assert ack_result(device.receive_command(packet), command_id) == 1
        assert device.pending_command is None
    for command_id in range(23, 33):
        assert ack_result(device.receive_command(pack("<I", command_id)), command_id) == 1
    assert ack_result(device.receive_command(action), 17) == 1
    assert device.pending_command is None


def check_walk():
    device = Device(range(1, 10))
    session_id = 0xfedcba9876543210
    assert_rejected(device.start_walk, 0)
    state = pack("<IBBBBBB", 1, STATE, 1, 40, 50, 80, 0)
    device.receive_command(state)
    assert ack_result(device.finish_command(1, True), 1) == 0
    device.start_walk(session_id)
    assert device.base_animation() == 7
    assert_rejected(device.menu_event, SLEEP)
    assert_rejected(device.start_walk, 2)
    assert_rejected(device.record_gps, False, 90, 1)
    assert_rejected(device.record_gps, True, 60, 10)
    device.record_gps(False, 500)
    for place in range(9, 0, -1):
        device.record_gps(True, 10, place)
    device.record_gps(True, 40, 1)
    assert_rejected(device.record_gps, True, MAX_WALK_SECONDS)
    device.finish_walk()
    assert not device.walking and device.awaiting_walk_ack
    assert_rejected(device.menu_event, SLEEP)
    first, second = tuple(device.walk_fragments())
    assert len(first) == 20 and len(second) == 13
    assert unpack("<QBBH", first[:12]) == (session_id, 0, 2, 2)
    assert unpack("<QBBH", second[:12]) == (session_id, 1, 2, 2)
    assert first[12:] + second[12:] == bytes(range(1, 10))
    assert tuple(device.walk_fragments()) == (first, second)
    assert_rejected(device.start_walk, 2)
    early = pack("<IBQ", 2, WALK_ACK, 2)
    assert ack_result(device.receive_command(early), 2) == 1
    assert device.awaiting_walk_ack
    assert ack_result(device.receive_command(pack("<IBQ", 3, WALK_ACK, session_id)), 3) == 0
    assert not device.awaiting_walk_ack
    assert device.menu_event(SLEEP)[2:] == bytes((3, SLEEP))
    assert_rejected(device.start_walk, session_id)
    device.start_walk(2)
    assert ack_result(device.receive_command(pack("<IBQ", 4, WALK_ACK, session_id)), 4) == 0
    assert ack_result(device.receive_command(pack("<IBQ", 5, WALK_ACK, 2)), 5) == 1
    assert device.walking
    device.finish_walk()
    assert tuple(device.walk_fragments()) == (pack("<QBBH", 2, 0, 1, 0),)


def run():
    check_events_and_state()
    check_command_retries()
    check_walk()
    print("Arduino core smoke checks passed (events/state, command retries, walk)")


if __name__ == "__main__":
    run()
