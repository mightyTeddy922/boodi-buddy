"""가상 장치로 부팅 루프의 입력, 출력, ACK 및 산책 복구를 검증한다."""

from struct import pack, unpack

from device import Device
from firmware import BACK, CHARACTER_WAIT, END_WALK, SHOW_CHARACTERS, Firmware
from main import run
from peripherals import Actions, Inputs
from protocol import ACTION, CHARACTER_SELECTIONS, SELECT_NYANGI, STATE, STATUS, WALK_ACK


def diff(now, before):
    return now - before


class Link:
    def __init__(self):
        self.session = None
        self.subscribed = False
        self.commands = []
        self.events = []
        self.walk = []

    def read_command(self, session):
        assert session is not None and session == self.session
        if self.commands:
            return self.commands.pop(0)
        return None

    def send_event(self, session, packet):
        assert session is not None and session == self.session
        self.events.append(packet)
        return True

    def walk_ready(self, session):
        return session is not None and session == self.session and self.subscribed

    def send_walk(self, session, packet):
        assert self.walk_ready(session)
        self.walk.append(packet)
        return True

    def disconnect(self, session):
        assert session is not None and session == self.session
        self.session = None
        return True


class Display:
    def __init__(self):
        self.state = None
        self.view = None
        self.fail = False

    def render(self, *view):
        self.view = view

    def tick(self, now):
        pass

    def apply_state(self, state):
        if self.fail:
            raise OSError("display")
        self.state = state


class Animation:
    def __init__(self):
        self.active = []
        self.done = False

    def start(self, animation_id, now):
        self.active.append(animation_id)
        self.done = False

    def poll(self, now):
        return True if self.done else None


class GPS:
    def __init__(self):
        self.started = False
        self.recorded = False

    def begin(self):
        self.started = True

    def idle(self):
        pass

    def poll(self, now, record):
        assert self.started
        if not self.recorded:
            record(True, 125000, (1,))
            self.recorded = True


class Controls:
    result = (0, False, None, False)

    def poll(self, now):
        result = self.result
        self.result = (0, False, None, False)
        return result


def make_firmware():
    device, link, inputs, display = Device((1,)), Link(), Controls(), Display()
    animation, led, tone = Animation(), [], []
    actions = Actions(animation, led.append, tone.append, diff, {1: [(1700, 60)], 2: [(2500, 20)]})
    game = Firmware(device, link, inputs, display, actions, GPS(), lambda: 77, diff, 1000, 500)
    return game, animation, led, tone


def ack(packet):
    seq, event, command_id, result = unpack("<HBIB", packet)
    assert seq and event == 4
    return command_id, result


def check_outputs():
    game, animation, led, tone = make_firmware()
    link = game.link
    link.session = 1
    state = pack("<IBBBBBB", 1, STATE, 1, 29, 50, 50, 0)
    link.commands.append(state)
    game.step(0)
    assert game.display.state == (1, 29, 50, 50, 0)
    assert game.display.view[1] == 2 and ack(link.events[-1]) == (1, 0)
    action = pack("<IBBBB", 2, ACTION, 3, 1, 1)
    link.commands.extend((action, action))
    game.step(1)
    game.step(2)
    assert animation.active == [3] and led == [1] and tone == [1700]
    assert ack(link.events[-1]) == (1, 0)
    animation.done = True
    game.step(60)
    assert ack(link.events[-1]) == (1, 0)
    game.step(61)
    assert tone == [1700, 0] and ack(link.events[-1]) == (2, 0)
    game.display.fail = True
    link.commands.append(pack("<IBBBBBB", 3, STATE, 2, 40, 50, 50, 0))
    game.step(62)
    assert ack(link.events[-1]) == (3, 1) and game.display.view[0][0] == 1
    link.commands.append(pack("<IBBBB", 4, ACTION, 6, 0, 0))
    game.step(63)
    assert animation.active == [3, 6]
    link.session = 2
    game.display.fail = False
    link.commands.append(pack("<IBBBBBB", 5, STATE, 1, 30, 50, 50, 0))
    game.step(64)
    assert len(link.commands) == 1
    animation.done = True
    game.step(65)
    assert game.display.view[1] == 0
    assert [ack(value) for value in link.events] == [(1, 0), (2, 0), (3, 1), (5, 0)]


