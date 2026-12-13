# Simulator 가상 장치 검증 제어판

- 범위는 [Simulator](../../components/simulator.md)의 SIM-001·002·005·006·007·008에 해당하는 메모리 기반 장치·상대 피어 및 SIM-003의 Vision 입력값 구성이다. [BLE](../../specifications/ble-protocol.md) 3~7절의 바이너리 예시를 가상 검증 벡터로 사용하고, [MQTT](../../specifications/mqtt-protocol.md)의 Vision 필드를 입력 검증에 사용한다. [Python](../../guidelines/python.md), [Docker](../../guidelines/docker.md), [보안](../../guidelines/security.md), [로깅](../../guidelines/logging.md), [HTML](../../guidelines/html.md), [JavaScript](../../guidelines/javascript.md), [CSS](../../guidelines/css.md)를 따른다.
- 개발 제어판 서비스는 `control-panel`이며 기본 주소는 `http://127.0.0.1:15010/`이다. 가상 전송은 동일 Python 프로세스 안에서 event·command·walk 패킷의 바이트를 전달한다. Jetson 또는 Arduino의 무선 프로토콜 제어 권한을 사용하지 않는다.
- 제어판 내부 계약은 `GET /api/session`에서 CSRF 토큰, `GET /api/state`에서 장치 상태·이벤트 목록, `POST /api/actions`에서 조작을 처리한다. POST는 JSON과 동일 출처·CSRF를 검사한다. 입력 필드와 조작 코드는 [Simulator 실행 문서](../../../simulator/README.md)에 기록한다. 공인 게임 API 또는 MQTT 토픽에는 변경을 적용하지 않는다.
- [x] 온습도, 흔들림, 메뉴, 로컬 산책의 전송·보류·재전송을 구현한다.
- [x] ACTION·STATE·WALK_ACK 및 정상·실패·유실 ACK를 재현한다. 순서가 바뀐 산책 분할과 중복 명령을 확인한다.
- [x] 승인된 음식 식별자, 신뢰도와 지연 입력을 가상 Vision 상태로 설정한다. 실제 AI 요청과 연결되지 않은 값으로 표기한다.
- [x] BLE 예시 벡터, 단절·재전송·중복·패킷 거절을 단위 테스트하고 Compose와 Playwright에서 제어판 사용을 검증한다.
- 실제 게임 엔진 어댑터와 LLM·실물 BLE는 [후속 연동](../requested/simulator-game-engine-integration.md)에서 관리한다.

## 검증 결과

- Docker Desktop의 Python 3.10 컨테이너에서 7개 단위 테스트를 통과했다. BLE 예시 바이트, 범위 거절, 순번 순환, 산책 순서 변경·중복·충돌, 동일 명령 재시도, ACK 실패·유실 및 제어판 출처·CSRF 거절을 확인했다.
- Playwright MCP로 온습도 전송, ACK 유실 후 동일 명령 재시도 및 ACTION 1회, 오프라인 산책 보존·재전송과 WALK_ACK, Vision 설정 및 390px 화면을 확인했다.
- SQLite MCP로 검증 전후 개발 DB의 펫 상태값이 동일함을 확인했다. 브로커 Compose와 제어판이 같은 개발 프로젝트에서 독립 서비스로 실행된다.
- 현재 가상 상대 피어는 패킷을 모아 기록하며 게임 정산을 수행하지 않는다. 실제 장치 및 모델 연결은 [후속 계획](../requested/simulator-game-engine-integration.md)의 미해결 항목이다.

후속 재검증에서 격리 포트 15011의 단위 테스트 7개와 브라우저 조작을 확인했다. 실행·재현 절차는 [시뮬레이터 사용법](../../specifications/simulator-usage.md)에 기록했다.
