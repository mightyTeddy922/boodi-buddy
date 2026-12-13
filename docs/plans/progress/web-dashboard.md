# Web 대시보드

- 컴포넌트와 목적은 Web의 로그인, 상태·이력 조회, 자연어 요청·결과 및 실시간 갱신이다. 선행 계획은 [Web 배포](../completed/web-compose-deployment.md)와 [Jetson Compose](../progress/jetson-compose.md)다.
- 근거는 [Web](../../components/web.md), [REST](../../specifications/restful-api.md), [MQTT](../../specifications/mqtt-protocol.md), [HTML](../../guidelines/html.md), [CSS](../../guidelines/css.md), [JavaScript](../../guidelines/javascript.md), [UI](../../guidelines/ui-design.md), [보안](../../guidelines/security.md), [로깅](../../guidelines/logging.md)이다.
- [x] Web 범위에서 인증 UI, 조회와 요청 결과를 CSR로 구현한다. 서버 인증이나 게임 처리 대신 브라우저 검증 환경에서 HTTP 응답을 대체한다.
- [x] 테스트 응답으로 로그인·실패·401, CSRF 헤더, 202와 최종 결과, 보호 데이터 정리, 안전한 문자열 출력, 모바일 폭을 검증한다.
- [x] Paho 1.1.0을 Web 정적 파일로 제공하고, 실제 Flask 인증·Mosquitto·격리 SQLite에서 브라우저 MQTT 자동 갱신을 검증했다.
- [ ] Jetson 게임 실행 작업자를 연결하고 채팅 결과와 로그를 통합 검증한다.
- [x] 수동 결과 확인 버튼을 제거했다. MQTT 결과 알림이 없을 때도 같은 요청 ID로 순차 조회하고 종료·로그아웃 시 중단한다.
- Jetson API와 브라우저 MQTT 연동이 실제 환경에서도 검증되고 원본 리소스와 UI가 대조되면 완료한다.

## 변경 사항과 검증

- 웹 서비스만 재배포한 뒤 Chromium 검사 5종을 통과했다. 가상 MQTT 결과가 접수 응답보다 먼저 도착한 경우, 알림 없이 HTTP 202에서 최종 결과로 넘어간 경우, 결과 표시 후 전송 재활성화를 확인했다. 별도 SQLite와 가상 BLE를 연결한 브라우저에서도 음식 미인식 및 먹기 성공 결과를 추가 클릭 없이 확인했다.

- Flask가 제공하는 HTML을 CSR 대시보드로 교체했다. 공통 AJAX는 동일 출처에서만 요청하고 HTTP 리다이렉트를 거절한다. 요청 시간 제한은 화면의 대기를 끊기 위한 10초로 두었다. 요청 접수 여부가 불확실하면 같은 ID를 조회할 수 있게 한다.
- 로그인과 보호 API 호출, 상태 및 이력 갱신, 채팅 요청 접수 및 결과 조회를 구현했다. 결과는 원래 요청 ID로 자동 확인한다. 서버 API 경로, 응답 형식, MQTT 토픽 및 DB 스키마는 기존 명세를 참조한다.
- SQLite MCP로 개발 DB의 펫 1건과 산책 이력 2건을 조회했다. 개발 시드의 산책 ID는 `dev-walk-*` 형식이므로 MQTT의 16자리 16진 ID로 간주하지 않는다. Playwright의 테스트 응답에는 명세의 형식에 맞춘 산책 ID를 사용했다.
- `web/verification/dashboard.js`는 로컬 Compose의 실제 HTML·CSS·JavaScript를 사용하고 API 요청만 가로챈다. Playwright MCP에서 이 파일을 실행해 로그인 실패와 성공, CSRF 헤더와 403 안내, 202와 동일 ID 조회, 미확인 결과, 이력 중복 제거, 문자열 출력, 로그아웃 및 보호 API 401을 확인한다. 화면은 390px과 1280px에서 확인한다. 브라우저 가상 응답으로 서버 인증이나 게임 실행을 검증한 것으로 간주하지 않는다.
- 캐릭터 원본의 Drive 링크는 현재 도구에서 조회할 수 없었다. 승인된 캐릭터 파일을 확보할 때까지 화면에는 이름과 상태를 표시한다.
- MQTT MCP의 임시 브로커에서 접속·구독·발행 도구는 성공을 반환했으나 브로커 상태는 중지로 표시되었고 수신 목록은 비어 있었다. 브라우저 MQTT 인증·수신·재연결, 운영 환경 로그 설정과 JSONL 검증은 남아 있다.

세션·로그인·로그아웃의 실제 Flask 구현과 검증은 [Jetson Web 인증](../completed/jetson-web-auth.md)에 기록한다.

[최초 설정과 게임 데이터 연결](../completed/web-first-run-and-game-data.md)에서 실제 SQLite 상태·이력 조회와 3종 원본 스프라이트 확보·표시를 검증했다.
