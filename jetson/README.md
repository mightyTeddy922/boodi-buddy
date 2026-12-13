# Jetson 게임과 SQLite

Jetson은 게임 처리와 SQLite 파일을 관리합니다. [Web 컴포넌트](../web/README.md)는 별도의 Flask 실행 환경을 관리합니다.

새 Jetson SQLite 환경을 초기화하려면 `jetson/`에서 환경에 맞는 `.env`를 준비한 뒤 다음 명령을 실행합니다. 아래 예시는 개발 DB입니다.

```bash
cp -n .env.example .env
mkdir -p data/development/sqlite
JETSON_UID="$(id -u)" JETSON_GID="$(id -g)" docker compose run --rm --build sqlite-init
```

`APP_ENV`에 맞는 데이터 디렉터리를 준비합니다. 개발·테스트에서는 `seed-dev.sql`을 적용하고, 운영에서는 현재 비어 있는 `seed-prod.sql`을 적용합니다. 초기화가 끝나면 `data/<환경>/sqlite/boodi.db`가 남습니다. 기존 DB에 초기화를 다시 요청하면 오류가 반환됩니다.
