# Jetson 게임과 SQLite

Jetson은 게임 처리와 SQLite 파일을 관리합니다. [Web 컴포넌트](../web/README.md)는 별도의 Flask 실행 환경을 관리합니다.

새 Jetson SQLite 환경을 초기화하려면 `jetson/`에서 환경에 맞는 `.env`를 준비한 뒤 다음 명령을 실행합니다. 아래 예시는 개발 DB입니다.

```bash
cp -n .env.example .env
mkdir -p data/development/sqlite
JETSON_UID="$(id -u)" JETSON_GID="$(id -g)" docker compose run --rm --build sqlite-init
```

`APP_ENV`에 맞는 데이터 디렉터리를 준비합니다. 개발·테스트에서는 `seed-dev.sql`을 적용하고, 운영에서는 `seed-prod.sql`로 기본 펫 세 마리와 최초 활성 펫을 등록합니다. 운영용 캠퍼스 지점은 현장에서 좌표와 판정 반경을 확인한 뒤 등록합니다. 초기화가 끝나면 `data/<환경>/sqlite/boodi.db`가 남습니다. 기존 DB에 초기화를 다시 요청하면 오류가 반환됩니다.

## 기존 DB 외래키 적용

새 DB에는 [DDL](../docs/specifications/ddl.sql)과 환경별 시드가 외래키를 적용한다. 기존 DB는 게임·시뮬레이터의 쓰기를 중지하고 저장소 루트에서 한 번 이관한다. 아래 예시는 개발 DB용이다. 실행 중인 서비스가 실제로 마운트한 경로를 먼저 확인한다.

```bash
mkdir -p jetson/backups
python3 -m jetson.migrate_foreign_keys jetson/data/development/sqlite/boodi.db \
  --backup "jetson/backups/before-fk-$(date +%Y%m%d-%H%M%S).db"
```

- `active_pet`이 없는 초기 버전은 별도 백업 후 [활성 펫 이관](../docs/specifications/migrations/001-active-pet.sql)을 먼저 적용한다.
- 이관 도구는 기존 파일에만 연결한다. 새 백업을 만들고 단일 트랜잭션에서 네 자식 테이블을 재구성한다. 참조 오류가 있으면 롤백한다. 원본에서 참조 관계를 확인한 뒤 다시 실행한다. 기존 백업 파일은 덮어쓰지 않는다.
- 적용 후 `PRAGMA foreign_key_check`는 0행, `PRAGMA integrity_check`는 `ok`여야 한다. 재실행하면 변경 없이 검사한다. 새 코드로 컨테이너를 재빌드한 후 서비스를 다시 시작한다. 외부 관리 도구에서도 연결마다 트랜잭션 전에 `PRAGMA foreign_keys = ON`을 설정한다.
- 회귀 검사는 `PYTHONPATH=simulator:. python3 -m unittest jetson.verification.test_foreign_keys -v`로 실행한다. 이관에는 운영 데이터나 인증 정보를 저장소에 추가할 필요가 없다.

## Arduino 연결과 게임 런타임

현재 개발용 Jetson에는 [실물 Nano 실행 절차](../arduino/nano-game/README.md)를 적용한다. 저장소 루트에서 `./jetson/nano.sh start`로 시작하고 `./jetson/nano.sh status`로 확인한다.

팀 Jetson의 AI 시연 환경에서는 `./jetson/nano.sh play 2`로 Pi 브로커와 2회 호출 모드를 사용한다. `jetson/.env`의 `JETSON_AI_EXTRA_EVENTS=1`은 주기 점검(`tick`)을 포함한다. 연결된 활성 펫의 포만감은 [게임 규칙](../docs/specifications/game-rules.md)에 따라 감소한다. 평상시 60초, 수면 중 120초, 산책 중 30초당 1점이다. 알림 재현과 모델 준비는 [Nano AI 실행 가이드](../docs/NANO_AI_RUNBOOK.md)를 따른다.

