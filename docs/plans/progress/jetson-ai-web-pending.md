# 실물 AI 연동: Guard 검증 모드, 실행 결과 보고(방법 B), 웹 요청 단일 실행

[작업 분담안](../requested/jetson-final-integration.md) 1번(AI 연동)과, [웹 명령 접수](web-command-intake.md)가 남긴 런타임 쪽 작업([내부 계약](../../specifications/jetson-web-data.md) 2·4·5)을 구현했다. 웹 명령 접수 브랜치(`codex/web-command-intake`) 위에 올린다.

## 최종 Function Calling 흐름 (시연 기본값)

| 단계 | 구현 |
|---|---|
| ① 함수 선택 | 1회차 LLM(`LLMRuntime.ask`): 학습 시스템 프롬프트 + 게임 상황 JSON + tools 4개 → 함수 1개와 캐릭터 대사 |
| ② 안전 장치 | `llm/guard.py` validate: 실행 가능한 판단은 규칙 정답과 달라도 유지, 실행할 수 없는 호출만 차단 |
| ③ 실행 | 기존 BLE 세션에서 Nano ACTION/STATE 전송, 실행 ACK로 성공·실패·미확인 판단 |
| ④ 상태 확정 | ACK가 확인된 단계만 DB(`pets`, `game_events`)에 반영 |
| ⑤ 보고 (방법 B) | 성공: 1회차 캐릭터 대사 + Python이 만든 실제 행동·확정 상태. 실패·ACK 유실: 시스템 문구 또는 대사 없음. 부분 실행: 확인된 결과만 |
| ⑥ 전달 | DB `report_text` 확정 후 `boodi/chat/out` MQTT, 웹 `GET /api/chat/<id>`가 같은 문장 |

강의(13주차)의 "실행 결과를 `role: tool`로 다시 보내 2회차 LLM이 보고"하는 흐름도 구현해 비교했다([실험 결과](../../../llm/results/report_variants/README.md)). exp03은 2회차에서 함수를 다시 호출하고, 캐릭터 어미·대사 품질이 떨어지며, 실패를 성공으로 보고하는 사례가 있어 시연 기본값에서 뺐다(`JETSON_AI_REPORT=0`). 2회차 경로는 `JETSON_AI_REPORT=1`로 재현할 수 있게 남겼다.

### 보고 예시

| 상황 | 보고 문장 |
|---|---|
| 먹기 성공 | `좋아하는 바나나다! 냠냠 부기~ (먹기 완료 · 포만감 30→50)` |
| 자는 중 먹기 | `하암… 바나나다! 냠냠 부기~ (잠에서 깸 · 먹기 완료 · 포만감 30→50)` |
| 배고프지만 모델이 거절 (validate 유지) | `지금은 안 먹을래 부기. (거절 반응 표시)` |
| 웹 재우기 / 깨우기 | `졸려, 잘게 부기… 쿨. (잠들기 완료)` / `하암, 잘 잤다 부기! (깨어남)` |
| 흔들기 | `흔들흔들… 기분 좋다 부기~ (기쁨 반응 표시 · 흔들기 행복도 50→55)` |
| 환경 변화 | `너무 더워… 시원한 데 없나 부기? (거절 반응 표시 · 온도 31.5℃ · 습도 55%)` |
| 산책 복귀 | `산책 즐거웠어 부기~ (기쁨 반응 표시 · 산책 정산: 교내 10분 · 체력 +25)` |
| 웹 요청 실패 / ACK 유실 | `요청을 완료하지 못했습니다.` / `기기 실행 결과를 확인하지 못했습니다.` |
| 게임기 이벤트 실패 | 대사 없음(기존 동작), `ai_result`에 원인 기록 |
| 부분 실행 (깨우기만 성공) | 대사 없음, `ai_result.confirmed_note = "확인된 결과: 잠에서 깸"` (웹 요청이면 시스템 문구 뒤에 덧붙임) |

1회차 대사가 실행된 함수와 모순되면 Guard가 학습 데이터의 검수 대사로 바꾸거나(규칙과 같은 판단) 비운다(규칙과 다른 판단). 비었을 때만 캐릭터 기본 문장을 쓴다.

## 구현한 것

