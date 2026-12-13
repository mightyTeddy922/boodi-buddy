"""TFT에 메뉴, 상태 막대, 연결 및 정산 상태를 표시한다."""

from firmware import BACK, CHARACTER_WAIT, END_WALK, SHOW_CHARACTERS
from protocol import CHARACTER_SELECTIONS, FEED, SLEEP, STATUS, WAKE, WALK
from tft import SPRITE_SIZE

LABEL_MAGIC = b"BDL2"
LABEL_HEIGHT = 14
BACKGROUND_RGB = (255, 248, 231)
MENU_NAMES = {
    FEED: "밥 주기", WALK: "산책", STATUS: "상태 보기", SLEEP: "재우기",
    WAKE: "깨우기", BACK: "돌아가기", END_WALK: "산책 종료",
    SHOW_CHARACTERS: "캐릭터 선택", CHARACTER_WAIT: "선택 확인 중",
}
PET_NAMES = ("상상부기", "한성냥이", "상찌")
MENU_NAMES.update(zip(CHARACTER_SELECTIONS, PET_NAMES))
STATS = ("포만감", "행복도", "체력")
UNKNOWN = "상태 미확인"
CONNECTED = "연결됨"
DISCONNECTED = "연결 끊김"
SETTLING = "정산 대기"
LABELS = tuple(MENU_NAMES[option] for option in (FEED, WALK, STATUS, SLEEP, WAKE, BACK, END_WALK))
LABELS += PET_NAMES + STATS + (UNKNOWN, CONNECTED, DISCONNECTED, SETTLING,
                              MENU_NAMES[SHOW_CHARACTERS], MENU_NAMES[CHARACTER_WAIT])


def rgb565(red, green, blue):
    return ((red & 0xf8) << 8) | ((green & 0xfc) << 3) | (blue >> 3)


BACKGROUND = rgb565(*BACKGROUND_RGB)
TEXT = rgb565(73, 61, 70)
PANEL = rgb565(255, 253, 245)
STATS_COLORS = (rgb565(244, 186, 120), rgb565(243, 155, 175), rgb565(169, 217, 165))


class TftMenu:
    """변경된 영역만 다시 그리고 글자 마스크는 라벨 단위로 읽는다."""

    def __init__(self, tft, labels_file, sprite_x, sprite_y):
        self.tft, self.labels_file = tft, labels_file
        self.width, self.height = tft.width, tft.height
        if (min(self.width, self.height) < 120 or sprite_x < 0 or sprite_y < 40 or
                sprite_x + SPRITE_SIZE > self.width or sprite_y + SPRITE_SIZE > self.height - 20):
            raise ValueError("TFT 헤더·메뉴와 겹치지 않는 스프라이트 영역이 필요합니다.")
        with open(self.labels_file, "rb") as source:
            if source.read(4) != LABEL_MAGIC:
                raise ValueError("TFT 라벨 파일 형식이 올바르지 않습니다.")
        self._previous = None

    def _label(self, text, x, y, foreground=TEXT, background=BACKGROUND):
        index = LABELS.index(text)
        with open(self.labels_file, "rb") as source:
            source.seek(4 + index * 2)
            offset = source.read(2)
            if len(offset) != 2:
                raise OSError("TFT 라벨 오프셋이 누락됐습니다.")
            source.seek(offset[0] | (offset[1] << 8))
            size = source.read(1)
            if not size or not 1 <= size[0] <= self.width - x:
                raise OSError("TFT 라벨 너비가 올바르지 않습니다.")
            width = size[0]
            stride = (width + 7) // 8
            mask = source.read(stride * LABEL_HEIGHT)
        if len(mask) != stride * LABEL_HEIGHT:
            raise OSError("TFT 라벨 비트맵이 누락됐습니다.")
        pixels = bytearray(width * LABEL_HEIGHT * 2)
        fg_hi, fg_lo = foreground >> 8, foreground & 255
        bg_hi, bg_lo = background >> 8, background & 255
        for row in range(LABEL_HEIGHT):
            for column in range(width):
                offset = (row * width + column) * 2
                if mask[row * stride + column // 8] & (128 >> (column % 8)):
                    pixels[offset], pixels[offset + 1] = fg_hi, fg_lo
                else:
                    pixels[offset], pixels[offset + 1] = bg_hi, bg_lo
        self.tft.blit(x, y, width, LABEL_HEIGHT, pixels)

    def __call__(self, state, animation, menu, selected, status, connected, settling):
        name = PET_NAMES[state[0] - 1] if state else UNKNOWN
        connection = SETTLING if settling and connected else CONNECTED if connected else DISCONNECTED
        secondary = SETTLING if settling and not connected else None
        character_entry = SHOW_CHARACTERS in menu
        character_selected = menu[selected] == SHOW_CHARACTERS
        option = None if character_selected else MENU_NAMES[menu[selected]]
        stats = state[1:4] if status and state else None
        view = (name, character_entry, character_selected), (connection, secondary), option, status, stats
        old = self._previous
        if old is None:
            self.tft.fill(0, 0, self.width, self.height, BACKGROUND)
        if old is None or view[0] != old[0]:
            self.tft.fill(0, 0, self.width, 18, BACKGROUND)
            if character_entry:
                ink, paper = (BACKGROUND, TEXT) if character_selected else (TEXT, BACKGROUND)
                self._label(MENU_NAMES[SHOW_CHARACTERS], 3, 2, ink, paper)
                self._label(name, 68, 2)
            else:
                self._label(name, 6, 2)
        if old is None or view[1] != old[1]:
            self.tft.fill(0, 18, self.width, 16, BACKGROUND)
            self._label(connection, 6, 19)
            if secondary:
                self._label(secondary, self.width // 2, 19)
        if old is None or view[2] != old[2]:
            self.tft.fill(0, self.height - 20, self.width, 20, TEXT)
            if option is not None:
                self._label(option, 6, self.height - 17, BACKGROUND, TEXT)
        if old is None or view[3:] != old[3:]:
            self.tft.fill(0, 36, self.width, self.height - 56, BACKGROUND)
            if status and stats is None:
                self._label(UNKNOWN, 6, 42)
            elif stats is not None:
                row_height = (self.height - 56) // 3
                for index, value in enumerate(stats):
                    y = 37 + index * row_height
                    self._label(STATS[index], 6, y)
                    bar_width = self.width - 12
                    self.tft.fill(6, y + 14, bar_width, 5, PANEL)
                    filled = bar_width * value // 100
                    if filled:
                        self.tft.fill(6, y + 14, filled, 5, STATS_COLORS[index])
        self._previous = view
