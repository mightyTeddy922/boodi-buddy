#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
default_engine="$PWD/jetson/yolo/work/yolo26n_selected.engine"
if [[ ! -f "$default_engine" ]]; then
    default_engine="$PWD/jetson/yolo/work/yolo26n_fp16.engine"
fi
export SIM_YOLO_ENGINE="${SIM_YOLO_ENGINE:-$default_engine}"
if [[ ! -f "$SIM_YOLO_ENGINE" ]]; then
    echo "YOLO 모델이 없습니다. FP16 엔진을 생성하거나 SIM_YOLO_ENGINE에 로컬 모델 경로를 지정하세요." >&2
    exit 1
fi
python="${PYTHON:-.venv/bin/python}"
if ! command -v "$python" >/dev/null; then
    echo "Jetson용 Python 환경을 준비한 뒤 PYTHON 경로를 지정하세요. docs/specifications/simulator-usage.md 참고" >&2
    exit 1
fi

# 실물 런타임의 DB와 브로커에 테스트 결과가 반영되지 않도록 분리한다.
unset SIM_MQTT_PASSWORD_FILE SIM_PET_CONTROL_KEY_FILE SIM_DASHBOARD_URL
export APP_ENV=development SIM_YOLO_ENABLED=1 SIM_PANEL_PORT="${SIM_PANEL_PORT:-5100}"
export SIM_GAME_DB="$PWD/simulator/build/yolo-demo.db"
export PYTHONPATH="$PWD/simulator:$PWD"
export YOLO_CONFIG_DIR="$PWD/jetson/yolo/work/config" YOLO_AUTOINSTALL=false
mkdir -p "$(dirname "$SIM_GAME_DB")" "$YOLO_CONFIG_DIR"
if [[ ! -e "$SIM_GAME_DB" ]]; then
    "$python" - <<'PY'
import os
from pathlib import Path
from jetson import init_db

init_db.DATABASE_PATH = Path(os.environ["SIM_GAME_DB"])
init_db.SQL_DIRECTORY = Path("docs/specifications")
init_db.initialize_database("development")
PY
fi
exec "$python" -m gunicorn --workers 1 --timeout 90 --bind "127.0.0.1:$SIM_PANEL_PORT" app:app