| 항목 | 위치 | 요약 |
| --- | --- | --- |
| Guard 검증 모드 | `llm/guard.py` | `validate`(배포): 인식 음식과 다른 feed, 미검출·복수·저신뢰, 배부름·비선호·더위 먹기, 수면 중 반응, 상태 모순, 형식·허용 함수 위반만 차단. 서버 오류는 실행하지 않음. `strict`: 기존 규칙 보정(92.7% 평가 재현용) |
| 보고 (방법 B) | `llm/report.py` `result_note`·`confirmed_note`, `jetson/ai_bridge.py` `_finish()` | 위 표의 보고 규칙 |
| 실험용 2회차 | `llm/report.py` `report_request`, `LLMRuntime.report()` | `JETSON_AI_REPORT=1`일 때만. tool_choice none, 생각 모드 끔, 응답 검사 실패 시 방법 B 문장 |
| 흔들기 보상 전달 | `jetson/runtime_session.py` | 엔진이 반영한 흔들기 보상 전후 값을 보고에만 전달(모델 입력 아님) |
| 단일 실행 | `AIEventBridge.run_pending_event()` | `pending → processing` 조건부 UPDATE로 한 번만 선점, 접수 펫과 활성 펫이 다르면 실행 안 함, 원래 `text` 유지 |
| 세션 연결 | `jetson/runtime_session.py` | `PendingBell.ring(event_id)` = `CommandProcessor`의 `notify`. 연결 시작·알림·5초 주기에 pending을 접수 순 실행. 큐가 가득 차도 BLE를 끊지 않음 |
| 접수 서버 기동 | `jetson/game_runtime.py` `start_command_intake()` | AI 활성 시 `make_server(CommandProcessor(db, bell.ring))` 스레드 시작·종료. 바인딩 실패 시 로그만 남기고 게임은 계속(Web 503) |
| 재시작 복구 | `recover_interrupted()` | 남은 `processing`은 `unknown`으로 확정, 재실행 안 함 |
| 선택 만료 | `expire_pending()` | `JETSON_PENDING_TTL_SECONDS` > 0일 때만. 기본 0(명세대로 만료 없음) |
| 온습도 유효 시간 | `GameSession.fresh_environment()` | 마지막 ENV 수신이 오래되면 AI 입력에서 제외 |
| 설정 | `compose.runtime.yaml`, `.env.example` | `JETSON_GUARD_MODE=validate`, `JETSON_AI_REPORT=0`, `JETSON_LLM_REPORT_TIMEOUT_SECONDS`, `JETSON_ENV_MAX_AGE_SECONDS=15`, `JETSON_PENDING_TTL_SECONDS=0` |
| 이미지 | `Dockerfile.game-runtime`(+ignore) | `llm/report.py` 복사 추가 |
| 실험 | `llm/eval/report_variants.py`, `llm/results/report_variants/` | 2회차 방식 비교 스크립트와 Jetson 결과 원본 |

변경하지 않은 것: 학습 데이터, 모델 가중치, YOLO, 기존 실험 결과, 펌웨어, DB 스키마, MQTT 토픽, 웹 명령 접수·중복 방지 코드(`command_processor.py`, `web/`).

## 검증

- `PYTHONPATH=simulator:. python3 -m unittest discover -s jetson/verification -b`: 104개 통과, 3회 반복. 접수 브랜치 76 + `test_web_pending.py` 13 + `test_report_method_b.py` 15.
  - 방법 B: 정상 실행 후 1회차 대사와 DB 확정 수치 출력, MQTT·GET 같은 문장, 실패·ACK 유실 시 성공 표현 없음, 부분 실행 시 확인된 결과만, 재우기·깨우기·흔들기·환경 변화·산책 복귀 보고, validate에서 유효한 거절 유지, 같은 웹 요청 3회 전송 시 실행·발행 1회, 가짜 llama-server로 이벤트당 LLM 요청 1회(실험용을 켜면 2회).
- `PYTHONPATH=web:. python3 -m unittest discover -s web/verification -b`: 12개 통과.
- `python3 llm/tests/test_guard.py`: 통과(strict 동작 불변). `python3 llm/tests/test_validate_mode.py`: 23개 통과. validate 모드에 Dataset v3 정답 3,000건을 넣어도 바뀌는 것 0건.
- 이미지 복사 대상 파일만으로 `jetson.game_runtime`·`jetson.command_processor` import 통과, Python 3.10 문법 검사 통과.
- 미검증: Docker 내부망 실제 통신, Jetson·Nano·웹캠 실기, validate 모드의 새 평가 수치. 위 테스트는 정해 둔 모델 출력과 가상 Nano를 쓰므로 실제 장치 성공률이나 LLM 정확도가 아니다.
