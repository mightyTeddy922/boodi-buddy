# 웹 명령 접수와 결과 조회

[Web](../../components/web.md)과 [Jetson](../../components/jetson.md)의 [실물 연동 계획 2절](../requested/jetson-final-integration.md)을 진행한다. 동일 요청을 한 번만 저장하고 MQTT를 놓쳐도 인증된 사용자가 결과를 확인할 수 있게 한다.

## 범위와 결정

- [기존 명령 처리기](../progress/jetson-command-processor.md)의 동기 실행을 [내부 접수 계약](../../specifications/jetson-web-data.md)으로 교체한다. 합의한 대기 상한은 20건이며 커밋 후 새 event_id만 알린다.
- Web은 인증·CSRF 검증과 내부 HTTP 전달, Jetson은 접수와 읽기 전용 조회를 담당한다. Nano 실행 구성에서 전용 내부망을 연결한다. DB 스키마와 MQTT 토픽은 유지한다.
- 서버 기동·종료, 세션의 대기열 복구와 순차 실행, LLM·BLE·결과 저장 및 발행은 [런타임 담당](../progress/jetson-game-runtime.md)의 작업이다. 세 런타임 파일은 변경하지 않는다.
- [REST §7~9](../../specifications/restful-api.md) · [테이블](../../specifications/table-definition.md) · [MQTT](../../specifications/mqtt-protocol.md) · [보안](../../guidelines/security.md) · [SQLite](../../guidelines/sqlite.md) · [Python](../../guidelines/python.md) · [Docker](../../guidelines/docker.md) · [로그](../../guidelines/logging.md)

## 체크리스트 및 완료 기준

- [x] Jetson 접수 트랜잭션, 커밋 후 알림과 Flask 전달을 구현한다.
- [x] 임시 DB에서 동일·충돌·삭제 ID, 동시 접수, 상한과 장애, 커밋 후 조회를 검증한다.
- [x] 인증과 CSRF 거절, 입력 오류, 202·409·503, 활성 펫의 대기·실행·최종 결과 및 미존재 404를 검증한다.
- [x] 두 Nano Compose 구성을 확인하고 회귀 검사를 실행한다.
- [ ] AI 담당 통합 후 실물에서 동일 요청 단일 실행 및 MQTT와 GET 일치, 응답 유실을 확인한다.

## 검증과 미해결 사항

2026-12-13, `be66eb2` 기반 작업 브랜치에서 검증했다. Windows에서는 Linux 전용 D-Bus와 인증 파일 하드링크 제약이 있어 전체 검사는 WSL Ubuntu 22.04, Python 3.10.12, `APP_ENV=test`에서 실행했다. 조회용 파일 URI는 Windows에서도 절대 경로를 사용하도록 했다.

| 검사 | 결과 |
| --- | --- |
| `PYTHONPATH=simulator:. python3 -m unittest discover -s jetson/verification -b` | 76건 통과. 별도 임시 DB에 DDL과 개발·운영 시드를 각각 적용했다. 같은 ID 6건 동시 전송 시 저장과 알림은 각 1회였다. 마지막 한 자리 경쟁은 202와 503 한 건씩이었다. 삽입 실패는 롤백했고 알림 유실 시에는 접수를 보존했다. |
| `PYTHONPATH=web:. python3 -m unittest discover -s web/verification -b` | 12건 통과. Flask와 루프백 접수·조회 서버로 인증, CSRF, 거절과 재조회 응답을 확인했다. 실행 중·최종 상태는 임시 DB로 재현했다. |
| [웹 검증](../../../web/verification/README.md) | Chrome 158.0.8127.108 헤드리스에서 로컬 정적 파일과 가상 API로 dashboard.js, llm-display.js, chat-result.js 통과. MQTT 결과가 POST보다 먼저 도착해도 조회한 최종 표시를 유지했다. |
| `docker compose config --format json` | Web 기본·Pi·Simulator와 런타임 Nano·Pi 구성 5개 확인. 내부망 이름과 별칭이 일치하고 런타임 포트 공개가 없다. Docker 엔진 미기동으로 이미지 빌드와 실제 컨테이너 간 통신은 미검증이다. |

기존 AI 브리지의 실패 보고와 GET 본문이 같은지 발행 콜백으로 대조했다. 신규 대기 행의 실제 소비, 재시작 복구, 실물 Nano·LLM 및 Pi 브로커를 거치는 결과 수신은 AI 담당 연동 후 확인한다. 서버가 기동되지 않은 현재 구성에서는 신규 접수가 503을 반환한다.
