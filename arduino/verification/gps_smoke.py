"""분할 UART 입력과 NMEA 좌표·fix 검증을 두 Python 런타임에서 실행한다."""

from geofence import Geofence
from gps import GPSReceiver, READ_SIZE, WalkGPS
from hansung_campus import HANSUNG_MAIN_BOUNDARY, MAX_FIX_GAP_MS


class TestUART:
    def __init__(self, chunks):
        self._chunks = iter(chunks)
        self._buffered = b""

    def any(self):
        if not self._buffered:
            self._buffered = next(self._chunks, None) or b""
        return len(self._buffered)

    def readinto(self, buffer, count):
        assert len(buffer) == READ_SIZE and 0 < count <= len(buffer)
        chunk = self._buffered[:count]
        self._buffered = self._buffered[count:]
        buffer[:len(chunk)] = chunk
        return len(chunk)


def nmea(body):
    checksum = 0
    for byte in body:
        checksum ^= byte
    return b"$%s*%02X\r\n" % (body, checksum)


def read(chunks):
    recorded = []
    receiver = GPSReceiver(TestUART(chunks))
    while receiver.poll(recorded.append):
        pass
    return recorded


def check_serial_stream():
    valid = nmea(b"GPRMC,123519,A,4807.038,N,01131.000,E,0,0,230394,,,A")
    invalid = nmea(b"GPRMC,,V,,,,,,,,,,N")
    ignored = nmea(b"GPGGA,123519,4807.038,N,01131.000,E,1,08,1,0,M,0,M,,")
    assert read((b"noise\r\n" + valid[:4], valid[4:-1], valid[-1:] + invalid + ignored)) == [
        (48117300, 11516667), None,
    ]
    receiver = GPSReceiver(TestUART((valid[:13], None, valid[13:], None)))
    recorded = []
    assert receiver.poll(recorded.append) == 13
    assert receiver.poll(recorded.append) == 0 and not recorded
    assert receiver.poll(recorded.append) == len(valid) - 13
    assert recorded == [(48117300, 11516667)]
    oversized = b"$" + b"X" * 200
    assert read((oversized, b"ignored\n$broken" + valid,)) == [(48117300, 11516667)]
    bad_checksum = valid[:-4] + (b"01" if valid[-4:-2] == b"00" else b"00") + b"\r\n"
    malformed_checksum = valid[:-4] + b"+1\r\n"
    assert read((bad_checksum, malformed_checksum, valid)) == [(48117300, 11516667)]


def check_coordinate_validation():
    boundary = nmea(b"GNRMC,123519,A,9000.000,S,18000.000,W,0,0,230394,,,D")
    bad_latitude = nmea(b"GPRMC,123519,A,8960.000,N,01131.000,E,0,0,230394,,,A")
    bad_longitude = nmea(b"GPRMC,123519,A,4807.038,N,18000.00001,E,0,0,230394,,,A")
    bad_hemisphere = nmea(b"GPRMC,123519,A,4807.038,E,01131.000,E,0,0,230394,,,A")
    estimated = nmea(b"GPRMC,123519,A,4807.038,N,01131.000,E,0,0,230394,,,E")
    legacy = nmea(b"GPRMC,123519,A,0000.000,N,00000.000,E,0,0,230394,,")
    assert read((boundary, bad_latitude, bad_longitude, bad_hemisphere, estimated, legacy)) == [
        (-90000000, -180000000), None, None, None, None, (0, 0),
    ]


def check_walk_sample_intervals():
    def frame(time, latitude=b"4807.038", status=b"A"):
        return nmea(b"GPRMC,%s,%s,%s,N,01131.000,E,0,0,230394,,,A" % (time, status, latitude))

    receiver = GPSReceiver(TestUART((frame(b"235959.50"), frame(b"000000.50"),
                                     frame(b"000000.50"), frame(b"000000.40"),
                                     frame(b"000001.50", b"4907.038"), frame(b"000002.50"),
                                     frame(b"000006.50"), frame(b"000007.50", status=b"V"),
                                     frame(b"000008.50"))))
    samples = []

    def classify(position):
        return (1, 2) if position[0] == 48117300 else None

    walk = WalkGPS(receiver, classify, lambda new, old: new - old, 1500)
    for tick in (0, 1050, 1100, 1200, 2000, 3000, 7000, 8000, 9000):
        walk.poll(tick, lambda *sample: samples.append(sample))
    assert samples == [(True, 0, (1, 2)), (True, 1000, (1, 2)),
                       (True, 0, (1, 2)), (True, 0, (1, 2)), (True, 0, (1, 2))]


def check_hansung_walk():
    def frame(utc, latitude=b"3734.92674", longitude=b"12700.63242"):
        return nmea(b"GPRMC,%s,A,%s,N,%s,E,0,0,131226,,,A" % (utc, latitude, longitude))

    receiver = GPSReceiver(TestUART((
        frame(b"120000"), frame(b"120001"), frame(b"120002"),
        frame(b"120003", b"3734.50000"), frame(b"120004"),
        frame(b"120007"), frame(b"120008"),
    )))
    campus = Geofence(HANSUNG_MAIN_BOUNDARY, {})
    walk = WalkGPS(receiver, campus.classify, lambda new, old: new - old, MAX_FIX_GAP_MS,
                   campus.segment_inside)
    walk.idle()
    walk.begin()
    samples = []
    for tick in (1000, 2000, 3000, 4000, 7000, 8000):
        walk.poll(tick, lambda *sample: samples.append(sample))
    assert samples == [(True, 0, ()), (True, 1000, ()), (True, 0, ()),
                       (True, 0, ()), (True, 1000, ())]


if __name__ == "__main__":
    check_serial_stream()
    check_coordinate_validation()
    check_walk_sample_intervals()
    check_hansung_walk()
    print("Arduino GPS stream and fix checks passed")
