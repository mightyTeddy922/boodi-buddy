# Nano 실물 런타임 AI 연결 — 팀 검토용 패치

기준: 최신 main(팀 전용망 Raspberry Pi MQTT `start-pi` 모드 포함)에 다시 맞춘 수정본. 기존 실물 Nano의 GATT/BLE 실행 경로에 LLM·YOLO를 연결한 수정본이다. 실제 하드웨어에서 성공했다는 뜻은 아니며, 아래 순서대로 현장 검증해야 한다. `llm/`의 모델 학습·Guard·프롬프트·평가 산출물, 기존 DB 스키마, 웹 API, MQTT 계약, Arduino 펌웨어 및 USB serial 코드는 변경하지 않았다.

## 1. 연결 구조 및 적용 범위

```text
Nano 메뉴(FEED) → GameSession → VisionClient → Jetson 호스트의 vision_server.py
    → FoodVision(선택한 YOLO 엔진, 5프레임 중 3프레임 투표)
    → AIEventBridge(DB + 실제 DHT11 온습도 + vision)
    → LLMRuntime → Jetson 호스트의 llama-server → Guard
    → 기존 BLE ACTION/STATE + cmd_id + 실행 ACK
    → SQLite 확정 상태 + MQTT 웹 대사/상태
```

- `JETSON_AI_ENABLED=0`이면 기존 밥 주기 거절 경로가 유지된다. `1`이면 새 경로를 사용한다.
- 먹이기: 실제 음식, 온습도와 현재 펫 상태를 전달한다. 인식 서비스 장애/프레임 없음은 실패로 기록하고 행동을 실행하지 않는다. 분석한 프레임에서 음식이 없거나 여러 종류가 검출되면 기존 F2/F3 규칙으로 판단한다. 신뢰도는 반올림하지 않는다.
- 흔들기·환경 변화·산책 복귀: `JETSON_AI_EXTRA_EVENTS=1`일 때만 활성화한다. 기존 흔들기 보상(+5) 및 산책 정산은 엔진에서 그대로 수행하며 AI가 다시 보상하지 않는다. 환경은 첫 센서값에서 반응하지 않고 15°C/30°C/70% 규칙 구간 변화 시 쿨다운(기본 60초)으로 호출한다. 산책 복귀는 정산과 WALK_ACK/STATE 성공 후에만 호출한다. 이미 정산한 산책은 재호출하지 않는다.
- 정기 점검(tick), 웹 자연어 명령 큐 소비 및 UI 503 해제는 이번 범위에 없다. 기존 수동 재우기/깨우기/캐릭터 선택/상태 보기 흐름은 보존한다.
- BLE 실행은 기존 단일 이벤트 큐에서 순차 진행한다. LLM/SQLite는 별도 워커에서 실행해도 ACK 수신은 기존 asyncio 루프에서 처리한다. 연결 종료 후 도착한 모델 응답은 실행하지 않는다. 물리 실행의 재시작 경계 중복 방지에는 기존 BLE 프로토콜의 한계가 남는다.
- 먹기 ACTION 성공 ACK 후 +20(최대 100)을 한 번 반영한다. STATE ACK 실패 시 확정된 먹기 보상은 취소하지 않고 대사는 숨긴다. 재접속 후 DB의 STATE를 다시 맞춘다. ACTION ACK 유실이면 포만감 증가 없음, unknown, 자동 재실행 없음.
- 기존 Nano UI는 수면 중에는 깨우기 메뉴를 표시한다. 수면 중 FEED 신호가 들어오는 경우에 대한 Guard/기상 경로는 가상 테스트했지만, 현재 실물 UI에서 수면 중 FEED를 직접 선택할 수 있다는 뜻은 아니다.

## 2. 준비 (Jetson에서, 저장소 루트)

