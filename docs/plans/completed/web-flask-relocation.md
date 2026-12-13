# Flask 구성의 Web 컴포넌트 이전

- [Web](../../components/web.md)이 Flask 소스, 인증, 테스트, 웹 이미지와 Compose를 소유한다. [Jetson](../../components/jetson.md)은 게임과 SQLite 초기화 및 저장소를 관리한다. 영향을 받는 기존 작업은 [Web 인증](../completed/jetson-web-auth.md), [Web 실행](../completed/web-startup.md), [Jetson Compose](../progress/jetson-compose.md)다.
- [x] Flask 소스, 실행 및 인증 설정 경로를 Web으로 옮긴다. 5000번 HTTP 경로를 유지하고 기존 개발 계정을 이전한다.
- [x] Jetson의 SQLite 초기화는 별도 작업으로 유지한다. Web 이미지와 컨테이너는 SQLite 파일 및 초기 SQL을 사용하지 않는다.
- [x] Compose 재기동, 기존 계정 브라우저 로그인, 인증 테스트, 기존 SQLite 파일 보존과 새 테스트 DB 초기화를 검증한다.
- 관련 기준은 [Docker](../../guidelines/docker.md), [Python](../../guidelines/python.md), [보안](../../guidelines/security.md), [SQLite](../../guidelines/sqlite.md), [REST API](../../specifications/restful-api.md)다.

## 변경 및 검증 결과

Flask 앱, 인증, 계정 설정, 테스트, 웹 이미지 및 Compose를 `web/`으로 이전했다. 기존 로컬 개발 계정 설정과 비밀번호 파일도 Web의 Git 제외 경로로 옮겼다. [Web 실행 절차](../../../web/README.md)를 갱신했다.

로컬 5000번에서 새 Web Compose가 healthy 상태를 반환했다. 기존 계정 브라우저 로그인·로그아웃, 인증 단위 테스트 4개, Playwright 가상 API 흐름을 확인했다. Web 컨테이너에는 SQLite 경로, 초기 SQL, 초기화 스크립트가 없다.

Jetson의 `sqlite-init`으로 격리된 테스트 DB를 초기화하고 펫 1건과 산책 2건 및 SQLite 무결성을 확인했다. 기존 개발 SQLite 파일의 해시가 동일했다. 새 DB는 [Jetson 실행 절차](../../../jetson/README.md)에 따라 명시적으로 초기화한다.