Jetson에서 호스트 BlueZ와 시스템 D-Bus 소켓을 확인합니다. 과제 시연은 Nano와 Jetson을 모두 `demo`로 설정하고 Nano 주소로 연결합니다. 보호 모드는 Arduino를 페어링하고 신뢰 장치로 등록한 뒤 등록되지 않은 장치의 접속 거절과 링크 암호화를 확인합니다. 두 모드 모두 [BLE 명세](../docs/specifications/ble-protocol.md)의 게임용 GATT를 사용합니다.

보드가 없는 환경에서는 [Web Compose](../web/README.md)로 Web과 SQLite 조회 서비스를 검증할 수 있습니다. 무선 BLE 배포에는 게임용 Arduino 펌웨어가 필요합니다. [Arduino 센서 진단 스케치](../hardware/ble-diagnostics/README.md)는 일부 UUID를 공유하며 게임용 `walk` 특성과 명령 형식이 빠져 있습니다.

`jetson/.env`에 실제 환경에 맞는 값을 설정합니다.

| 항목 | 값 |
| --- | --- |
| `JETSON_UID`, `JETSON_GID` | 호스트에 등록된 서비스 계정의 UID/GID. 호스트 D-Bus 접근과 SQLite·MQTT 파일에 필요한 권한을 부여합니다. |
| `JETSON_BLE_MODE` | 과제 시연은 `demo`, 기본값은 `secure` |
| `JETSON_BLE_ADDRESS`, `JETSON_BLE_ADAPTER` | 연결할 Arduino의 주소와 BlueZ 어댑터 이름 |
| `JETSON_BLE_CONNECT_SECONDS` | BLE 검색·연결·구독 단계에 각각 사용할 제한 시간(초). 검색은 BlueZ 스캔 시작 대기를 포함합니다. |
| `JETSON_BLE_ACK_SECONDS` | GATT Write와 실행 ACK 각각의 제한 시간(초). 실제 TFT·LED·부저 실행을 측정한 값 |
| `JETSON_MQTT_HOST` | Raspberry Pi 브로커의 팀 전용망 주소 |
| `JETSON_PLACE_CODES` | 검증된 Arduino 방문 코드와 DB 장소 ID를 `1=statue` 형식으로 매핑. 여러 항목은 쉼표로 구분 |

`secrets/<환경>/mqtt-password`에는 `boodi_jetson` 발행 계정의 비밀번호를 서비스 계정만 읽을 수 있게 설정합니다. Jetson과 Web은 같은 `APP_ENV`의 로컬 DB를 사용합니다. `jetson/`에서 다음 명령으로 런타임을 실행합니다. Web은 [별도 실행 절차](../web/README.md)를 따릅니다.

```bash
docker compose -f compose.runtime.yaml -p boodi-jetson-runtime config --quiet
docker compose -f compose.runtime.yaml -p boodi-jetson-runtime up -d --build
docker compose -f compose.runtime.yaml -p boodi-jetson-runtime logs --tail=100 game-runtime
```

게임 런타임은 현재 상태 동기화, 온습도, 흔들기, 캐릭터 선택, 재우기·깨우기와 산책 정산을 처리합니다. Nano는 산책 중이나 정산 대기 중에 캐릭터 변경과 재우기를 제한합니다. 기본 모드의 밥 주기는 기존 거절 동작을 유지합니다. `JETSON_AI_ENABLED=1`로 실물 AI 경로를 활성화할 수 있습니다. 모델·Vision·Docker 연결 및 실기 확인은 [Nano AI 실행 가이드](../docs/NANO_AI_RUNBOOK.md)를 따릅니다. 기존 [AI 시뮬레이터](../docs/AI_INTEGRATION_STATUS.md)와 [YOLO](yolo/README.md)는 각각의 실행 절차를 따릅니다.

