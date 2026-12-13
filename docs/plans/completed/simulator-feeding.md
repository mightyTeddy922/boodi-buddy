# Simulator 밥 주기와 상태 동기화

Arduino의 밥 주기 메뉴와 게임 모드의 Jetson 먹기 테스트에서 같은 가상 먹이기 흐름을 실행한다. [Simulator 통합 시나리오](../../components/simulator.md#55-최소-통합-테스트-시나리오), [게임 규칙](../../specifications/game-rules.md#3-밥-주기), [BLE](../../specifications/ble-protocol.md), [MQTT](../../specifications/mqtt-protocol.md), [테이블 정의](../../specifications/table-definition.md)를 따른다.

- [x] 가상 Vision과 환경 입력으로 승인·거절을 판단하고 실행 결과를 저장한다. 먹기 성공 ACK에서만 포만감을 변경한다.
- [x] 격리 브라우저에서 Arduino 메뉴로 포만감 30→50, Jetson 명령으로 50→70, 35°C 거절 후 70 유지를 확인했다. 웹과 TFT의 먹기 동작, 포만감, 웹 이력과 실제 DB 저장을 확인했다.
- [x] Simulator 단위 검증 12건 통과. 미검출, 낮은 신뢰도, 환경 입력 없음, 더위, 비선호, 수면, 배부름, 실행 실패 및 ACK 유실·재전송을 확인했다.
- [x] 사용법과 저장 규칙을 갱신했다. 진행 중인 산책이 없는 상태에서 Simulator 5100과 Web 5000에 반영했다.

가상 Vision 확정 기준은 80%이며 실제 카메라와 LLM 판단 검증은 실물 연동 범위다.
