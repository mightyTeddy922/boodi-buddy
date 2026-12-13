# jetson-command-processor

## 웹 접수 분리

후속 [웹 명령 접수와 결과 조회](web-command-intake.md)에서 접수와 실행을 분리했다. 현재 처리기는 [내부 계약](../../specifications/jetson-web-data.md)에 따라 저장과 알림을 담당한다. 기존 세션의 실행·복구와 실물 검증은 [게임 런타임](jetson-game-runtime.md)에서 진행한다.

아래는 PR #12의 가상 구현과 검증 이력이다. 당시의 동기 실행 및 `FakeTransport`는 현재 접수 경로에서 제거했다.

## 컴포넌트
Jetson ([jetson.md](../../components/jetson.md))

## 기능
웹 자연어 명령 처리기. 웹 `/chat` 접수(request_id, text)를 받아 LLM 판단 파이프라인
(`jetson/ai_bridge.py`의 `run_event("user_command")`)으로 처리하고, 결과를 기존 폴링 계약으로 돌려준다.

## 목적
현재 웹 `/chat` POST([web/game_api.py](../../../web/game_api.py))는 `명령 처리기가 준비되지 않았습니다`(503)를
반환하는 스텁이고, `run_event("user_command")`를 호출하는 소비자가 없다
([docs/AI_INTEGRATION_STATUS.md](../../AI_INTEGRATION_STATUS.md)의 "큐의 소비는 팀 구현 필요").
이 빈 자리를 채운다.

## 범위
- 포함: `(request_id, text)` 접수·검증·직렬화 → `run_event("user_command")` 호출, 중복 접수 차단,
  접수 응답(202). 전송(`send`)·발행(`publish`)·LLM 런타임(`bridge`)은 주입한다.
  모델·실물 없이 검증하기 위한 성공 ACK 전송기(`FakeTransport`), 선택형 HTTP 접수 핸들러.
- 제외: 실물 BLE 세션과 `send`의 결합(런타임 담당, `jetson/runtime_session.py`),
  LLM 모델 학습·배포, YOLO, 웹 `/chat` 스텁을 실제 처리기로 연결하는 배선(팀 협의 후 1줄 변경).

## 관련 문서
- [docs/specifications/ble-protocol.md](../../specifications/ble-protocol.md) — 장치 통신 단일 표준(BLE 바이너리)
- [docs/specifications/mqtt-protocol.md](../../specifications/mqtt-protocol.md) — `boodi/chat/out`(명령 응답, request_id 포함), Jetson 발행·Web 구독, 새 토픽 금지
- [docs/specifications/restful-api.md](../../specifications/restful-api.md) — `/chat` 접수·폴링 계약
- [docs/specifications/llm-interface.md](../../specifications/llm-interface.md) — user_command 입력/함수 호출
- [docs/통신규격.md](../../통신규격.md) — 구버전 초안(시리얼·`boodi/say`)을 deprecated로 정리

## 작업 체크리스트
- [x] `docs/통신규격.md` 규격 통일: 장치=BLE 표준, MQTT=mqtt-protocol.md 참조, 시리얼·`boodi/say` 구버전 표기(코드 보존)
- [x] `jetson/command_processor.py` 구현(`CommandProcessor`, `FakeTransport`, HTTP 접수 핸들러)
- [x] `jetson/verification/test_command_processor.py` 작성
- [x] 웹 `/chat` 스텁을 별도 계획에서 내부 처리기에 연결

## 검증 방법 및 결과
- 명령: `python -m unittest jetson.verification.test_command_processor -v`
- 기존 가상 Arduino(`simulator/`)·`MockRuntime`(Guard)·개발 DB(`ddl.sql`+`seed-dev.sql`)로 모델·실물 없이 검증.
- 검증 항목: 접수·검증(400), get_status 성공(장치 전송 없음), 중복 request_id 차단(런타임 재호출 없음),
  서버 오류 시 실패 접수 + `boodi/chat/out`(request_id, execution_status) 발행, HTTP 접수 왕복(202/400/404).

## 완료 기준
- 위 검증이 모두 통과한다.
- 실물/모델이 필요한 항목(실제 BLE send 결합, 모델 응답 정확도)은 가상 검증으로 대체했음을 명시한다.

## 후속 검증
- 런타임이 기존 세션에서 대기 행을 한 번만 실행하는지 통합 확인이 필요하다.
