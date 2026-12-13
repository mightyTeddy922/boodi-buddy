# Simulator 게임 처리와 MQTT 발행

- 사용자가 요청한 통합 실행 모드에서 Simulator가 가상 센서와 Jetson 게임 처리 역할을 함께 실행한다. [Simulator](../../components/simulator.md), [게임 규칙](../../specifications/game-rules.md), [BLE](../../specifications/ble-protocol.md), [MQTT](../../specifications/mqtt-protocol.md), [테이블 정의](../../specifications/table-definition.md)를 따른다.
- [x] 가상 온습도와 인식 입력을 검증하고 깨어 있을 때 흔들기 놀이 명령을 보낸다. 산책 요약을 트랜잭션으로 정산해 체력과 이력을 함께 저장한 뒤 WALK_ACK를 보낸다.
- [x] 개발 Mosquitto에 기존 인증·토픽으로 연결 상태, 온습도, 인식 결과, 산책 정산, 펫 상태를 발행한다. Paho MQTT 2.1.0을 사용한다.
- [x] 제어판 단위 테스트 8개와 격리 SQLite·Mosquitto 통합 검증을 통과했다. DB 잠금 실패와 재전송, ACK 실패 후 중복 정산 방지, QoS 및 Retain, 브로커 중단 중 정산, 복구 시 최신 펫 상태, 정상 종료 오프라인과 Last Will, 익명 접속과 읽기 계정 발행 거절을 확인했다.
- [x] 웹과 동일한 개발 DB를 읽는 개발 모드를 15013번에서 실행하고 11884번 TCP 및 19002번 WebSocket 개발 브로커를 구성했다. 통합 테스트의 산책 정산은 격리 DB에서 수행했다.
- LLM 판단·채팅 및 웹 MQTT 구독은 기존 연동 계획에 남긴다. 장치 패킷 단독 검증용 실행 방식도 유지한다.
