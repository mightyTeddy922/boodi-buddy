# AI 통합 수정본 (2026-12-13, 팀 검토용)

> 후속 Nano 실물 런타임 패치: [Nano AI 실행 가이드](NANO_AI_RUNBOOK.md). 아래는 최초 AI/시뮬레이터 통합 기록이며, 이후 실물 GameSession의 선택형 AI 연결 코드가 추가되었다.

## 기준과 적용 범위

제공받은 `boodi-buddy-main.zip`을 기준으로 한다. `feat/web-simulator-integration`의 공통 웹/가상 장치/DB 소스는 main과 동일했고, `feat/hardware-ble-diagnostics`의 `hardware/ble-diagnostics/`도 main에 이미 들어 있다. 브랜치 전체를 덮어쓰지 않았다. 사용자가 제공한 최신 `boodi-buddy_LLM_FINAL(1).zip`의 LLM 코드/데이터와 YOLO를 추가했다. 학습 결과 폴더, GGUF, TensorRT 엔진, 운영 DB는 포함하지 않는다.

**실물 통합은 미완료:** main의 `firmware/boodi/`와 `edge/`는 Arduino Uno USB 시리얼(체크섬, FACE/LED/SND, 별도 상태/교배 규칙)이며, `simulator/ble_codec.py`는 Nano BLE 바이너리 계약의 가상 구현이다. `hardware/ble-diagnostics/`는 진단용이다. 둘은 동일 프로토콜이 아니고 최종 BLE 게임 펌웨어 및 Jetson의 실제 이벤트 큐/전송 모듈은 제공되지 않았다. 따라서 기존 펌웨어/edge, MQTT 브로커, 웹 인증 및 REST, DB 스키마와 기본 시뮬레이터 기능은 바꾸지 않았다. 이 통합본은 바이너리 시뮬레이터 계약에 맞춘 선택형 연결이다. 실제 하드웨어가 어느 프로토콜을 쓰는지 팀과 확정할 것.

## 1. 변경 코드

| 파일 | 처리 |
|---|---|
| `jetson/ai_bridge.py` | 팀 DB → LLM 입력, Runtime/Guard, 바이너리 ACTION/STATE 매핑, ACK 상태별 DB 기록, 중복 차단, MQTT 결과 발행 콜백 |
| `simulator/control.py`, `simulator/app.py` | `SIM_AI_ENABLED=1`인 네이티브 시뮬레이터의 먹이기 경로에만 실제 LLM 연결. 기본값은 원래 팀 코드 |
| `tools/ai_sim_demo.py` | 모델/하드웨어 없이 Guard-only 실행 또는 로컬 실제 llama-server + 가상 Arduino 시험 |
| `jetson/verification/test_ai_bridge.py` | 실제 팀 DB DDL/seed, 가상 장치 코덱 및 ACK 테스트 |
| `jetson/yolo/vision.py`, `tools/laptop_cam_server.py` | 동일 캡처 중복 투표 방지, 오래된 캡처 차단, 신뢰도 경계 보존, 카메라 서버 기본 로컬 바인딩 |
| `jetson/verification/test_vision_input.py` | YOLO 모델 없이 프레임 중복/신뢰도 확인 |

LLM 노트북, 프롬프트, 데이터, Guard/Runtime 등 기존 `llm/` Python 실행 코드는 그대로 보존한다. 모델 기본 선택은 exp01. 기존 `docs/interface.md`의 3~4절을 AI 계약으로 참고하고, 이 통합본의 바이너리 규격은 `docs/specifications/ble-protocol.md`를 따른다. 기존 문자열 BLE 예시는 이 연결에 사용하지 않는다.

## 2. DB/입력 변환

- `sangsang_bugi → boogi`, `nyangi → nyangi`, `sangjji → sangjji`.
- `traits_json.activity → traits.active`, `pickiness → grumpy`, `liked_foods → likes`, `disliked_foods → dislikes`, `appetite` 유지.
- DB `sleeping` 정수 0/1을 bool로 변환. 모델용 `adult`, `intimacy`는 DB에 없어 null. 인물 검출 정보를 얻지 못한 경우 person=null. 이는 실제 학습 데이터 분포와 다를 수 있으므로 실측 필요.
- `(temperature,humidity)` → `env.temp`, `env.humidity`. 없는 환경 정보는 null (임의 기본값 없음). 음식 인식 값은 `FoodVision`의 food/conf/person만 전달; latency_ms는 모델에 전달하지 않음.
- 산책은 팀 엔진이 이미 정산한 결과에 `pre_walk_energy`(정산 전 체력)를 넘긴다. `place_ids → places`. 회복량 재정산 금지. 현재 팀 등록 지점은 `statue`만; `spot2`/`spot3`는 실제 운영 등록 전 사용하지 않음.
- 기존 시뮬레이터 임시 먹이 판단(신뢰도 0.8/포만감 80/수면 무조건 거절)을 AI 먹이기 경로에서 다시 실행하지 않는다. Guard의 0.5 기준 및 복합 규칙을 적용한다. 실제 팀 채택은 합의 필요. 먹이 보상은 팀의 +20/최대 100, 수면 해제는 기존 10분당 행복도 +1/최대 100. 산책 중 먹이·수면 전환은 보수적으로 차단(안전 가정; 팀과 확인).

