# Simulator 기본 조작 정리

- [Simulator](../../components/simulator.md), [사용법](../../specifications/simulator-usage.md), [HTML](../../guidelines/html.md), [CSS](../../guidelines/css.md), [UI](../../guidelines/ui-design.md)와 [보안](../../guidelines/security.md)을 기준으로 기본 화면에 연결·흔들기·산책을 배치하고 진단용 조작은 접는다.
- [x] 산책은 현재 단계에 맞는 버튼만 기본 화면에 표시한다. TFT, 센서, GPS, Vision, 명령·ACK, 이벤트는 상세 테스트에서 사용할 수 있다.
- [x] Playwright로 실제 Flask 인증, Mosquitto, 격리 SQLite를 연결했다. 산책 7분을 저장했을 때 새로고침 없이 체력 50→57 및 이력이 표시되고, 온습도·음식 수신과 로그아웃 시 WebSocket 종료를 확인했다.
- [x] 개발 웹의 읽기 설정을 게임 모드 브로커에 맞추고 기존 로그인 계정과 DB를 보존했다. [Web 대시보드 계획](../progress/web-dashboard.md)에 채팅 통합 범위를 남긴다.
