"""게임기 입력, 상태 표시, 출력 실행 및 BLE 전송을 한 루프에서 처리한다."""

from protocol import ACTION, CHARACTER_SELECTIONS, FEED, SLEEP, STATE, STATUS, WAKE, WALK

END_WALK = "end_walk"
BACK = "back"
SHOW_CHARACTERS = "show_characters"
CHARACTER_WAIT = "character_wait"


class Firmware:
    """보드 설정에서 공급한 장치 구현으로 게임기를 구동한다."""

    def __init__(self, device, link, inputs, display, actions, gps, next_session,
                 ticks_diff, walk_retry_ms, character_timeout_ms):
        if any(type(interval) is not int or interval <= 0
               for interval in (walk_retry_ms, character_timeout_ms)):
            raise ValueError("산책 재전송과 캐릭터 전환 확인 간격을 설정하세요.")
        self.device = device
        self.link = link
        self.inputs = inputs
        self.display = display
        self.actions = actions
        self.gps = gps
        self.next_session = next_session
        self.ticks_diff = ticks_diff
        self.walk_retry_ms = walk_retry_ms
        self.character_timeout_ms = character_timeout_ms
        self._connection = None
        self._state_connection = None
        self._character_menu = False
        self._character_request = None
        self._character_refresh_on = None
        self._action = None
        self._walk_packets = None
        self._last_walk_send = None
        self._status_screen = False
        self._options = ()
        self._selection = 0
        self._view = None

    def _menu(self):
        state = self.device.state
        if self._character_request is not None:
            return (CHARACTER_WAIT,)
        if self._character_menu:
            return CHARACTER_SELECTIONS + (BACK,)
        if self.device.walking:
            return (END_WALK,)
        if self._status_screen:
            return (BACK,)
        if state is not None and state[4]:
            return (WAKE,)
        if self.device.awaiting_walk_ack:
            return (FEED, STATUS)
        if state is None:
            return (WALK, STATUS)
        menus = (FEED, WALK, STATUS, SLEEP)
        if self._connection is not None and self._connection == self._state_connection:
            return (SHOW_CHARACTERS,) + menus
        return menus

    def _send_menu(self, option):
        if self._connection is not None:
            return self.link.send_event(self._connection, self.device.menu_event(option))
        return False

    def _select(self, option, now):
        if option == BACK:
            self._status_screen = False
            self._character_menu = False
        elif option == SHOW_CHARACTERS:
            self._character_menu = True
        elif option in CHARACTER_SELECTIONS:
            if self._send_menu(option):
                self._character_menu = False
                character = CHARACTER_SELECTIONS.index(option) + 1
                self._character_request = (character, self._connection, now)
                self._character_refresh_on = None
        elif option == CHARACTER_WAIT:
            return
        elif option == STATUS:
            self._status_screen = True
            self._send_menu(option)
        elif option == WALK:
            self.gps.begin()
            self.device.start_walk(self.next_session())
            self._send_menu(option)
        elif option == END_WALK:
            self.device.finish_walk()
            self._last_walk_send = None
        else:
            self._send_menu(option)

    def _send_ack(self, connection, acknowledgement):
        if connection is not None and connection == self.link.session:
            self.link.send_event(connection, acknowledgement)

    def _complete(self, connection, command_id, success):
        acknowledgement = self.device.finish_command(command_id, success)
        self._send_ack(connection, acknowledgement)

    def _receive(self, now):
        packet = self.link.read_command(self._connection)
        if packet is None:
            return
        before = self.device.pending_command
        acknowledgement = self.device.receive_command(packet)
        if acknowledgement is not None:
            self._send_ack(self._connection, acknowledgement)
            return
        pending = self.device.pending_command
        if pending is None or before is not None:
            return
        command_id, code, args = pending
        try:
            if code == STATE:
                self.display.apply_state(args)
                self._view = None
            elif code == ACTION:
                self.actions.start(args, now)
                self._action = (self._connection, command_id)
                return
        except (OSError, ValueError):
            self._complete(self._connection, command_id, False)
            return
        self._complete(self._connection, command_id, True)
        if code == STATE:
            self._state_connection = self._connection
            if args[4]:
                self._character_menu = False
            if self._character_request is not None:
                target, requested_on, _ = self._character_request
                if (args[0] == target or self._connection != requested_on or
                        self._character_refresh_on == self._connection):
                    self._character_request = None
                    self._character_refresh_on = None

    def _recover_character_request(self, now):
        if self._character_request is None:
            return
        target, requested_on, started = self._character_request
        if (started is not None and self._connection == requested_on and
                self.ticks_diff(now, started) >= self.character_timeout_ms):
            if not getattr(self.link, "can_disconnect", True):
                if self._send_menu(STATUS):
                    self._character_refresh_on = requested_on
                self._character_request = (target, requested_on, now)
                return
            try:
                disconnected = self.link.disconnect(requested_on)
            except OSError:
                disconnected = False
            self._character_request = (target, requested_on, None if disconnected else now)

    def _poll_action(self, now):
        if self._action is None:
            return
        try:
            finished = self.actions.poll(now)
        except (OSError, ValueError):
            finished = False
        if finished is not None:
            connection, command_id = self._action
            self._action = None
            self._view = None
            self._complete(connection, command_id, finished is True)

    def _send_walk(self, now):
        if not self.device.awaiting_walk_ack or not self.link.walk_ready(self._connection):
            self._walk_packets = None
            return
        if self._walk_packets is None:
            if self._last_walk_send is not None and (
                self.ticks_diff(now, self._last_walk_send) < self.walk_retry_ms
            ):
                return
            self._walk_packets = self.device.walk_fragments()
        packet = next(self._walk_packets, None)
        if packet is None or not self.link.send_walk(self._connection, packet):
            self._walk_packets = None
            self._last_walk_send = now

    def step(self, now):
        """전송 및 주변 장치 처리 한 회. 오래 걸리는 출력은 이후 호출에서 완료한다."""
        connection = self.link.session
        if connection != self._connection:
            self._connection = connection
            self._state_connection = None
            self._character_menu = False
            self._walk_packets = None
            self._last_walk_send = None
        self._poll_action(now)
        if connection is not None:
            if self._action is None or self._action[0] == connection:
                self._receive(now)
            self._send_walk(now)
            self._recover_character_request(now)
        if self.device.walking:
            self.gps.poll(now, self.device.record_position)
        else:
            self.gps.idle()
        direction, confirm, environment, shaken = self.inputs.poll(now)
        if connection is not None:
            if environment is not None:
                self.link.send_event(connection, self.device.environment_event(*environment))
            if shaken:
                self.link.send_event(connection, self.device.shake_event())
        options = self._menu()
        if options != self._options:
            self._options, self._selection = options, 0
        self._selection = (self._selection + direction) % len(options)
        if confirm:
            self._select(options[self._selection], now)
            options = self._menu()
            if options != self._options:
                self._options, self._selection = options, 0
        animation = self.device.base_animation() if self._action is None else None
        view = (self.device.state, animation, options, self._selection, self._status_screen,
                connection is not None, self.device.awaiting_walk_ack)
        if view != self._view:
            self.display.render(*view)
            self._view = view
        self.display.tick(now)
