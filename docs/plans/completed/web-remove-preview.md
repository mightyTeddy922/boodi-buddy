# Web 미리보기 제거

- 별도 로컬 미리보기 서비스의 실행 구성과 코드를 제거한다. [미리보기 구성 이력](../completed/web-local-preview.md), [실행 스크립트](../completed/web-startup.md), [Web](../../components/web.md), [Docker](../../guidelines/docker.md), [보안](../../guidelines/security.md)을 참조한다.
- [x] 로컬 미리보기 Compose를 종료하고 관련 실행 옵션과 문서를 정리한다.
- [x] Jetson 웹, SQLite 파일 보존 및 Playwright 브라우저 검증을 확인한다.

별도 Compose 프로젝트와 5001 리스너가 사라진 것을 확인했다. Jetson 웹은 HTTP 200 및 healthy로 응답했고 재기동 전후 SQLite 해시는 동일했다. Playwright의 로그인·이력·명령 결과·반응형 검증도 통과했다.
