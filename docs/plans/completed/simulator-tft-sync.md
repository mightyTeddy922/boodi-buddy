# Simulator TFT 프레임과 상태 동기화

- [Arduino](../../components/arduino.md), [BLE STATE](../../specifications/ble-protocol.md#52-명령-코드), [게임기 화면 상태](../../specifications/game-rules.md#7-게임기-화면-및-상태-전이), [TFT 디자인](../../guidelines/ui-design.md#5-arduino-tft-ui), [보안](../../guidelines/security.md)을 따른다.
- [x] 스프라이트의 동작별 네 프레임을 한 프레임씩 표시하고, 게임 모드에서 연결·재연결·산책 정산 후 확정 상태를 STATE로 동기화한다.
- [x] 제어판 단위 테스트 8개, Playwright 프레임 크기·배고픔·수면·ACTION 복귀 검사, 격리 SQLite·웹·시뮬레이터 통합 검증을 통과했다. 산책 7분 정산 후 웹과 TFT의 체력이 50에서 57로 바뀌었다. 사용법을 갱신했다.
- [x] 진행 중인 산책이 없는 개발 게임 모드 제어판을 재생성하고 기존 연결 상태를 복원했다. 개발 SQLite 보존과 실행 중인 브라우저에서 현재 프레임 및 체력 표시를 확인했다. 재생성으로 메모리 이벤트 로그는 초기화됐다.
