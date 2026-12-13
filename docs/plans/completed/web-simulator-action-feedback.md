# Web 가상 Jetson 동작 표시

- Web 대시보드에서 가상 Jetson ACTION의 성공 결과를 캐릭터 동작으로 표시하고, 연속 발송 및 MQTT 알림 누락 시에도 인증된 이력에서 결과를 확인한다.
- [Web](../../components/web.md), [UI 디자인](../../guidelines/ui-design.md#42-캐릭터-동작-및-상태-표시), [MQTT](../../specifications/mqtt-protocol.md#35-boodichatout), [Simulator 사용법](../../specifications/simulator-usage.md)을 따른다.
- [x] 기존 동작 보고와 스프라이트를 연결하고, 활성 펫의 성공 ACTION을 순서대로 한 번씩 재생한다. 로그인한 대시보드를 보고 있으면 5초 간격의 인증된 HTTP 조회로 MQTT 알림 누락을 보완한다.
- [x] 격리 SQLite와 Mosquitto의 실제 Chrome 통합 검증에서 먹기·놀기 표시, ACK 실패 이력, 미확인에서 성공으로 갱신, 연속 신남·걷기 재생, MQTT 차단 시 복구 및 캐릭터별 이력을 확인했다. 기존 대시보드 브라우저 검증과 JavaScript 구문 검사도 통과했다.
- [x] 로컬 개발 Web을 재생성했고, 5000번 포트에서 제공하는 JavaScript와 CSS가 수정한 파일과 일치함을 확인했다. 검증용 행동 입력은 격리 DB에서 수행했다.
- 완료 기준은 인증된 이력을 근거로 기존 동작과 상태를 보존하면서 자동 갱신과 재생을 검증하는 것이다.
