# Web 실행 스크립트

- 목적은 Jetson Web과 로컬 미리보기의 Compose 실행·종료·상태 확인을 한 스크립트로 정리하는 것이다. [Jetson Compose](../progress/jetson-compose.md), [Web 배포](../completed/web-compose-deployment.md), [미리보기](../completed/web-local-preview.md), [Docker](../../guidelines/docker.md), [보안](../../guidelines/security.md)을 따른다.
- [x] 컨테이너 시작 스크립트로 Flask 실행 명령을 분리하고 HTTP 준비 상태를 확인한다.
- [x] 호스트 스크립트로 Jetson과 미리보기의 실행·종료·상태 확인을 제공한다. Jetson DB는 파일이 없는 환경에서만 명시적으로 초기화한다.
- [x] 초기 기동, Compose 서비스 재시작, HTTP 응답, 기존 SQLite 파일 보존, 두 서비스의 재시작 정책을 확인하고 실행 문서를 갱신한다.

## 변경 및 검증 결과

- [호스트 스크립트](../../../web/run.sh)가 호스트 저장소를 준비하고 Compose 시작·중지·상태 확인을 수행한다. [컨테이너 시작 스크립트](../../../web/start-web.sh)가 두 서비스에서 Gunicorn을 실행한다. 시작 명령은 HTTP 준비 상태를 기다린다.
- 현재 개발 환경에서 Jetson과 미리보기가 HTTP 200과 healthy 상태를 반환했다. Jetson 재기동 전후 DB 파일의 해시가 동일했다.
- 격리한 테스트 프로젝트에서 빈 디렉터리에 SQLite 초기 데이터를 적용하고 웹이 기동되는 것을 확인했다. 중지 후 실행에서는 DB 초기화를 반복하지 않았다.
- Docker Desktop에서 미리보기 Gunicorn을 종료했을 때 같은 컨테이너의 재시작 횟수가 증가했고 HTTP 200을 다시 반환했다. 두 서비스의 재시작 정책은 `unless-stopped`이다. Docker 엔진 전체 재시작과 실제 장비 재부팅은 이 검증에서 수행하지 않았다.

현재 실행 절차는 [미리보기 제거](../completed/web-remove-preview.md)와 [Jetson 실행 절차](../../../jetson/README.md)를 따른다.
