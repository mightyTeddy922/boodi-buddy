#!/usr/bin/env bash
# Explicitly replace the sketch only when requested by the operator.
set -euo pipefail
cd "$(dirname "$0")"
ports=()
for node in /sys/class/tty/ttyACM*; do
    usb="$node/device/.."
    [[ -r "$usb/idVendor" && -r "$usb/idProduct" ]] || continue
    [[ $(<"$usb/idVendor") == 2341 && $(<"$usb/idProduct") == 805a ]] || continue
    ports+=("/dev/${node##*/}")
done
if (( ${#ports[@]} != 1 )); then
    echo "USB로 인식된 Nano 33 BLE가 ${#ports[@]}대입니다. 한 대만 연결하세요."
    exit 1
fi
port=${ports[0]}
if [[ ! -r "$port" || ! -w "$port" ]]; then
    echo "$port 접근 불가. Jetson 로컬 터미널에서 USB 장치 및 사용자 권한을 확인하세요."
    exit 1
fi
rev=${IMU_REV:-2}
[[ $rev == 1 || $rev == 2 ]] || exit 2
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
board=arduino:mbed_nano:nano33ble
arduino-cli compile -j 4 -b "$board" --build-property "compiler.cpp.extra_flags=-DIMU_REV=$rev" --build-path "$build" sensor_check
arduino-cli upload -b "$board" -p "$port" --input-dir "$build" sensor_check
sleep 3
if [[ ${1:-} != --upload-only ]]; then python3 check.py; fi
