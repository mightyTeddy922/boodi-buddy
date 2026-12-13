# Simulator ACTION 웹 행동 이력

- 게임 모드에서 가상 Jetson ACTION의 실행 결과를 [게임 이벤트 이력](../../specifications/table-definition.md#42-game_events--게임-이벤트-이력)에 저장하고 [MQTT 행동 보고](../../specifications/mqtt-protocol.md#35-boodichatout)로 웹에 알린다.
- [x] 성공 ACK, 실패 ACK, ACK 유실을 기존 게임 이벤트 이력에 기록한다. 재전송은 동일 명령의 이력 한 건을 유지하고 미확인 상태를 확인된 결과로 갱신한다.
- [x] 격리 SQLite와 Mosquitto를 사용한 실제 브라우저에서 완료·실패·미확인 표시와 새로고침 없는 이력 갱신, 재전송 후 이벤트 ID 유지를 확인했다. 단위 테스트 8개가 통과했다.
- [x] 실행 중인 개발 Web과 시뮬레이터에 반영했다. 시뮬레이터 재생성으로 메모리 이벤트 로그는 초기화됐으며 개발 DB는 보존됐다.
