#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [[ ${1:-} == --upload ]]; then
    shift
    echo "USB로 Nano의 스케치를 진단 펌웨어로 교체합니다. 검사 통신은 BLE만 사용합니다."
    read -r -p "업로드할까요? [y/N] " answer
    [[ "$answer" == y || "$answer" == Y ]] || exit 1
    ./upload.sh --upload-only
fi
exec python3 -B all_devices.py "$@"
