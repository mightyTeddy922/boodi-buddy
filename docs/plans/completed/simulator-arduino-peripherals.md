# Simulator Arduino 주변 장치

[Arduino 요구사항](../../components/arduino.md#4-기능-요구사항), [Simulator](../../components/simulator.md#5-웹-제어판-및-조작-방식), [BLE](../../specifications/ble-protocol.md), [게임 규칙](../../specifications/game-rules.md#5-gps-산책), [TFT 가이드](../../guidelines/ui-design.md#5-arduino-tft-ui)를 기준으로 로컬 제어판을 확장한다.

- [x] GPS 센서 샘플을 유효한 교내 위치, 교외 위치, 수신 실패로 재현한다. 산책 중 유효 초와 등록 방문지를 집계해 기존 산책 요약으로 전송한다.
- [x] TFT에 캐릭터, 상태 막대, 현재 메뉴, 기본 화면 우선순위와 일회성 동작을 표시한다. 기존 프로젝트 캐릭터 그림을 사용하며 LED 색상과 부저 출력 종류를 표시한다.
- [x] 단위 테스트 8개와 390px Playwright 검증을 통과했다. 오프라인 GPS 입력, 유효 시간 절삭, 미등록 지점 거절, 재전송과 ACK, 실패·유실 명령 및 TFT 복귀를 검증했다. 사용법과 내부 API 문서를 갱신했다.
- [x] 개발 제어판은 기존 15010번 인스턴스와 분리해 15012번에서 실행하고 HTTP로 화면과 상태 응답을 확인했다. 별도 인스턴스의 방문 코드 1은 검증용 허용 코드이며 실제 좌표는 사용하지 않았다.
- 실좌표의 지오펜스, 펌웨어 프레임·출력 타이밍, 실물 장비 및 실제 게임 엔진 연동은 각 기존 명세와 [후속 연동 계획](../requested/simulator-game-engine-integration.md)을 따른다.
