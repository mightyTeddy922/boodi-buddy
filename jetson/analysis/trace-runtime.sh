#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ -z ${BOODI_TEAM:-} && -f ../../llm/runtime.py ]]; then
    export BOODI_TEAM="$(cd ../.. && pwd)"
fi
export BOODI_ANALYSIS_DIR="$PWD"
cd "${BOODI_TEAM:-../boodi-buddy-team}"
export APP_ENV=development JETSON_BLE_MODE=demo JETSON_BLE_ACK_SECONDS=4 JETSON_BLE_CONNECT_SECONDS=12
base=(docker compose --env-file jetson/.env.example --env-file jetson/.env -f jetson/compose.runtime.yaml -f jetson/compose.pi-demo.yaml -p boodi-jetson-runtime)
traced=("${base[@]}" -f "$BOODI_ANALYSIS_DIR/trace-compose.yaml")
export JETSON_BLE_ADDRESS=00:00:00:00:00:00
if [[ ${1:-check} == start || ${1:-check} == restore ]]; then
    id=$("${base[@]}" ps -q game-runtime)
    [[ -n $id ]] || { echo "팀 start-pi 런타임이 필요합니다."; exit 1; }
    docker inspect --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}' "$id" | grep -q 'compose.pi-demo.yaml' || exit 1
    while IFS='=' read -r key val; do
        case "$key" in
          JETSON_*|APP_ENV|PI_DEMO_MQTT_HOST) export "$key=$val" ;;
        esac
    done < <(docker exec "$id" printenv)
    [[ $JETSON_BLE_ADDRESS != 00:00:00:00:00:00 && $JETSON_AI_ENABLED == 1 && $APP_ENV == development ]] || exit 1
fi
case "${1:-check}" in
  check) "${traced[@]}" config --quiet ;;
  start|restore)
    if [[ -z $("${base[@]}" ps -q game-runtime) ]]; then
      echo "먼저 팀 start-pi 런타임만 실행하세요. 다른 스택과 중복 연결하지 않습니다." >&2
      exit 1
    fi
    if [[ $1 == start ]];then
      "${traced[@]}" up -d --no-build --no-deps game-runtime
    else
      "${base[@]}" up -d --no-build --no-deps game-runtime
    fi ;;
  logs) "${base[@]}" logs --no-log-prefix game-runtime | grep 'BOODI_TIMING ' ;;
  *) exit 2 ;;
esac
