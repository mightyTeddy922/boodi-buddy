"""실측된 ST7735R 출력 순서를 따르는 RGB565 화면 드라이버."""


class ST7735:
    def __init__(self, spi, cs, dc, reset, sleep_ms, width, height, madctl,
                 column_offset=0, row_offset=0):
        if min(width, height) <= 0 or min(column_offset, row_offset) < 0 or not 0 <= madctl <= 255:
            raise ValueError("TFT 표시 영역과 색상 순서를 확인하세요.")
        self.spi, self.cs, self.dc = spi, cs, dc
        self.width, self.height = width, height
        self.column_offset, self.row_offset = column_offset, row_offset
        cs(1)
        reset(0)
        sleep_ms(15)
        reset(1)
        sleep_ms(150)
        self._command(0x11)
        sleep_ms(150)
        self._command(0x3A, b"\x05")
        self._command(0x36, bytes((madctl,)))
        self._command(0x13)
        self._command(0x29)

    def _write_command(self, opcode, data):
        self.dc(0)
        self.spi.write(bytes((opcode,)))
        self.dc(1)
        if data:
            self.spi.write(data)

    def _command(self, opcode, data=b""):
        self.cs(0)
        try:
            self._write_command(opcode, data)
        finally:
            self.cs(1)

    def blit(self, x, y, width, height, pixels):
        """화면 한 영역에 상위 바이트 우선 RGB565 데이터를 쓴다."""
        if len(pixels) != width * height * 2:
            raise ValueError("TFT 픽셀 길이가 올바르지 않습니다.")
        self._write_region(x, y, width, height, (pixels,))

    def fill(self, x, y, width, height, color):
        """전체 화면 버퍼 없이 같은 색으로 지정 영역을 채운다."""
        row = bytes((color >> 8, color & 255)) * width
        self._write_region(x, y, width, height, (row for _ in range(height)))

    def _write_region(self, x, y, width, height, chunks):
        if (min(x, y) < 0 or min(width, height) <= 0 or
                x + width > self.width or y + height > self.height):
            raise ValueError("TFT 화면 영역이 올바르지 않습니다.")
        x += self.column_offset
        y += self.row_offset
        x_end, y_end = x + width - 1, y + height - 1
        self.cs(0)
        try:
            self._write_command(0x2A, bytes((x >> 8, x & 255, x_end >> 8, x_end & 255)))
            self._write_command(0x2B, bytes((y >> 8, y & 255, y_end >> 8, y_end & 255)))
            self._write_command(0x2C, b"")
            for pixels in chunks:
                self.spi.write(pixels)
        finally:
            self.cs(1)


SPRITE_SIZE = 48
FRAME_BYTES = SPRITE_SIZE * SPRITE_SIZE * 2
FRAMES_PER_ACTION = 4


class SpritePlayer:
    """캐릭터당 8동작 × 4프레임 RGB565 파일을 프레임 한 장씩 읽는다."""

    def __init__(self, tft, files, x, y, frame_ms, ticks_diff):
        if type(frame_ms) is not int or frame_ms <= 0:
            raise ValueError("TFT 프레임 간격을 설정하세요.")
        self.tft, self.files, self.x, self.y = tft, files, x, y
        self.frame_ms, self.ticks_diff = frame_ms, ticks_diff
        self.character = None
        self._animation = None
        self._frame = 0
        self._last_draw = 0
        self._pixels = bytearray(FRAME_BYTES)

    def _draw(self, character, animation, frame):
        offset = (animation * FRAMES_PER_ACTION + frame) * FRAME_BYTES
        with open(self.files[character], "rb") as asset:
            asset.seek(offset)
            if asset.readinto(self._pixels) != FRAME_BYTES:
                raise OSError("캐릭터 RGB565 프레임이 누락됐습니다.")
        self.tft.blit(self.x, self.y, SPRITE_SIZE, SPRITE_SIZE, self._pixels)

    def draw_state(self, character, animation):
        """STATE 반영 또는 기본 동작의 첫 프레임을 그린다."""
        self._draw(character, animation, 0)
        self.character = character

    def show_base(self, character, animation, now):
        self.draw_state(character, animation)
        self._animation, self._frame, self._last_draw = animation, 0, now

    def poll_base(self, now):
        if self.ticks_diff(now, self._last_draw) >= self.frame_ms:
            frame = (self._frame + 1) % FRAMES_PER_ACTION
            self._draw(self.character, self._animation, frame)
            self._frame, self._last_draw = frame, now

    def start(self, animation, now):
        if self.character is None:
            raise ValueError("STATE를 수신한 뒤 애니메이션을 시작하세요.")
        self._draw(self.character, animation, 0)
        self._animation, self._frame, self._last_draw = animation, 0, now

    def poll(self, now):
        if self.ticks_diff(now, self._last_draw) < self.frame_ms:
            return None
        if self._frame == FRAMES_PER_ACTION - 1:
            return True
        frame = self._frame + 1
        self._draw(self.character, self._animation, frame)
        self._frame, self._last_draw = frame, now
        return None


class GameDisplay:
    """같은 프레임 플레이어로 상태 화면과 기본·일회성 동작을 전환한다."""

    def __init__(self, sprites, draw_ui, ticks_ms):
        self.sprites, self.draw_ui, self.ticks_ms = sprites, draw_ui, ticks_ms
        self._base = False
        self._view = None

    def apply_state(self, state):
        animation = 4 if state[4] else 2 if state[1] < 30 else 0
        if self._view is not None and self._view[4]:
            self.draw_ui(state, animation, *self._view[2:])
            self.sprites.character = state[0]
        else:
            self.sprites.show_base(state[0], animation, self.ticks_ms())

    def render(self, state, animation, menu, selected, status, connected, settling):
        self.draw_ui(state, animation, menu, selected, status, connected, settling)
        self._base = not status and state is not None and animation is not None
        if self._base:
            self.sprites.show_base(state[0], animation, self.ticks_ms())
        self._view = state, animation, menu, selected, status, connected, settling

    def tick(self, now):
        if self._base:
            self.sprites.poll_base(now)