기존 팀의 개발 SQLite/웹/브로커 초기화는 유지한다. 실행 중이면 `./jetson/nano.sh stop` 후 수정 코드를 반영한다. 실제 `.env`, DB, 명령 ID 파일, 펌웨어는 덮어쓰지 않는다.

1. `llm/models.json`에 명시된 exp03 Q8_0 GGUF를 `models/qwen3_0.6b_exp03-Q8_0.gguf`에 준비한다. exp01도 복구용으로 보존한다.
2. 기존 JetPack GPU Python 환경에서 `python3 jetson/yolo/env_check.py`를 실행한다. 기존 YOLO 엔진이 없다면 `python3 jetson/yolo/export_engines.py FP16`으로 우선 생성한다. FP16/INT8 비교 및 최종 선택은 기존 YOLO README를 따른다. 이미 다른 엔진을 실제로 검증했다면 그 파일을 사용한다.
3. Docker 컨테이너에서 호스트 서비스에 접근할 주소를 확인한다. 아래 명령은 기본 Docker bridge gateway 예시다. Docker의 `host-gateway`가 다른 주소로 지정되어 있다면 실제 주소를 사용한다.

```bash
cd ~/boodi-buddy
AI_HOST_IP=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')
echo "$AI_HOST_IP"
```

LLM과 Vision은 인증 없는 내부 개발 서비스다. 외부망에 공개하지 않고 신뢰된 로컬 Docker 네트워크에서만 접근하도록 한다. 아래에서는 호스트 bridge IP에만 바인딩한다.

### 터미널 A — llama-server

```bash
~/llama.cpp/build/bin/llama-server \
  -m ~/boodi-buddy/models/qwen3_0.6b_exp03-Q8_0.gguf \
  --alias boodi-exp03 --jinja -c 4096 --host "$AI_HOST_IP" --port 8081 \
  -ngl 99 --chat-template-kwargs '{"enable_thinking": false}'
```

각 터미널에서 필요하면 `AI_HOST_IP`를 다시 설정한다. 별도 터미널에서 `curl -fsS "http://$AI_HOST_IP:8081/v1/models"`로 별칭이 맞는지 확인한다.

### 터미널 B — Vision 서비스

Jetson GPU Python 환경을 활성화하고 저장소 루트에서 실행한다.

```bash
python3 -m jetson.yolo.vision_server \
  --bind "$AI_HOST_IP" --port 8080 \
  --engine jetson/yolo/work/yolo26n_fp16.engine --source 0 --timeout 3
```

카메라를 단독으로 사용하는 다른 추론 프로그램을 먼저 종료한다. 준비한 식품을 비추고 별도 터미널에서 확인한다.

```bash
curl -fsS "http://$AI_HOST_IP:8080/health"
curl -fsS --max-time 10 -X POST "http://$AI_HOST_IP:8080/detect"
```

`/health`는 HTTP 서비스 응답 여부이며 GPU/카메라 검증 완료를 의미하지 않는다. `/detect` 결과가 실제 음식과 일치하는지 확인한다. 식품 없는 영상은 `food:null`, 여러 종류는 `food:"multiple"`이며 유효 프레임을 하나도 얻지 못하거나 서비스 오류가 나면 HTTP 503이다. `latency_ms`는 기존 YOLO 프레임 추론 시간 지표이며 전체 메뉴 지연과는 다르다. 첫 추론 및 카메라 읽기가 제한 시간을 초과할 수 있으므로 실측 후 제한 시간을 조절한다.

### 터미널 C — Nano 게임 런타임

기존 `jetson/.env`의 팀 설정은 그대로 두고 다음 키만 추가/수정한다(중복 키 금지).

```dotenv
JETSON_AI_ENABLED=1
JETSON_AI_EXTRA_EVENTS=0
JETSON_AI_ALLOW_DEGRADED=0
JETSON_AI_ENV_COOLDOWN_SECONDS=60
JETSON_LLM_VERSION=exp03
JETSON_LLM_URL=http://host.docker.internal:8081
JETSON_LLM_TIMEOUT_SECONDS=30
JETSON_VISION_HOST=host.docker.internal
JETSON_VISION_PORT=8080
JETSON_VISION_BUDGET_SECONDS=3
```

