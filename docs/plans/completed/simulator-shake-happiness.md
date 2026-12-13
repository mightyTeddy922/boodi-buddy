# Simulator 흔들기 행복도 상승

- 컴포넌트는 Simulator의 가상 Jetson 게임 모드다. 깨어 있는 활성 펫에 유효한 흔들기 1회당 행복도 5점을 반영한다.
- [게임 규칙](../../specifications/game-rules.md), [Simulator](../../components/simulator.md), [사용법](../../specifications/simulator-usage.md), [BLE](../../specifications/ble-protocol.md), [SQLite](../../guidelines/sqlite.md)를 따른다.
- [x] 명세를 갱신하고 개발 DB에 행복도를 저장한다. 기존 MQTT 펫 상태와 가상 TFT STATE로 갱신한다.
- [x] 격리 개발 DB에서 정상 상승, 100점 상한, 수면·단절, ACK 실패·유실, 명령 재전송 및 수동 동작을 검증했다. Python 3.10에서 제어판 테스트 11개가 통과했다.
- [x] 격리된 SQLite·인증 Mosquitto 통합 테스트로 50점에서 55점 상승, MQTT 펫 상태 발행, 가상 TFT 반영 및 재전송 시 추가 상승 방지를 확인했다.
- [x] 로거 초기화, 숫자 타입 좁히기, 반환 타입 표기를 정리했다. 변경한 구현 및 검증 파일의 Ruff 검사와 구현 파일 두 개의 mypy strict 검사를 통과했다.
- 완료 기준은 격리 개발 DB와 가상 제어판에서 규칙을 재현하고 기존 Simulator 검증을 통과하며 필요한 정적 검사를 수행하는 것이다.
- 실제 Jetson에 게임 이벤트 처리 진입점이 없어 실물에서의 행복도 반영은 미검증이다. [별도 연동 계획](../requested/simulator-game-engine-integration.md)에서 진행한다.
