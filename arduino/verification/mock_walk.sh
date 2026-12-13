#!/usr/bin/env bash
# Default runs locally. Explicit board modes temporarily replace the Nano game sketch.
set -euo pipefail
cd "$(dirname "$0")/../.."
mode=${1:-}
case "$mode" in ""|--nano|--manual) ;; *) echo 'mock_walk.sh [--nano|--manual]' >&2; exit 2 ;; esac
export PYTHONPATH="$PWD:$PWD/simulator"
build="$PWD/arduino/build"
mkdir -p "$build"
exec 8>"$build/mock-walk.lock"
flock -n 8 || { echo '다른 산책 검사가 진행 중입니다.' >&2; exit 1; }
verify=arduino/verification
if [[ -z $mode ]]; then
    ./arduino/nano-game/build.sh --prepare
else
    ./arduino/nano-game/build.sh
fi
g++ -std=c++17 -Wall -Wextra -Werror -I"$build/nano-game" "$verify/mock_walk.cpp" -o "$build/mock-walk-test"
python3 -B "$verify/mock_walk.py"
[[ -n $mode ]] || exit 0

board=arduino:mbed_nano:nano33ble
runtime=boodi-jetson-runtime-game-runtime-1
mock="$build/mock-game"
mkdir -p "$mock"
cp "$build/nano-game/"*.h "$verify/mock_walk.h" "$mock/"
{
    if [[ $mode == --manual ]]; then echo '#define BOODI_MANUAL'; fi
    cat "$verify/mock-game.ino"
} > "$mock/mock-game.ino"
arduino-cli compile -b "$board" -j 4 --build-path "$build/mock-output" "$mock"
test -s "$build/nano-output/nano-game.ino.bin"

nano_port() {
    local node usb ports=()
    for node in /sys/class/tty/ttyACM*; do
        usb="$node/device/.."
        [[ -r $usb/idVendor && -r $usb/idProduct ]] || continue
        if [[ $(<"$usb/idVendor") == 2341 && $(<"$usb/idProduct") =~ ^(805a|005a)$ ]]; then
            ports+=("/dev/${node##*/}")
        fi
    done
    (( ${#ports[@]} == 1 )) || return 1
    echo "${ports[0]}"
}

upload() {
    local target=$1 sketch=$2 log="$build/upload-$1.log" port
    port=$(nano_port) || { echo 'Nano 33 BLE 한 대를 찾지 못했습니다.' >&2; return 1; }
    arduino-cli upload -b "$board" -p "$port" --input-dir "$build/$target-output" "$build/$sketch" > "$log" 2>&1 ||
        { tail -c 450 "$log" >&2; return 1; }
    tail -c 145 "$log"
}

restore_game() {
    local result=$?
    trap - EXIT
    trap '' INT TERM
    if [[ $mock_loaded == no ]] && grep -q 'No device found' "$build/upload-mock.log" &&
            ! grep -q 'Erase flash' "$build/upload-mock.log"; then
        echo 'USB 인식 실패로 모의 스케치 쓰기 전에 중단했습니다. 기존 게임 서버를 다시 켭니다.' >&2
        docker start "$runtime" >/dev/null
        exit 1
    fi
    echo '실제 GPS 펌웨어와 BLE 게임 연결을 복구합니다.'
    for _ in {1..30}; do if nano_port >/dev/null; then break; fi; sleep 1; done
    if ! upload nano nano-game; then
        echo '일반 펌웨어 복구 실패. Nano USB 확인 후 ./jetson/nano.sh stop, ./arduino/nano-game/build.sh --upload 및 ./jetson/nano.sh start 를 실행하세요.' >&2
        exit 1
    fi
    sleep 3
    docker start "$runtime" >/dev/null
    for _ in {1..22}; do
        if ./jetson/nano.sh status >/dev/null; then break; fi
        sleep 2
    done
    ./jetson/nano.sh status
    exit "$result"
}

nano_port >/dev/null || { echo '게임용 Nano 한 대가 필요합니다.' >&2; exit 1; }
./jetson/nano.sh status
MOCK_BOARD_ADDRESS=$(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$runtime" |
    sed -n 's/^JETSON_BLE_ADDRESS=//p')
[[ $MOCK_BOARD_ADDRESS =~ ^([0-9A-F]{2}:){5}[0-9A-F]{2}$ ]]
export MOCK_BOARD_ADDRESS
last=$(docker logs "$runtime" 2>&1 | awk '/"source": "WALK"|walk_settled/{line=$0} END{print line}')
if [[ $last == *'"source": "WALK"'* ]]; then
    echo '현재 산책이 끝나고 정산된 뒤에 실행하세요.' >&2
    exit 1
fi
echo '일반 게임 연결을 중지하고 모의 산책 펌웨어를 올립니다.'
mock_loaded=no
: > "$build/upload-mock.log"
./jetson/nano.sh stop
trap restore_game EXIT
trap 'exit 130' INT TERM
upload mock mock-game
mock_loaded=yes
sleep 3
python3 -B -u "$verify/mock_walk.py" "$mode"
