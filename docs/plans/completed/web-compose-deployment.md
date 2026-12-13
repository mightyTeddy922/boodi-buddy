# Web Compose 배포

- 목적은 [Jetson Compose](../progress/jetson-compose.md)의 Flask 서비스가 `/`에서 게임 데이터 없는 HTML과 로컬 정적 파일을 전달하는지 검증하는 것이다. [Web](../../components/web.md), [REST API](../../specifications/restful-api.md), [HTML](../../guidelines/html.md), [보안](../../guidelines/security.md)을 따른다.
- [x] Flask에서 `web/`의 배포 확인 화면과 정적 파일을 제공한다.
- [x] HTTP 5000으로 HTML과 정적 파일이 로드되고 SQLite 파일에 HTTP로 접근할 수 없는지 검증한다.
- 배포 확인 화면과 정적 파일 검증이 끝나면 이 범위를 완료한다. 로그인, 게임 API·대시보드 및 MQTT 브라우저 연동은 별도 기능 범위다.

## 검증 결과

로컬 ARM64 Docker에서 `GET /`과 `GET /static/deployment.css`가 200을 반환하고, DB 파일 경로는 404를 반환했다. 컨테이너 재생성 후에도 동일한 결과를 확인했다.
