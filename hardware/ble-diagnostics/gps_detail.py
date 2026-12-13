"""Decode NEO-6M GGA/RMC and multipart GSV. No location files are written."""
import time
from functools import reduce
from operator import xor


def degrees(raw, direction, positive, negative, limit):
    if direction not in (positive, negative) or not raw:
        raise ValueError
    whole, minutes = divmod(float(raw), 100)
    value = whole + minutes / 60
    if not (0 <= minutes < 60 and 0 <= value <= limit):
        raise ValueError
    return value if direction == positive else -value


class Sky:
    def __init__(self):
        self.fragment = None
        self.group = None
        self.view = self.used = self.position = None

    def feed(self, frame):
        if frame.startswith(b'$') and frame[1:2] != bytes([0xD4]):
            raw = frame
        elif len(frame) >= 4 and frame[1] == 0xD4:
            key, index = frame[0], frame[2] & 127
            if index == 0:
                self.fragment = (key, 0, b'')
            if not self.fragment or self.fragment[:2] != (key, index) or index > 5:
                self.fragment = None
                return
            raw = self.fragment[2] + frame[3:]
            self.fragment = (key, index + 1, raw)
            if not frame[2] & 128:
                return
            self.fragment = None
        else:
            return
        try:
            body, checksum = raw[1:].split(b'*')
            if raw[:1] != b'$' or len(checksum) != 2 or reduce(xor, body, 0) != int(checksum, 16):
                return
            self.parse(body.decode('ascii').split(','), time.monotonic())
        except (ValueError, IndexError):
            return

    def parse(self, f, now):
        kind = f[0][2:]
        if kind == 'GSV':
            total, index, visible = map(int, f[1:4])
            if not 1 <= index <= total <= 9 or not 0 <= visible <= 4*total:
                return
            key = (f[0], total, visible)
            if index == 1:
                self.group = (key, 1, now, {})
            if not self.group or self.group[:2] != (key, index) or now-self.group[2] > 3:
                return
            signals = self.group[3].copy()
            for i in range(4, len(f)-3, 4):
                if f[i]:
                    signals[f[i]] = f[i+3] or '—'
            if index == total:
                self.group = None
                if len(signals) == visible:
                    self.view = now, visible, signals
            else:
                self.group = (key, index+1, self.group[2], signals)
        elif kind in ('GGA', 'RMC'):
            self.position = None
            if kind == 'GGA':
                self.used = (now, int(f[7])) if f[7].isdigit() else None
                if f[6] not in ('1','2','3','4','5'):
                    return
                i = 2
            else:
                if f[2] != 'A':
                    return
                i = 3
            lat = degrees(f[i], f[i+1], 'N', 'S', 90)
            lon = degrees(f[i+2], f[i+3], 'E', 'W', 180)
            self.position = now, lat, lon

    def report(self, state):
        now = time.monotonic()
        info = {'시야 내 위성': '완전한 GSV 대기', '위치 계산에 사용': 'GGA 정보 대기'}
        if self.view and now-self.view[0] < 10 and state:
            _, count, signals = self.view
            info['시야 내 위성'] = f'{count}개'
            if count:
                info['위성 번호별 신호 (dB-Hz)'] = ' '.join(f'{k}={v}' for k,v in signals.items())
        if self.used and now-self.used[0] < 3 and state:
            info['위치 계산에 사용'] = f'{self.used[1]}개'
        if state == 3 and self.position and now-self.position[0] < 3:
            info['위도, 경도'] = f'{self.position[1]:.6f}, {self.position[2]:.6f}'
        return info
