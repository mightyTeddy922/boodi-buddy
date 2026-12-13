#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
case ${1:-} in ""|--upload|--prepare) ;; *) echo 'build.sh [--prepare|--upload]' >&2; exit 2 ;; esac
export PYTHONPATH="$PWD"
python=build/tools/bin/python
if [[ ! -x $python ]]; then python=python3; fi
font="${NANO_FONT:-/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc}"
"$python" -B tools/build_tft_assets.py \
    --font "$font" \
    --font-license "${NANO_FONT_LICENSE:-/usr/share/doc/fonts-noto-cjk/copyright}"
"$python" -B tools/nano_assets.py "$font"
sketch=build/nano-game
cp nano-game/*.{ino,h} ../hardware/ble-diagnostics/sensor_check/{panel,dht11,dht11_frame}.h "$sketch/"
[[ ${1:-} != --prepare ]] || exit 0
board=arduino:mbed_nano:nano33ble
arduino-cli compile -b "$board" -j 4 --build-path "$PWD/build/nano-output" "$sketch"
[[ ${1:-} == --upload ]] || exit 0
ports=()
for node in /sys/class/tty/ttyACM*; do
    usb="$node/device/.."
    [[ -r "$usb/idVendor" && -r "$usb/idProduct" ]] || continue
    # Nano 33 BLE application or its double-reset USB bootloader. Exclude Uno.
    if [[ $(<"$usb/idVendor") == 2341 && $(<"$usb/idProduct") =~ ^(805a|005a)$ ]]; then
        ports+=("/dev/${node##*/}")
    fi
done
if (( ${#ports[@]} != 1 )); then echo 'Nano 33 BLE 한 대만 연결하세요.' >&2; exit 1; fi
arduino-cli upload -b "$board" -p "${ports[0]}" --input-dir "$PWD/build/nano-output" "$sketch"
