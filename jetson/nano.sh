#!/usr/bin/env bash
# Jetson local development environment. Firmware updates are a separate explicit step.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD:$PWD/simulator" APP_ENV=development
sim=(docker compose --env-file simulator/.env -f simulator/compose.yaml -f simulator/compose.game.yaml
    -f simulator/compose.web.yaml -p boodi-sim-development)
export JETSON_BLE_MODE=demo JETSON_BLE_ACK_SECONDS=4 JETSON_BLE_CONNECT_SECONDS=12
web_env=(--env-file web/.env)
runtime_env=(--env-file jetson/.env)
runtime_overlay=jetson/compose.nano.yaml
if [[ ${1:-start} == start-pi ]]; then
    # 두 프로젝트가 같은 Pi 주소를 사용한다. 기존 .env에 키가 없으면 예시 주소를 사용한다.
    runtime_env=(--env-file jetson/.env.example --env-file jetson/.env)
    web_env+=("${runtime_env[@]}" -f web/compose.yaml -f web/compose.pi-demo.yaml)
    runtime_overlay=jetson/compose.pi-demo.yaml
else
    export JETSON_MQTT_HOST=mosquitto
    web_env+=(-f web/compose.yaml)
fi
web=(docker compose "${web_env[@]}" -p boodi-web-dev)
runtime=(docker compose "${runtime_env[@]}" -f jetson/compose.runtime.yaml -f "$runtime_overlay"
         -p boodi-jetson-runtime)
runtime_id() {
    docker ps -q --filter label=com.docker.compose.project=boodi-jetson-runtime \
        --filter label=com.docker.compose.service=game-runtime
}
stop_runtime() {
    local id
    id=$(runtime_id)
    if [[ -n $id ]]; then docker stop "$id"; fi
}
show_status() {
    python3 -B - <<'PY'
from pathlib import Path
from jetson.runtime_status import read_runtime_status
from jetson.runtime_store import RuntimeStore
directory = Path("jetson/data/development/sqlite")
state, env, _ = read_runtime_status(directory / "runtime-status.json")
pet = RuntimeStore(directory / "boodi.db").state()
print(f"활성 캐릭터 {pet.name}, 포만감 {pet.satiety}, 행복도 {pet.happiness}, 체력 {pet.energy}")
print("수면 중 (D5로 깨우기)" if pet.sleeping else "깨어 있음")
print("Nano BLE", "연결됨" if state["arduino_connected"] else "연결 미확인")
if env:
    print(f"DHT11 {env['temp']}°C {env['humidity']}%")
raise SystemExit(0 if state["arduino_connected"] and env else 1)
PY
}
case ${1:-start} in
    start|start-pi)
        if [[ -n $(runtime_id) ]]; then
            echo '게임 런타임이 이미 실행 중입니다. 브로커를 변경하려면 먼저 ./jetson/nano.sh stop을 실행하세요.'
        else
            echo 'BOODI-12 BLE 검색 중…'
            JETSON_BLE_ADDRESS=$(python3 -B arduino/verification/nano_live.py --address)
            export JETSON_BLE_ADDRESS
            "${runtime[@]}" config --quiet
            "${web[@]}" config --quiet
            if [[ ${1:-start} == start-pi ]]; then
                # Pi 시연에는 로컬 Simulator의 환경 파일이나 브로커가 필요 없다.
                panel=$(docker ps -q --filter label=com.docker.compose.project=boodi-sim-development \
                    --filter label=com.docker.compose.service=control-panel)
                if [[ -n $panel ]]; then docker stop "$panel"; fi
            else
                "${sim[@]}" up -d mosquitto
                "${sim[@]}" stop control-panel
            fi
            umask 077
            python3 -B - <<'PY'
from datetime import datetime
from pathlib import Path
import sqlite3
from contextlib import closing
dest = Path("jetson/backups")
dest.mkdir(exist_ok=True)
backup = dest / datetime.now().strftime("before-nano-%Y%m%d-%H%M%S-%f.db")
with closing(sqlite3.connect("file:jetson/data/development/sqlite/boodi.db?mode=ro", uri=True)) as source:
    with closing(sqlite3.connect(backup)) as target:
        source.backup(target)
        if target.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise SystemExit("개발 DB 백업 확인 실패")
print("개발 DB 백업", backup)
PY
            "${web[@]}" up -d --build --wait web
            "${runtime[@]}" up -d --build game-runtime
        fi
        for _ in {1..15}; do
            if show_status >/dev/null; then break; fi
            sleep 2
        done
        show_status ;;
    stop) stop_runtime ;;
    status) show_status ;;
    check)
        if [[ -n $(runtime_id) ]]; then
            echo '게임 서버가 Nano에 연결 중입니다. 출력 재검사는 ./jetson/nano.sh stop 후에 실행하세요.' >&2
            exit 1
        fi
        python3 -B arduino/verification/nano_live.py --check ;;
    simulator)
        stop_runtime
        "${sim[@]}" up -d mosquitto control-panel
        "${web[@]}" -f web/compose.simulator.yaml up -d --wait web ;;
    *) echo 'nano.sh [start|start-pi|status|stop|check|simulator]' >&2; exit 2 ;;
esac