런타임은 SQLite 디렉터리에 명령 ID와 상태 파일을 보관합니다. 이미 사용한 ID를 기억하는 Arduino에 재연결할 때는 `ble-command-id`의 보존 여부를 확인합니다. 이전 스냅샷으로 복원하면 Arduino의 중복 거절 상태와 일치하는지 확인한 뒤 연결합니다.

### 웹 명령 연동

`./jetson/nano.sh start`와 `start-pi`는 Web을 먼저 기동해 전용 내부망 `boodi-web-dev_chat`을 만들고 런타임을 연결합니다. 수동으로 두 개발용 오버레이 중 하나를 사용할 때도 같은 순서를 지킵니다. 기본 런타임 단독 구성에는 이 네트워크가 없습니다. 호스트에 8100 포트를 공개하지 않습니다.

AI를 켜면 런타임이 [접수 모듈](command_processor.py)을 시작하고 기존 BLE 세션에서 대기 중인 요청을 순서대로 처리합니다. AI가 꺼져 있거나 접수 서버에 연결할 수 없으면 웹에서 신규 요청에 503을 반환합니다.

[LLM과 Vision 서버를 준비](../docs/NANO_AI_RUNBOOK.md)한 뒤 팀 전용망에서 `./jetson/nano.sh start-pi --calls 1`로 1차 대사와 실제 결과를 표시하거나 `./jetson/nano.sh start-pi --calls 2`로 실행 후 추가 보고를 요청합니다. 모드를 바꾸면 게임이 재시작될 수 있습니다. `./jetson/nano.sh status`로 적용된 설정을 확인합니다.

## 로컬 검증

저장소 루트에서 런타임 의존성이 설치된 Python 3.10 환경으로 실행합니다. 가상 Arduino와 가상 BlueZ 경계로 동일한 게임 코어를 검증합니다.

```bash
PYTHONPATH="$PWD:$PWD/simulator" python -m unittest discover -s jetson/verification -v
```

Linux ARM64 검증 환경에 `dbus-run-session`이 있으면, 별도 D-Bus에서 실제 Bleak 백엔드와 Arduino 게임 코어의 연동을 검사할 수 있습니다. 가상 서비스가 가리키는 주소는 테스트 전용입니다.

```bash
PYTHONPATH="$PWD:$PWD/arduino" dbus-run-session -- sh -c \
  'DBUS_SYSTEM_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" python jetson/verification/verify_bluez_dbus.py -v'
```

## 팀 전용망에서 Raspberry Pi MQTT 사용

[실물 Nano 실행 준비](../arduino/nano-game/README.md)를 마친 뒤 Pi에서 [시연용 Mosquitto 설정](../raspberry-pi/demo/mos.conf)을 사용한다. Jetson과 브라우저를 같은 팀 전용망에 연결한다. Jetson은 `192.168.137.201:1883`으로 발행하고 브라우저는 `ws://192.168.137.201:9001/mqtt`로 구독한다.

```bash
# 저장소 루트에서 기존 실행을 전환할 때 먼저 정지한다.
./jetson/nano.sh stop
./jetson/nano.sh start-pi
./jetson/nano.sh status
```

기본 주소는 [jetson/.env.example](.env.example)의 `JETSON_MQTT_HOST=192.168.137.201`이다. 기존 `jetson/.env`에 빈 값이 있으면 위 주소로 채운다. Pi IP가 바뀌면 이 항목만 변경한다. 재시작 후 열려 있던 대시보드는 브라우저에서 새로고침한다.

이 모드에서는 웹 로그인 후 Pi에 익명으로 접속한다. 팀 전용망에서만 사용하고 두 포트를 외부에 노출하지 않는다. 계정 파일은 그대로 유지한다. 로컬로 돌아갈 때는 `./jetson/nano.sh stop` 후 `./jetson/nano.sh start`를 실행한다. 운영 브로커에는 계정 인증 구성을 사용한다.
