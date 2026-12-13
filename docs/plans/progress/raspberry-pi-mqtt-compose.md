# Raspberry Pi MQTT Compose

- 목적과 범위는 Raspberry Pi에서 인증된 MQTT TCP와 WebSocket 브로커를 독립적으로 실행하는 것이다.
- 근거는 [Raspberry Pi](../../components/raspberry-pi.md), [Docker](../../guidelines/docker.md), [보안](../../guidelines/security.md), [MQTT 규격](../../specifications/mqtt-protocol.md)이다. [Simulator 계획](../completed/simulator-mqtt-compose.md)과 공개 설정을 공유한다.
- [x] Compose, 읽기 전용 설정 및 자격 증명, 환경별 로컬 데이터 저장소를 구성한다.
- [x] TCP·WebSocket, 인증과 ACL, 컨테이너 재생성 후 retained 메시지 보존을 확인한다.
- [ ] Raspberry Pi 실기에서 ARM64 이미지, 파일 권한, 신뢰망 리스너 및 호스트 재부팅 이후 복구를 확인한다.
- 검증 결과와 변경 사항은 이 문서에 기록한다. 실기 검증까지 통과하면 완료한다.

## 검증 결과

ARM64 Docker 환경에서 Mosquitto 2.0.23과 Docker Compose 5.8.1로 구성 검사 및 기동을 통과했다. MQTT 3.1.1 TCP 발행과 WebSocket 구독, 익명 연결 거절, 웹 계정 발행 거절, 컨테이너 삭제·재생성 후 retained 메시지 보존을 확인했다.

이미지 매니페스트에 Linux ARM64가 포함된다. 실제 Pi의 LAN 바인딩·권한·재부팅 및 백업 복원은 실기 확인 대상이다. [실행 절차](../../../raspberry-pi/README.md).

포트 매핑은 긴 문법으로 바꿨다. Compose 구성 출력에서 지정 호스트 주소와 TCP 1883·9001 매핑이 기존과 동일함을 확인했다.