def check_walk():
    game, _, _, _ = make_firmware()
    link = game.link
    game.inputs.result = (1, True, None, False)
    game.step(0)
    assert game.display.view[2] == (BACK,)
    game.inputs.result = (0, True, None, False)
    game.step(1)
    game.inputs.result = (0, True, None, False)
    game.step(2)
    assert game.display.view[2] == (END_WALK,)
    game.inputs.result = (0, True, None, False)
    game.step(3)
    assert game.device.awaiting_walk_ack
    link.session = 1
    game.step(4)
    assert not link.walk
    link.subscribed = True
    expected = pack("<QBBHB", 77, 0, 1, 2, 1)
    game.step(5)
    game.step(6)
    game.step(1005)
    assert link.walk == [expected]
    game.step(1006)
    assert link.walk == [expected, expected]
    link.session = None
    game.step(1007)
    link.session = 2
    game.step(1008)
    assert link.walk == [expected] * 3
    link.commands.append(pack("<IBQ", 1, WALK_ACK, 77))
    game.step(1009)
    assert not game.device.awaiting_walk_ack and ack(link.events[-1]) == (1, 0)


def check_input_filters():
    board = {"axis": 5, "button": False, "env": (240, 550), "imu": (0, 0, 1)}
    inputs = Inputs(lambda: board["axis"], lambda: board["button"], lambda: board["env"],
                    lambda: board["imu"], diff, 3, 7, 5, 10, 2, 1, 8)
    assert inputs.poll(0) == (0, False, (240, 550), False)
    board.update(axis=8, button=True, imu=(1, 0, 0))
    assert inputs.poll(2) == (1, False, None, True)
    assert inputs.poll(3) == (0, False, None, False)
    board.update(axis=5, button=False)
    assert not inputs.poll(4)[1]
    board.update(axis=2, button=True, env=(240, 1500))
    assert inputs.poll(5)[0] == -1
    assert inputs.poll(10) == (0, True, None, False)
    assert not inputs.poll(11)[1]


def check_character_selection(can_disconnect):
    game, _, _, _ = make_firmware()
    link = game.link
    link.can_disconnect = can_disconnect
    awake = (1, 39, 50, 50, 0)
    link.session = 1
    link.commands.append(pack("<IBBBBBB", 1, STATE, *awake))
    game.step(0)
    assert game.display.view[2][0] == SHOW_CHARACTERS
    game.inputs.result = (0, True, None, False)
    game.step(1)
    assert game.display.view[2] == CHARACTER_SELECTIONS + (BACK,)
    game.inputs.result = (1, True, None, False)
    game.step(2)
    assert link.events[-1][2:] == bytes((3, SELECT_NYANGI))
    assert game.display.state == awake and game.display.view[2] == (CHARACTER_WAIT,)
    link.commands.append(pack("<IBBBBBB", 2, STATE, *awake))
    game.step(3)
    assert game.display.view[2] == (CHARACTER_WAIT,)
    game.step(502)
    assert game.display.state == awake
    if can_disconnect:
        assert link.session is None
        link.session = 2
        settled = (2, 25, 50, 65, 0)
    else:
        assert link.session == 1
        assert link.events[-1][2:] == bytes((3, STATUS))
        settled = awake
    link.commands.append(pack("<IBBBBBB", 3, STATE, *settled))
    game.step(503)
    assert game.display.state == settled and game.display.view[2][0] == SHOW_CHARACTERS


def check_boot_loop():
    game, _, _, _ = make_firmware()
    now = iter((1, 2))
    intervals = []
    try:
        run(game, 5, lambda: next(now), intervals.append)
    except StopIteration:
        assert intervals == [5, 5] and game.display.view[0] is None
    else:
        raise AssertionError("모의 부팅 루프를 종료해야 합니다.")


if __name__ == "__main__":
    check_outputs()
    check_walk()
    check_input_filters()
    check_character_selection(True)
    check_character_selection(False)
    check_boot_loop()
    print("Arduino firmware checks passed (output ACK, offline walk recovery, input filters)")
