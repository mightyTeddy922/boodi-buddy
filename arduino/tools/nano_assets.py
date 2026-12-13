"""기존 TFT 리소스와 캠퍼스 경계를 Nano 플래시용 상수로 변환한다."""

import sys
from pathlib import Path

from build_tft_assets import encode_labels

from hansung_campus import HANSUNG_MAIN_BOUNDARY, MAX_FIX_GAP_MS
from tft_ui import BACKGROUND, LABEL_MAGIC, LABELS, PANEL, STATS_COLORS, TEXT


# Keep the original menu indexes and generate named constants for the Nano-only rows.
WALK_TEXT = {
    "GpsTitle": "GPS", "ZoneTitle": "위치", "TimeTitle": "산책 시간",
    "NoData": "수신 없음", "NoFix": "좌표 미확정", "Fix": "좌표 확정",
    "UnknownZone": "확인 대기", "OnCampus": "교내", "OffCampus": "교외",
    "Colon": ":", **{f"Digit{i}": str(i) for i in range(10)},
    "WalkError": "산책 오류",
    "Mock": "모의",
}


def generate(directory: Path, font: Path) -> None:
    strings = LABELS + tuple(WALK_TEXT.values())
    labels = encode_labels(font, strings)
    if not labels.startswith(LABEL_MAGIC) or len(LABELS) != 19:
        raise ValueError("TFT 라벨 규격을 확인하세요.")
    for index, label in enumerate(strings):
        pos = 4 + index * 2
        offset = int.from_bytes(labels[pos:pos + 2], "little")
        width = labels[offset]
        limit = 60 if 7 <= index <= 9 else 65 if index == 17 else 116
        if index >= len(LABELS):
            limit = 8 if label.isdigit() or label == ":" else 52 if index < len(LABELS) + 3 else 66
        if not 1 <= width <= limit or offset + 1 + 14 * ((width + 7) // 8) > len(labels):
            raise ValueError(f"라벨 크기 오류 {label}")
    sheets = [(directory / f"{name}.rgb565").read_bytes() for name in ("boogi", "nyangi", "sangjji")]
    if any(len(sheet) != 8 * 4 * 48 * 48 * 2 for sheet in sheets):
        raise ValueError("캐릭터 시트 크기를 확인하세요.")
    dest = directory.parent / "nano-game"
    dest.mkdir(exist_ok=True)
    with (dest / "assets.h").open("w", encoding="utf-8") as out:
        out.write("#pragma once\n#include <stdint.h>\n")
        out.write("namespace caption {\n")
        for index, name in enumerate(WALK_TEXT, start=len(LABELS)):
            out.write(f"constexpr int {name}={index};\n")
        out.write("}\n")
        for name, binary in (("labels", labels), ("frames", b"".join(sheets))):
            out.write(f"const uint8_t {name}[] = {{\n")
            for start in range(0, len(binary), 32):
                out.write(",".join(map(str, binary[start:start + 32])) + ",\n")
            out.write("};\n")
        out.write(f"const uint16_t paper={BACKGROUND}, ink={TEXT}, panel={PANEL};\n")
        out.write("const uint16_t bars[] = {" + ",".join(map(str, STATS_COLORS)) + "};\n")
    with (dest / "campus.h").open("w", encoding="utf-8") as out:
        out.write("// © OpenStreetMap contributors, ODbL 1.0. See hansung_campus.py\n")
        out.write(f"const uint32_t maxGap={MAX_FIX_GAP_MS};\nconst Point campus[]={{\n")
        for lat, lon in HANSUNG_MAIN_BOUNDARY:
            out.write(f"  {{{lat},{lon}}},\n")
        out.write("};\n")


if __name__ == "__main__":
    generate(Path(__file__).resolve().parents[1] / "build" / "tft-assets", Path(sys.argv[1]))
