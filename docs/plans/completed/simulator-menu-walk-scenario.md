# Simulator Arduino 메뉴 산책 시나리오

가상 Arduino에서 산책을 선택하면 시간을 분으로 입력하고 **메뉴 전송**으로 테스트 산책을 즉시 처리한다. [Simulator 구성](../../components/simulator.md), [산책 규칙](../../specifications/game-rules.md#5-gps-산책), [BLE 계약](../../specifications/ble-protocol.md#6-walk--산책-요약-분할-전송)을 따른다.

- [x] 산책에만 분 입력을 표시하고 기존 BLE 요약과 정산을 사용한다. 사용법과 제어 API 문서를 갱신했다.
- [x] 단위 검증 13건 통과. 범위를 벗어난 입력을 거절하고 기록 중인 GPS 산책과 전송 대기 중인 산책을 보존한다.
- [x] 격리 브라우저에서 5분 즉시 정산, 웹 및 TFT 체력 50→55, 오프라인 3분 보관과 재전송 후 웹 체력 55→58 및 이력을 확인했다.
- [x] 개발 Simulator 5100번에 적용하고 메뉴 분 입력란을 확인했다.