`JETSON_LLM_VERSION`은 런타임에만 적용되는 선택이다. 저장소 공통 `models.json`의 active는 exp01로 보존했다. 모델 alias/파일명은 선택 버전과 반드시 일치해야 한다. Vision 서비스의 timeout과 `JETSON_VISION_BUDGET_SECONDS`를 일치시키고, 필요한 경우 현장 실측을 바탕으로 둘을 함께 늘린다. HTTP 연결에는 1초 여유가 있다.

**거절과 감정 효과**를 모두 사용하려면 [Nano 게임 펌웨어](../arduino/nano-game/README.md)를 갱신하고 `JETSON_AI_ALLOW_DEGRADED=0`을 사용한다. [확장 ACTION](specifications/ble-protocol.md#52-명령-코드)은 기존 길이를 유지해 색·점멸·효과음을 표현한다. 과거 스케치는 0~2 밖의 LED·부저 코드를 거절한다. 구형 장치에서만 `JETSON_AI_ALLOW_DEGRADED=1`을 설정하면 축소 매핑을 사용하고 `mapping_losses`에 기록한다. 현재 동작을 함께 보려면 Nano 게임 스케치, Jetson 런타임, game-data와 웹을 함께 갱신한다. 대시보드에 로그인한 상태에서 첫 프레임의 `ACTION_STARTED`가 웹에 한 번 반영되는지, 완료 ACK 뒤에는 재생 없이 결과만 갱신되는지 확인한다. 이전 스케치가 시작을 알리지 않으면 성공한 이력의 `animation_id`로 늦게 재생한다.

```bash
./jetson/nano.sh stop
./jetson/nano.sh start
./jetson/nano.sh status
# 실제 로그 확인
docker compose --env-file jetson/.env -f jetson/compose.runtime.yaml \
  -f jetson/compose.nano.yaml -p boodi-jetson-runtime logs -f game-runtime
```

팀 전용망의 Raspberry Pi 브로커를 쓸 때는 `start` 대신 `./jetson/nano.sh start-pi`를 사용한다([Jetson README](../jetson/README.md)). 이 모드는 `jetson/.env.example`을 먼저 읽고 `jetson/.env`로 덮어쓰므로, 위 AI 키는 `jetson/.env`에 적은 값이 적용된다. 로그는 `docker compose --env-file jetson/.env.example --env-file jetson/.env -f jetson/compose.runtime.yaml -f jetson/compose.pi-demo.yaml -p boodi-jetson-runtime logs -f game-runtime`으로 확인한다.

`nano.sh start`가 환경 확인과 DB 백업, Web 시작, 런타임 이미지 빌드를 수행한다. 기존 개발 환경 준비가 끝나 있어야 한다. `host.docker.internal`의 실제 매핑은 실행 후 컨테이너 안에서 `getent hosts host.docker.internal`으로 확인할 수 있다.

## 3. 실기 확인 순서

| 상황 | 확인 사항 |
|---|---|
| 깨어 있는 상상부기, 포만감 30, 실제 DHT11 정상, 바나나 | 정상 인식/Guard 결과 → 먹기 ACTION 및 ACK → 포만감 50, 화면과 DB/MQTT 일치 |
| 싫어하는 음식/배부름/더위 | 규칙상 거절 시 포만감 불변. 펌웨어에 맞는 거절 동작과 웹 이력, LED·소리 확인 |
| 음식 없음/여러 종류/낮은 신뢰도 | 먹기 ACTION 없음, 포만감 불변 |
| Vision 또는 LLM 서버 연결 장애 | Vision 장애 또는 모델 확인 실패는 먹기 실행 차단. 모델 확인 이후 LLM 요청 실패는 기존 Guard의 규칙 기반 대체 처리 가능(`fallback` 기록 확인) |
| 실행 실패/ACK 유실 | 성공 대사 없음, 먹기 보상 중복 없음, 재연결 상태 확인 |
| 환경/흔들기/산책 | 기본 먹이기 검증 완료 후 `JETSON_AI_EXTRA_EVENTS=1` 및 런타임 재시작. 기존 보상/정산 중복 없는지 확인 |

모델 검증과 실행 이력은 `game_events.input_json.ai_result`에 남는다. `predicted_*`는 모델 출력, `executed_call`은 Guard의 실행 예정값, `transport_results` 및 `db_status`는 실제 명령 확인 상태다. 실기 지연/성공률은 별도로 기록한다.

롤백: `JETSON_AI_ENABLED=0`, `JETSON_AI_EXTRA_EVENTS=0`으로 바꾸고 필요하면 `JETSON_VISION_BUDGET_SECONDS=`로 비운 뒤 `nano.sh stop` 및 `start`. 기존 DB/명령 ID 파일을 지우거나 스냅샷을 무조건 복원하지 않는다.

## 4. 변경 파일 및 검증

| 파일 | 변경 |
|---|---|
| `jetson/runtime_session.py`, `game_runtime.py` | 실제 게임 이벤트와 AI 호출, asyncio ACK 연결, 설정 |
| `jetson/ai_bridge.py` | 연결 종료·Vision 장애 처리 추가 |
| `jetson/vision_result.py`, `jetson/yolo/vision_server.py` | 기존 VisionClient와 YOLO HTTP 서비스 연결; 기존 Web/MQTT payload 유지 |
| `jetson/Dockerfile.game-runtime`, `.dockerignore`, `requirements-runtime.txt`, `compose.runtime.yaml`, `.env.example` | CPU 런타임에 AI 코드/requests 및 호스트 접근 설정 |
| `jetson/verification/test_nano_ai.py` | 실물 런타임의 게임 코어를 가상 Nano·가상 LLM/YOLO와 연결하는 테스트 |

실행한 검증(이 파일을 제작한 환경):

- `python -m pytest -q`: 기존 39개 통과.
- `python jetson/verification/test_nano_ai.py`: 신규 20개 통과. 실제 GameSession/AIEventBridge/Guard/SQLite/BLE 코덱과 가상 장치, HTTP 테스트 서버 이용. GPU 정확도 검증 아님.
- `python jetson/verification/test_ai_bridge.py`: 기존 17개 통과.
- `python jetson/verification/test_vision_input.py`: 기존 4개 통과.
- `python llm/tests/test_guard.py`: 자체 검증 통과.
- 최신 main에 다시 맞춘 뒤 `bleak`을 설치하고 전체 `jetson/verification`을 실행: 60개 통과(기존 `test_runtime.py`, 팀원의 `test_pi_mqtt.py` 포함). `simulator/verification` 21개, `arduino/verification/jetson_contract.py` 통과. 가상 D-Bus의 `verify_bluez_dbus.py` 통과.
- `docker compose config`: `compose.nano.yaml`, `compose.pi-demo.yaml` 두 오버레이 모두 통과. Dockerfile이 복사하는 파일만 모은 상태에서 `jetson.game_runtime`, `AIEventBridge`, `LLMRuntime(exp03)` import 통과, 이미지의 Python 3.10 문법 검사 통과.
- Docker 엔진과 실제 BLE/카메라/Jetson GPU가 없어 이미지 빌드·실기 검증은 못 했다. `arduino/verification/virtual_deployment.py`는 TFT 자산 빌드(`arduino/build/tft-assets`)가 필요해 실행하지 못했다(패치 전 main도 같음).

실제 모델/엔진/비밀번호/운영 DB는 배포 환경에서 준비한다. AI 모델의 재학습이나 기존 데이터/평가 결과 수정은 필요 없다.
