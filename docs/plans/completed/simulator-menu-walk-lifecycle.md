# Simulator 산책 메뉴 시작·종료와 화면 동기화

Arduino 메뉴에서 산책을 시작하고 종료를 선택했을 때만 유효 시간을 입력한다. 웹과 가상 TFT는 정산 전 산책 중 상태를 표시한다. [Simulator](../../components/simulator.md), [BLE](../../specifications/ble-protocol.md), [MQTT](../../specifications/mqtt-protocol.md#36-boodisystemstatus), [게임 규칙](../../specifications/game-rules.md#5-gps-산책)을 따른다.

- [x] 시작과 종료를 나누고 기존 요약·정산·재전송을 재사용했다. 시간은 종료 메뉴에서 입력한다.
- [x] Simulator가 기존 retained 토픽에 산책 상태를 발행한다. 격리 브라우저에서 TFT 걷기, 웹 걷기 반복, 새로고침 후 유지, 종료 후 두 화면의 걷기 표시 해제를 확인했다.
- [x] Simulator 단위 테스트 13건 통과. 브라우저에서 온라인 6분 산책의 체력 50→56, 오프라인 3분 종료와 재전송 후 56→59 및 이력을 확인했다.
- [x] 개발 Simulator 5100번과 Web 5000번을 갱신하고 새 메뉴와 걷기 코드가 제공되는 것을 확인했다.
