"""GY-NEO6MV2 UART에서 NMEA RMC 위치를 읽는다."""

# NMEA 최대 82바이트 중 마지막 LF를 제외한 길이.
MAX_LINE = 81
READ_SIZE = 128
DAY_MS = 86400000


def _coordinate(value, hemisphere, limit, positive, negative):
    if hemisphere not in (positive, negative):
        return None
    parts = value.split(b".")
    whole = parts[0]
    fraction = parts[1] if len(parts) == 2 else b""
    width = 4 if limit == 90 else 5
    if len(whole) != width or not whole.isdigit():
        return None
    if len(parts) != 2 or not fraction.isdigit():
        return None
    degrees = int(whole[:-2])
    minutes = int(whole[-2:])
    if degrees > limit or minutes >= 60:
        return None
    if degrees == limit and (minutes or fraction.strip(b"0")):
        return None
    minutes_scaled = minutes * 1000000 + int((fraction + b"000000")[:6])
    scaled = degrees * 1000000 + (minutes_scaled + 30) // 60
    return -scaled if hemisphere == negative else scaled


def _utc_ms(value):
    parts = value.split(b".")
    whole = parts[0]
    if len(whole) != 6 or not whole.isdigit() or len(parts) > 2:
        return None
    fraction = parts[1] if len(parts) == 2 else b"0"
    hours, minutes, seconds = int(whole[:2]), int(whole[2:4]), int(whole[4:])
    if hours >= 24 or minutes >= 60 or seconds >= 60 or not fraction.isdigit():
        return None
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + int((fraction + b"000")[:3])


def _read_rmc(line, report_fix, timed):
    if line.endswith(b"\r"):
        line = line[:-1]
    if len(line) > MAX_LINE - 1 or line[:7] not in (b"$GPRMC,", b"$GNRMC,"):
        return
    if len(line) < 11 or line[-3] != 42:
        return
    raw_checksum = line[-2:]
    if any(character not in b"0123456789ABCDEFabcdef" for character in raw_checksum):
        return
    body = line[1:-3]
    checksum = 0
    for character in body:
        if not 32 <= character <= 126:
            return
        checksum ^= character
    if checksum != int(raw_checksum, 16):
        return
    fields = body.split(b",")
    if len(fields) < 12 or fields[2] not in (b"A", b"V"):
        return
    if fields[2] == b"V" or (len(fields) > 12 and fields[12] not in (b"A", b"D")):
        position = None
    else:
        latitude = _coordinate(fields[3], fields[4], 90, b"N", b"S")
        longitude = _coordinate(fields[5], fields[6], 180, b"E", b"W")
        position = None if latitude is None or longitude is None else (latitude, longitude)
    if timed:
        report_fix(position, _utc_ms(fields[1]))
    else:
        report_fix(position)


class GPSReceiver:
    """시간 제한을 설정한 UART에서 한 번에 최대 128바이트를 처리한다."""

    def __init__(self, uart):
        self._uart = uart
        self._read_buffer = bytearray(READ_SIZE)
        self._line = bytearray(MAX_LINE)
        self._length = 0

    def reset_sentence(self):
        self._length = 0

    def poll(self, report_fix, timed=False):
        """새 RMC의 좌표(백만분의 1도) 또는 None을 전달하고 수신 바이트 수를 반환한다."""
        available = min(self._uart.any(), READ_SIZE)
        if not available:
            return 0
        count = self._uart.readinto(self._read_buffer, available) or 0
        for index in range(count):
            character = self._read_buffer[index]
            if character == 36:  # '$'
                self._line[0] = character
                self._length = 1
            elif self._length:
                if character == 10:  # LF
                    line = bytes(self._line[:self._length])
                    self._length = 0
                    _read_rmc(line, report_fix, timed)
                elif self._length == MAX_LINE:
                    self._length = 0
                else:
                    self._line[self._length] = character
                    self._length += 1
        return count


class WalkGPS:
    """승인된 지역 판정과 최대 fix 간격을 사용해 연속 교내 구간을 기록한다."""

    def __init__(self, receiver, classify, ticks_diff, max_gap_ms, segment_inside=None):
        if type(max_gap_ms) is not int or not 0 < max_gap_ms < DAY_MS // 2:
            raise ValueError("GPS 연속 위치의 최대 간격을 설정하세요.")
        self.receiver, self.classify = receiver, classify
        self.ticks_diff, self.max_gap_ms = ticks_diff, max_gap_ms
        self.segment_inside = segment_inside
        self.begin()

    def begin(self):
        self._previous = None
        self.receiver.reset_sentence()

    def idle(self):
        self.receiver.poll(_ignore_fix)

    def poll(self, now, record):
        def on_fix(position, utc):
            if position is None or utc is None:
                self._previous = None
                return
            places = self.classify(position)
            if places is None:
                self._previous = None
                return
            elapsed = 0
            if self._previous is not None:
                before, previous_utc, previous_position = self._previous
                received_gap = self.ticks_diff(now, before)
                gps_gap = (utc - previous_utc) % DAY_MS
                if gps_gap == 0 or gps_gap > DAY_MS // 2:
                    return
                if (0 < received_gap <= self.max_gap_ms and gps_gap <= self.max_gap_ms and
                        (self.segment_inside is None or self.segment_inside(previous_position, position))):
                    elapsed = min(received_gap, gps_gap)
            record(True, elapsed, places)
            self._previous = now, utc, position

        self.receiver.poll(on_fix, timed=True)


def _ignore_fix(position):
    pass