## 3. 바이너리 변환 (제안, 실제 하드웨어 합의 전 기본 엄격 모드)

`binary_action(call, allow_degraded=False)`에서 미지원 표현은 차단한다. **가상 시연에서 축소 표현을 테스트할 때만** `--allow-degraded` 또는 `SIM_AI_ALLOW_DEGRADED=1`을 명시한다. LLM 함수 정의/학습 정답은 변경하지 않는다.

| 함수 | ACTION `(animation_id,led_id,sound_id)` |
|---|---|
| feed | (3,1,1) |
| set_sleep(true) | (4,0,0), 뒤이어 STATE(sleeping=1) ACK |
| set_sleep(false)/wake_before | (0,0,0), 뒤이어 STATE(sleeping=0) ACK |
| get_status | 장치 제어 없음, 상태 대사만 |
| react | idle=0, happy=1, hungry=2, refuse=5, play=6 |

색 off=0, green=1, red=2. 다른 색은 축소 허용 시 거절/배고픔/경고는 red, 기쁨/놀이 green, 나머지 off. slow/fast 점멸은 바이너리 필드가 없으므로 지속 출력으로 축소; happy 소리는 대체하지 않고 끔, refuse/warn은 공통 경고음 2. 모든 축소 내역은 `mapping_losses` 기록. 하드웨어에서 실제 8색·점멸·효과음 지원이 확정되면 매핑 확장할 것. 모델 정확도 지표에 축소 매핑을 정답/오답으로 섞지 않는다.

## 4. 실행 상태 및 ACK

- `run_event`는 먼저 SQLite `game_events`에 event_id/request_id를 예약(processing)한다. 이미 존재하는 이벤트는 재실행하지 않는다. 단일 이벤트 큐/단일 DB 작성자 전제. 기존 운영 DB에서 별도 엔진과 동시에 쓰지 않는다.
- 실제 전송 구현은 `send(code,args)` → `"success" | "failed" | "unknown"` 또는 `{"status": ..., "cmd_id": int}`. GATT Write 응답이 아닌 동일 cmd_id의 EXEC_ACK를 확인해야 한다. 실제 전송, ID 발급, 재연결 및 안전한 재시도는 전송 담당 책임. 가상 제어판은 같은 바이트로 최대 1회 재시도 후 unknown, AI 명령의 수동 재전송을 막는다. 재시작 중 processing/unknown은 자동 재실행하지 말고 실기 결과/DB를 확인한다.
- 깨우기 필요 시 ACTION idle → STATE awake → 두 ACK 확인 후 먹이 ACTION. 두 단계 중 실패하면 먹이 명령 중단, 성공 대사 없음. 먹기 ACTION 성공 후 +20과 실제 호출 기록을 커밋하고 확정 상태 STATE를 전송한다. STATE 실패 시 이미 확정된 포만감을 되돌리지 않으나 최종 실패/unknown으로 기록하고 성공 대사 차단. 기상만 성공하고 먹기 실패 시 기상 상태만 저장한다.
- `execution_status` 기존 DB 값은 pending/processing/success/failed/unknown. ACK가 없으면 unknown, 명령 실패 ACK면 failed, 정상 무명령/로컬 조회는 success. Guard의 corrected는 기존 DB enum에 없으므로 DB에는 fallback, 원본 corrected는 `input_json.ai_result.validation_status`에 기록한다. 새로운 DB 컬럼이나 마이그레이션 없음.
- `function_name/function_args_json`에는 실행 확인된 호출(로컬 get_status 포함), `input_json.ai_result`에는 원본/실행 예정 함수 및 대사, Guard 이유, 단계별 transport_results, cmd_id(콜백에서 제공 시), 출력 대사 등을 유지한다. `report_text`와 캐릭터 MQTT 대사는 ACK 결과를 반영한 `output_text`만 사용한다. 웹 요청 실패에는 기존 API가 요구하는 별도의 시스템 보고(`system_report`)를 사용한다; 성공 캐릭터 대사를 재사용하지 않는다. MQTT 전송 성공은 별도 확인 필요.

## 5. 실행 (저장소 루트)

Python 3.10 이상. 기존 환경에서 requests가 없을 경우에만 설치.

```
python -m pip install requests
python llm/tests/test_guard.py
python jetson/verification/test_ai_bridge.py
python tools/ai_sim_demo.py --guard-only
python tools/ai_sim_demo.py --guard-only --sleeping --ack lost
python tools/ai_sim_demo.py --guard-only --food broccoli --allow-degraded
```

위 명령은 임시 개발 DB와 가상 Arduino에서만 실행된다. 실제 LLM 성능 평가가 아니다. 로컬 llama-server를 띄운 후 `python tools/ai_sim_demo.py --model exp01 --allow-degraded` 또는 `--model exp03`으로 실제 추론 + 가상 장치를 확인한다. alias/모델 설정 일치 필요. 모델 실행 명령은 `llm/INTEGRATION.md` 5절.

