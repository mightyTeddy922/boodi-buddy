"""TFT의 SPI 전송 형식과 프레임 순서를 가상 화면에서 검증한다."""

from tft import ST7735, SpritePlayer


class SPI:
    def __init__(self):
        self.writes = []
        self.fail = False

    def write(self, value):
        if self.fail:
            raise OSError("SPI")
        self.writes.append(bytes(value))


class SpriteProbe(SpritePlayer):
    def __init__(self):
        super().__init__(None, {}, 0, 0, 50, lambda now, before: now - before)
        self.frames = []

    def _draw(self, character, animation, frame):
        self.frames.append((character, animation, frame))


def check():
    spi, selected, data_mode, reset, delays = SPI(), [], [], [], []
    screen = ST7735(spi, selected.append, data_mode.append, reset.append, delays.append, 128, 160, 0xC8)
    assert reset == [0, 1] and delays == [15, 150, 150]
    assert spi.writes == [b"\x11", b"\x3a", b"\x05", b"\x36", b"\xc8", b"\x13", b"\x29"]
    screen.blit(1, 3, 2, 1, b"\xf8\x00\x00\x1f")
    assert spi.writes[-6:] == [b"\x2a", b"\x00\x01\x00\x02", b"\x2b", b"\x00\x03\x00\x03",
                              b"\x2c", b"\xf8\x00\x00\x1f"]
    assert selected[-2:] == [0, 1]
    try:
        screen.blit(127, 0, 2, 1, b"\x00" * 4)
    except ValueError:
        pass
    else:
        raise AssertionError("화면 범위를 벗어났습니다.")
    spi.fail = True
    try:
        screen.blit(0, 0, 1, 1, b"\x00\x00")
    except OSError:
        assert selected[-1] == 1
    else:
        raise AssertionError("SPI 오류가 필요합니다.")

    sprites = SpriteProbe()
    sprites.show_base(1, 2, 0)
    for now in (50, 100, 150, 200):
        sprites.poll_base(now)
    assert sprites.frames == [(1, 2, 0), (1, 2, 1), (1, 2, 2), (1, 2, 3), (1, 2, 0)]
    sprites.start(3, 210)
    for now in (260, 310, 360):
        assert sprites.poll(now) is None
    assert sprites.poll(409) is None and sprites.poll(410) is True
    assert sprites.frames[-4:] == [(1, 3, 0), (1, 3, 1), (1, 3, 2), (1, 3, 3)]


if __name__ == "__main__":
    check()
    print("Arduino TFT checks passed (SPI and animation frames)")
