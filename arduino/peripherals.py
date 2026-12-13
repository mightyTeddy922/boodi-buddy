"""보드 API와 실측값을 주입받는 게임기 입력 및 출력 처리."""

from protocol import valid_int


class Inputs:
    """조이스틱 중앙 복귀, 택트 디바운싱, 온습도 및 흔들림 채집."""

    def __init__(self, axis, button, dht, acceleration, ticks_diff, axis_low, axis_high,
                 debounce_ms, dht_ms, imu_ms, shake_threshold, shake_refractory_ms):
        if axis_low >= axis_high or shake_threshold <= 0 or min(
            debounce_ms, dht_ms, imu_ms, shake_refractory_ms
        ) <= 0:
            raise ValueError("입력 보정 설정을 확인하세요.")
        self.axis, self.button, self.dht, self.acceleration = axis, button, dht, acceleration
        self.ticks_diff = ticks_diff
        self.axis_low, self.axis_high = axis_low, axis_high
        self.debounce_ms, self.dht_ms, self.imu_ms = debounce_ms, dht_ms, imu_ms
        self.shake_threshold, self.shake_refractory_ms = shake_threshold, shake_refractory_ms
        self._axis_latched = False
        self._switch_candidate = False
        self._switch_since = None
        self._switch_pressed = False
        self._last_environment = None
        self._last_imu = None
        self._last_shake = None
        self._acceleration = None

    def poll(self, now):
        axis = self.axis()
        direction = 0
        if self.axis_low <= axis <= self.axis_high:
            self._axis_latched = False
        elif not self._axis_latched:
            direction = -1 if axis < self.axis_low else 1
            self._axis_latched = True
        pressed = self.button()
        confirm = False
        if pressed != self._switch_candidate:
            self._switch_candidate, self._switch_since = pressed, now
        elif pressed != self._switch_pressed and self.ticks_diff(now, self._switch_since) >= self.debounce_ms:
            self._switch_pressed = pressed
            confirm = pressed
        return direction, confirm, self._environment(now), self._shake(now)

    def _environment(self, now):
        if self._last_environment is not None and self.ticks_diff(now, self._last_environment) < self.dht_ms:
            return None
        self._last_environment = now
        try:
            reading = self.dht()
        except (OSError, ValueError):
            return None
        if reading is None:
            return None
        temperature, humidity = reading
        if valid_int(temperature, -32768, 32767) and valid_int(humidity, 0, 1000):
            return temperature, humidity
        return None

    def _shake(self, now):
        if self._last_imu is not None and self.ticks_diff(now, self._last_imu) < self.imu_ms:
            return False
        self._last_imu = now
        try:
            sample = self.acceleration()
        except (OSError, ValueError):
            sample = None
        if sample is not None and len(sample) != 3:
            sample = None
        previous, self._acceleration = self._acceleration, sample
        if previous is None or sample is None:
            return False
        if self._last_shake is not None and self.ticks_diff(now, self._last_shake) < self.shake_refractory_ms:
            return False
        delta_squared = sum((old - new) ** 2 for old, new in zip(previous, sample))
        if not delta_squared >= self.shake_threshold ** 2:
            return False
        self._last_shake = now
        return True


class Actions:
    """TFT 애니메이션과 효과음을 함께 진행하고 둘 다 끝나면 성공을 반환한다."""

    def __init__(self, animation, led, tone, ticks_diff, sounds):
        self.animation, self.led, self.tone = animation, led, tone
        self.ticks_diff = ticks_diff
        self.sounds = {0: (), 1: tuple(sounds[1]), 2: tuple(sounds[2])}
        for sound in (1, 2):
            if not self.sounds[sound] or any(
                type(hz) is not int or hz < 0 or type(ms) is not int or ms <= 0
                for hz, ms in self.sounds[sound]
            ):
                raise ValueError("효과음 주파수와 지속 시간을 설정하세요.")
        self._notes = iter(())
        self._note_at = 0
        self._duration = 0
        self._visual_done = False

    def start(self, args, now):
        animation_id, led_id, sound_id = args
        try:
            self.animation.start(animation_id, now)
            self.led(led_id)
            self._visual_done = False
            self._notes = iter(self.sounds[sound_id])
            self._advance_sound(now)
        except (OSError, ValueError):
            self._stop()
            raise

    def _advance_sound(self, now):
        hz, self._duration = next(self._notes, (0, 0))
        self._note_at = now
        self.tone(hz)

    def _stop(self):
        try:
            self.tone(0)
        finally:
            self.led(0)

    def poll(self, now):
        try:
            if self._duration and self.ticks_diff(now, self._note_at) >= self._duration:
                self._advance_sound(now)
            if not self._visual_done:
                result = self.animation.poll(now)
                if result is False:
                    self._stop()
                    return False
                self._visual_done = result is True
            return True if self._visual_done and not self._duration else None
        except (OSError, ValueError):
            self._stop()
            raise
