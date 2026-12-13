# Nano 시연용 Raspberry Pi MQTT

## 목적과 범위

[실물 Nano](../../../arduino/nano-game/README.md)에서 팀 전용망의 [시연 브로커](../../../raspberry-pi/demo/mos.conf)를 선택해 Jetson과 웹이 같은 주소로 연결되게 한다. [MQTT 메시지 계약](../../specifications/mqtt-protocol.md)과 [웹 세션 계약](../../specifications/restful-api.md)을 따른다. 기존 개발 브로커와 운영 인증은 유지한다.

## 완료 기준 및 검증

- [x] 시연 브로커 주소를 공유하고 개발용 실행 명령으로만 활성화한다.
- [x] 개발 계정 비밀번호가 시연망으로 나가지 않고 운영 환경에서는 시연 옵션이 거부되는지 검사한다.
- [x] Docker Compose 실행 설정과 발행·브라우저 수신을 확인한다.
- [x] 개발 환경 복귀 방법, 시험 결과와 한계를 기록한다.

## 결과

- [실행과 복귀](../../../jetson/README.md#팀-전용망에서-raspberry-pi-mqtt-사용)를 문서화했다. Compose config로 두 프로젝트의 Pi 주소와 발행 계정 파일 제외를 확인했다.
- unittest discover로 Jetson 40건, Web 7건, Simulator 21건을 통과했다. 비로그인, 주소 불일치, 운영 환경 거부, 기존 계정 인증을 포함한다.
- 실물 환경에서 Pi 경유 DHT11 메시지 3건을 브라우저에서 수신했다. 별도로 새 익명 구독 코드로 Chromium에서 펫 상태와 시스템 상태를 수신했다. 시연 실행 스크립트로 실물 컨테이너 전체를 재기동하는 시험은 남아 있다.
