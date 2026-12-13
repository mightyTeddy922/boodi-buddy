# Simulator 재우기·깨우기 메뉴와 행복도

- Simulator 게임 실행 모드에서 Arduino 메뉴로 재우고 깨운다. 수면 중에는 깨우기만 선택할 수 있다.
- 깨어날 때 완료한 수면 10분마다 행복도 1점(최대 100점)을 반영한다. 가상 제어판에서 수면 시간을 분 단위로 입력해 검증한다.
- [게임 규칙](../../specifications/game-rules.md), [BLE](../../specifications/ble-protocol.md), [테이블 정의](../../specifications/table-definition.md), [Simulator 사용법](../../specifications/simulator-usage.md), [보안](../../guidelines/security.md)을 따른다.
- [x] 기존 이벤트 테이블을 사용해 수면 시작을 기록하고, 깨우기 정산 결과를 STATE와 MQTT로 동기화했다.
- [x] 제어판 테스트 14개를 통과했다. 격리 DB에서 9분·10분·25분, 상한, 실제 경과, 재시작 후 정산, 중복 깨우기, 연결 해제, STATE 실패 후 재연결, 산책 충돌과 잘못된 입력을 검증했다. 개발 및 운영 시드의 SQLite 무결성 검사와 Ruff·mypy strict·JavaScript 구문 검사를 통과했다.
- [x] Chrome에서 격리 SQLite·Mosquitto·Flask 통합 검증을 실행했다. 수면 중 깨우기만 선택할 수 있었고, 25분으로 깨우면 웹과 가상 TFT의 행복도가 65점에서 67점으로 갱신됐다.
- [x] 개발 Simulator의 5100번 포트에 반영했고 HTML, JavaScript 및 게임 모드 응답을 확인했다. 기존 개발 DB를 그대로 연결했으며 재생성 시 제어판의 메모리 로그가 초기화됐다.
- 완료 기준은 게임 모드에서 수면 상태와 보상이 한 번만 반영되고 위 검증을 통과하는 것이다. 실제 Arduino 및 Jetson 게임 엔진은 [연동 계획](../requested/simulator-game-engine-integration.md)에서 다룬다.
