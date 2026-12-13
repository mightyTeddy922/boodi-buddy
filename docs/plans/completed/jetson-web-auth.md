# Jetson Web 인증

- Jetson의 기존 Flask 앱에 세션 확인, 로그인, 로그아웃을 구현하고 Web에 연결한다. [REST](../../specifications/restful-api.md), [Jetson](../../components/jetson.md), [Web](../../components/web.md), [보안](../../guidelines/security.md), [로깅](../../guidelines/logging.md), [Docker](../../guidelines/docker.md)를 적용한다. [Web 대시보드](../progress/web-dashboard.md)에서 사용하는 인증 경로를 구현한다.
- [x] 서명 쿠키, CSRF 교체 및 검증, 절대 만료, 실패 제한, 읽기 전용 MQTT 설정을 적용한다.
- [x] 무인증 401, CSRF 403, 잘못된 입력, 로그인 및 로그아웃, 세션 만료, 시도 제한과 비밀값 분리를 검증한다.
- [x] 로컬 Docker에서 개발 계정으로 브라우저 로그인과 로그아웃을 확인한다.
- 초기 제한값은 환경별 인증 설정으로 공급한다. SQLite 스키마, 게임 API와 브라우저 MQTT는 별도 범위다.

## 구현과 검증 결과

로컬 Jetson Compose의 Flask에 세션 확인, 로그인, 로그아웃을 연결했다. 계정 설정 파일을 읽기 전용으로 마운트하고, 시연 환경의 초기 설정값으로 로그인 후 8시간 절대 만료와 60초 동안 IP 및 계정별 5회 실패 제한을 적용했다. 개발 환경의 읽기 전용 MQTT 설정은 로컬 Simulator 브로커를 사용한다.

컨테이너에서 단위 테스트 4개가 통과했다. CSRF 거절·교체, 비인증 로그아웃, 만료, 요청 형식 오류, IP·계정별 시도 제한, 인증 설정 누락 시 503, 응답 캐시 차단을 검증했다. 실제 로컬 5000번 웹에서 브라우저가 로그인 전에는 MQTT 자격 증명을 받지 않고 로그인 후 읽기 전용 계정만 받는지와 로그아웃 후 화면이 정리되는지 확인했다. 게임 API·브라우저 MQTT 구독과 실제 Jetson 장비는 이 범위의 검증 대상에서 제외했다.
