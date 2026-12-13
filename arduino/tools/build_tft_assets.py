"""저장소의 승인된 PNG와 지정한 글꼴을 Nano용 배포 리소스로 변환한다."""

import argparse
from pathlib import Path
from struct import pack

from PIL import Image, ImageDraw, ImageFont

from tft import FRAME_BYTES, FRAMES_PER_ACTION, SPRITE_SIZE
from tft_ui import BACKGROUND_RGB, LABEL_HEIGHT, LABEL_MAGIC, LABELS, rgb565


SPRITES = ("boogi", "nyangi", "sangjji")
ACTION_COUNT = 8


def encode_sheet(path):
    expected = (FRAMES_PER_ACTION * SPRITE_SIZE, ACTION_COUNT * SPRITE_SIZE)
    with Image.open(path) as image:
        if image.size != expected:
            raise ValueError(f"{path.name}: 필요한 시트 크기는 {expected}입니다.")
        background = Image.new("RGBA", expected, (*BACKGROUND_RGB, 255))
        sheet = Image.alpha_composite(background, image.convert("RGBA")).convert("RGB")
    result = bytearray()
    for row in range(ACTION_COUNT):
        for column in range(FRAMES_PER_ACTION):
            x, y = column * SPRITE_SIZE, row * SPRITE_SIZE
            frame = sheet.crop((x, y, x + SPRITE_SIZE, y + SPRITE_SIZE))
            for red, green, blue in frame.get_flattened_data():
                result.extend(pack(">H", rgb565(red, green, blue)))
    if len(result) != FRAME_BYTES * FRAMES_PER_ACTION * ACTION_COUNT:
        raise ValueError(f"{path.name}: RGB565 프레임 수가 올바르지 않습니다.")
    return result


def encode_labels(font_path, strings=LABELS):
    font = ImageFont.truetype(str(font_path), 12)
    index = bytearray(LABEL_MAGIC)
    payload = bytearray()
    data_start = len(LABEL_MAGIC) + len(strings) * 2
    for label in strings:
        left, top, right, bottom = font.getbbox(label)
        width, height = right - left, bottom - top
        if not 1 <= width <= 108 or not 1 <= height <= LABEL_HEIGHT:
            raise ValueError(f"{label}: TFT 라벨 영역을 넘겼습니다.")
        mask = Image.new("1", (width, LABEL_HEIGHT), 0)
        origin = -left, (LABEL_HEIGHT - height) // 2 - top
        ImageDraw.Draw(mask).text(origin, label, font=font, fill=1)
        if mask.getbbox() is None:
            raise ValueError(f"{label}: 글꼴에 표시할 내용이 없습니다.")
        index.extend(pack("<H", data_start + len(payload)))
        payload.append(width)
        payload.extend(mask.tobytes())
    return index + payload


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", required=True, type=Path)
    parser.add_argument("--font-license", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=root / "arduino" / "build" / "tft-assets")
    args = parser.parse_args()
    license_text = args.font_license.read_bytes()
    if not license_text.strip():
        raise ValueError("글꼴 라이선스 파일이 비어 있습니다.")
    labels = encode_labels(args.font)
    sheets = {name: encode_sheet(root / "web" / "static" / "characters" / f"{name}.png") for name in SPRITES}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "labels.bin").write_bytes(labels)
    (args.out / "FONT-LICENSE.txt").write_bytes(license_text)
    for name, sheet in sheets.items():
        (args.out / f"{name}.rgb565").write_bytes(sheet)


if __name__ == "__main__":
    main()
