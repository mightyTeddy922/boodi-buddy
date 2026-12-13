# Simulator MQTT Compose

- 목적과 범위는 로컬 개발 PC에서 독립 MQTT 브로커를 실행하는 것이다.
- 근거는 [Simulator](../../components/simulator.md), [Docker](../../guidelines/docker.md), [보안](../../guidelines/security.md), [MQTT 규격](../../specifications/mqtt-protocol.md)이다. [Raspberry Pi 계획](../progress/raspberry-pi-mqtt-compose.md)의 공개 설정을 재사용한다.
- [x] 로컬 전용 리스너와 Simulator 전용 자격 증명·데이터 경로를 구성한다.
- [x] TCP·WebSocket, 인증과 ACL, 재생성 후 retained 메시지 보존을 검증한다.
- [x] 별도 저장 경로에 백업을 복원하고 retained 메시지를 확인한다.

## 검증 결과

ARM64 Docker 환경에서 Mosquitto 2.0.23과 Docker Compose 5.8.1로 구성 검사 및 기동을 통과했다. MQTT 3.1.1 TCP 발행과 WebSocket 구독, 익명 연결 거절, 웹 계정 발행 거절, 컨테이너 삭제·재생성 후 retained 메시지 보존을 확인했다.

로컬 브로커의 실행 절차를 문서화했다. 정상 종료 후 보존한 DB 파일을 별도 데이터 경로로 복원하고 WebSocket에서 retained 메시지를 조회했다. [실행 절차](../../../simulator/README.md).
