# Web 실행

Flask와 인증, 브라우저 HTML·CSS·JavaScript, Docker Compose 구성은 이 디렉터리에서 관리합니다.

저장소 루트에서 다음 스크립트를 실행합니다.

```bash
./web/run.sh start
./web/run.sh status
./web/run.sh stop
```

최초 기동 시 `web/.env.example`을 기준으로 로컬 설정을 준비합니다. 기본 주소는 `http://127.0.0.1:5000/`입니다. 팀 네트워크 접속이 필요하면 `WEB_BIND_IP`를 웹 서비스가 실행되는 호스트의 팀 전용 LAN 주소로 설정합니다. 운영 환경은 `APP_ENV=production`과 운영 전용 계정을 사용합니다.

Compose는 Flask를 자동으로 실행합니다. 시작 스크립트는 HTTP 준비 상태를 확인하며, 실행 중인 컨테이너는 Docker 엔진 재시작 시 다시 기동합니다. 게임 데이터베이스와 초기화 절차는 [Jetson](../jetson/README.md)에 있습니다.

## 웹 계정 설정

계정이 없는 로컬 환경에서는 처음 접속할 때 아이디, 비밀번호, 비밀번호 재입력으로 계정을 설정합니다. 루프백 주소의 동일 출처에서만 설정할 수 있습니다. 기존 계정이 있는 경우 바로 로그인 화면이 표시됩니다.

로그인 뒤 대시보드 상단의 **비밀번호 변경**에서 현재 비밀번호와 새 비밀번호를 입력합니다. 새 비밀번호는 8~128자이고 재입력과 일치해야 합니다. 저장되면 기존 웹 세션이 만료되며 새 비밀번호로 다시 로그인합니다.

웹 인증은 [REST 명세](../docs/specifications/restful-api.md)의 세션 API를 사용합니다. 환경별 `secrets/<환경>/web-auth/account.json`에 계정 해시, 세션 서명 키, 제한값과 읽기 전용 MQTT 연결 값을 저장합니다. Web이 최초 계정 파일을 만들 수 있도록 해당 환경 경로를 연결합니다. 웹 설정으로 만든 계정은 HTTP 로그인을 사용하며, 브라우저 MQTT 연결에 필요한 읽기 전용 자격 증명은 별도로 준비합니다.

Simulator로 웹을 검증할 때에는 인증 설정의 MQTT WebSocket 주소와 읽기 비밀번호를 [Simulator 게임 실행 모드](../docs/specifications/simulator-usage.md)의 브로커와 맞춥니다. `mqtt_url`은 컨테이너 이름이 아닌 로그인한 브라우저에서 접속할 수 있는 `/mqtt` 주소를 사용합니다. Paho JavaScript 1.1.0은 `static/vendor/paho/`에서 제공하며 외부 CDN에 연결하지 않습니다.

새 개발 계정은 `web/`에서 아래 명령으로 생성합니다. 웹 비밀번호와 MQTT 비밀번호는 명령행 인수로 전달하지 않고 프롬프트에 입력합니다. 기존 계정 설정이 있으면 초기화 명령은 실패합니다.

```bash
mkdir -p secrets/development/web-auth
docker compose -p boodi-web-dev build web
docker compose -p boodi-web-dev run --rm --no-deps \
  --volume "$PWD/secrets/development/web-auth:/setup" web python setup_auth.py
docker compose -p boodi-web-dev restart web
```

설정의 유효기간과 로그인 시도 제한은 환경별로 관리합니다. Gunicorn은 브로커 중단 여부와 별개로 Flask에서 로그인 요청을 처리합니다. 로그인 API 검증은 저장소 루트에서 다음 명령을 실행합니다.

```bash
docker compose -f web/compose.yaml -p boodi-web-dev exec -T web python - < web/verification/test_auth.py
```


## 게임 상태·이력과 캐릭터

Web Compose는 Jetson의 읽기 전용 게임 조회 서비스를 함께 기동합니다. 새 데이터 디렉터리에 스키마와 시드가 필요하면 [Jetson 초기화 절차](../jetson/README.md)를 완료한 후 웹에서 로그인합니다. 대시보드는 저장된 펫, 산책·행동 이력과 원본 도트 캐릭터를 보여 줍니다. 저장 데이터가 없는 경우 상태 API는 503을 반환합니다.

웹은 로그인과 CSRF 검증 후 [Jetson 내부 접수 서버](../docs/specifications/jetson-web-data.md)에 채팅을 전달합니다. 202는 접수 확인입니다. MQTT 결과를 놓치면 **요청 결과 확인**으로 같은 ID를 조회합니다. Web만 실행하거나 런타임이 접수 서버를 기동하지 않은 경우 새 요청은 503이며 이미 저장된 결과는 조회할 수 있습니다.