### 기존 가상 제어판에서 LLM 먹이기 시험 (선택, 네이티브 실행만)

개발용 SQLite 파일만 사용한다. 기존 DB를 덮어쓰지 않는다. 루트에서:

```
python -m pip install -r simulator/requirements.txt requests
python -c "import sqlite3,pathlib; p=pathlib.Path('ai_sim_dev.db'); assert not p.exists(); c=sqlite3.connect(p); c.executescript(pathlib.Path('docs/specifications/ddl.sql').read_text(encoding='utf-8')); c.executescript(pathlib.Path('docs/specifications/seed-dev.sql').read_text(encoding='utf-8')); c.close()"
```

PowerShell (Windows):
```
$env:APP_ENV='development'
$env:SIM_GAME_DB=(Resolve-Path ai_sim_dev.db).Path
$env:SIM_AI_ENABLED='1'
$env:SIM_AI_MODEL='exp01'
$env:SIM_AI_ALLOW_DEGRADED='1'
cd simulator
python -m flask --app app run --host 127.0.0.1 --port 5100
```
Linux: 루트에서 `export APP_ENV=development SIM_GAME_DB="$PWD/ai_sim_dev.db" SIM_AI_ENABLED=1 SIM_AI_MODEL=exp01 SIM_AI_ALLOW_DEGRADED=1`, 이후 `cd simulator; python -m flask --app app run --host 127.0.0.1 --port 5100`.

로컬 `http://127.0.0.1:5100`에서 연결 → 온습도 24/55 전송 → 가상 Vision banana/confidence 90 → 밥 주기 메뉴. 포만감 30→50, ACK 실패/유실에서는 증가하지 않는지 확인. 기본 모드로 돌아가려면 SIM_AI_ENABLED를 제거한다. 실제 llama-server는 같은 머신에 있어야 한다. 웹/Flask UI 및 Docker/MQTT 전체 실행은 이번 환경에서 미검증. 기존 Docker 구성은 변경하지 않았다.

### 네이티브 Simulator에서 YOLO 음식 인식

[YOLO 음식 인식](specifications/simulator-usage.md#yolo-음식-인식) 모드는 밥 주기 시 실제 검출 결과를 받아 기존 게임 규칙 또는 활성화된 AIEventBridge에 전달한다. [검증 기록](plans/completed/simulator-yolo-feeding.md)에서 Jetson의 FP16 측정 조건과 실물 연동 범위를 확인할 수 있다.

### 실물 엔진 연결 위치 (담당자가 호출)

```python
from jetson.ai_bridge import AIEventBridge
from jetson.yolo.vision import FoodVision, open_source
from llm.runtime import LLMRuntime

runtime = LLMRuntime()  # active/alias 일치
runtime.ensure_server()
bridge = AIEventBridge(db_path, runtime)  # 팀 승인 전 축소 매핑 차단
vision = FoodVision('jetson/yolo/work/yolo26n_fp16.engine')
cam = open_source(0)
# 기존 이벤트 큐에서 FEED 메뉴 확정마다 실행:
result = vision.wait_for_food(cam, timeout=3.0)
rec = bridge.run_event(event_id, 'food_seen', send_binary_and_wait_exec_ack,
                       environment=latest_env, vision=result, walking=is_walking,
                       publish=mqtt_publish)
```

`db_path`, `event_id`, `send_binary_and_wait_exec_ack`, `latest_env`, `is_walking`, `mqtt_publish`는 실제 엔진이 제공한다. 예시 자체가 실물 실행 프로그램은 아니다. 기존 정산 및 이벤트 저장을 이 경로와 중복 실행하지 않는다. 나머지 env_change, tick, shake, walk_return, user_command는 bridge 함수가 입력/처리 가능하지만 **기존 이벤트 큐 및 웹 POST에는 아직 연결하지 않았다.** shake +5 보상과 walk 정산은 기존 팀 엔진이 수행하며 bridge는 반복 적용하지 않는다. 웹의 request_id pending/202 접수, 인증/CSRF 및 큐의 소비는 팀 구현 필요(이미 접수한 pending row에 run_event 재호출하면 중복으로 차단됨).

## 6. 미검증 및 확인 필요

- 실제 사용 펌웨어(USB serial vs BLE binary) 및 BLE characteristic/ACK 시맨틱/재전송, LED 색/패턴/부저 변환 승인.
- 실제 운영 DB 단일 작성자, 이벤트 큐, ACK 유실/재부팅 시 처리 중 이벤트 복구, MQTT/웹 HTTP 연결.
- exp03 GGUF 및 llama-server 배포, YOLO TensorRT FP32·INT8 비교, Jetson 실물 통합. YOLO 카메라 timeout은 읽기/추론 호출 자체가 블로킹되면 정확히 3초를 보장하지 않음. 네트워크 프레임 테스트는 실제 카메라 추론 성능이 아님.
- 현재 모델/학습 결과를 포함하지 않았으며 기존 main의 USB serial 구현에 연결하지 않았다. 원본 브랜치 전체를 재작성하거나 GitHub에 PR을 생성하지 않았다.
