# Simulator

## 가상 장치 제어판

Jetson에서 웹캠으로 밥 주기를 시험하려면 [네이티브 YOLO 실행 절차](../docs/specifications/simulator-usage.md#yolo-음식-인식)를 따른다. `./simulator/run_yolo.sh`는 전용 개발 DB를 사용한다. 화면과 상태 API의 `vision_mode`는 기본 `manual`, 카메라 또는 사진 폴더로 시작하면 `yolo`다. YOLO 모드에서는 수동 `vision` 요청을 HTTP 400으로 거절한다. 카메라 또는 추론 오류는 503을 반환한다.

실행 명령, 화면 조작, ACK 장애·산책 재전송 시나리오 및 자동 검증 절차는 [시뮬레이터 사용법](../docs/specifications/simulator-usage.md)을 따른다. 현재 브로커와 제어판은 각각 독립된 서비스다.

## 제어판 내부 HTTP

`GET /api/session`은 CSRF 토큰, `GET /api/state`는 가상 장치·Vision·이벤트 상태를 반환합니다. `POST /api/actions`은 동일 출처와 `X-CSRF-Token`을 확인하고 `action` 및 해당 조작의 필드를 JSON으로 받습니다. 숫자 필드는 JSON 숫자로 보냅니다.

세션 응답에 QR 대상 주소 `dashboard_url`과 로컬 테스트 여부 `dashboard_test`가 포함된다. 세션을 연 제어판은 `GET /api/dashboard-qr.svg`로 해당 주소의 QR을 가져온다. `SIM_DASHBOARD_URL`이 비어 있으면 개발 Web의 기본 로컬 주소를 테스트 QR로 사용한다. 주소 설정 기준은 [웹 대시보드 QR](../docs/specifications/simulator-usage.md#웹-대시보드-qr)을 따른다.

| 조작 | 필드 |
| --- | --- |
| `connection` | `connected` 불리언 |
| `ack-mode` | `mode`는 `success`, `failure`, `lost` |
| `env` | `temperature`, `humidity` |
| `menu` | `menu_id`. 산책 메뉴(2)의 `walk_phase=start`로 분 단위 산책을 시작한다. 종료할 때 `finish-walk`를 호출한다. 기존 호출의 `minutes` 필드도 한 번에 시작·종료하는 방식으로 지원한다. |
| `close-device-status` | 추가 필드 없음. 가상 Arduino의 상태 보기 화면을 닫는다. |
| `set-pet-state` | 게임 실행 모드의 활성 펫에 적용한다. `satiety`, `happiness`, `energy`는 0~100 정수, `sleeping`은 0 또는 1 |
| `start-walk` | `mode`는 `manual`(기본값) 또는 `gps` |
| `gps` | GPS 기록 중에만 받는다. `fix`는 `campus`, `outside`, `unavailable` 중 하나. `seconds`는 1~3,932,159 정수. `place`는 생략, `null` 또는 교내 위치에 해당하는 등록 코드 |
| `finish-walk` | 분 단위 방식은 `minutes`와 `places` 정수 배열을 받는다. GPS 방식은 샘플을 한 번 이상 입력해야 하며, 누적 교내 유효 초를 분으로 내림하고 등록 방문 코드로 요약한다. |
| `command` | `code=action`과 `animation_id`, `led_id`, `sound_id` 또는 `code=state`와 `character_id`, `satiety`, `happiness`, `energy`, `sleeping` 또는 `code=walk_ack` |
| `vision` | `food` 또는 `null`, 검출이면 `confidence_percent`와 `latency_ms` |
| `shake`, `resend-walk`, `resend-command`, `clear-events` | 추가 필드 없음 |

숫자·코드 범위는 [BLE](../docs/specifications/ble-protocol.md) 및 [MQTT Vision](../docs/specifications/mqtt-protocol.md)을 따른다. 요청에 문제가 있으면 400, 출처나 토큰 문제는 403, JSON 미지정은 415를 반환한다. 배치 원시 바이트는 콘솔 응답으로 확인할 수 있으며 표준 JSONL 로그에는 포함하지 않는다.

`state.walk_mode`는 현재 산책의 방식이며 기록이 없으면 `null`이다. `state.gps`는 샘플이 없으면 `null`이다. 기록이 있으면 최신 수신 분류 `fix`, 누적 교내 유효 초 `seconds`, 중복을 제거하고 정렬한 등록 코드 `places`를 반환한다. 유효한 WALK_ACK를 받으면 산책 방식과 GPS 기록이 초기화된다.

`state.status_view_open`은 가상 Arduino에서 상태 보기 화면이 열려 있는지를 나타낸다. 메뉴 코드 3은 연결이 끊겨도 로컬 상태 화면을 연다.

재우기(4) 및 깨우기(5)는 연결된 상태에서 전송한다. 게임 실행 모드에서 깨울 때 `sleep_minutes`에 0~65535 정수 분을 지정해 보상을 검증할 수 있다. 생략하거나 `null`이면 실제 수면 시간을 사용한다.

게임 실행 모드에서 메뉴 코드 1과 `command`의 먹기 동작은 같은 [먹이기 흐름](../docs/specifications/simulator-usage.md#가상-음식-먹이기)을 실행한다. 패킷 검증 모드에서는 메뉴 이벤트와 ACTION 명령을 따로 전송한다.

`state.game_enabled`는 제어판에서 게임 처리와 DB 정산을 실행하는지 나타낸다. `state.pet_state`는 게임 모드의 DB 확정 상태이며 패킷 모드에서는 `null`이다. 게임 실행 모드에서는 정산 커밋 후 제어판이 WALK_ACK를 자동 전송하며 DB 장애는 503을 반환한다. 수동 `command`의 STATE는 패킷 모드 전용이다. 운영 DB에는 가상 입력을 연결하지 않는다.

## 개발용 MQTT 브로커 실행

`simulator/`에서 [Pi 브로커 준비 절차](../raspberry-pi/README.md)의 `production` 경로를 모두 `development`로 바꿔 Simulator 전용 디렉터리와 별도 비밀번호를 준비한다. Linux에서는 같은 권한 설정 명령을 사용한다. Docker Desktop에서는 자격 증명을 생성한 뒤 아래처럼 컨테이너에서 소유권과 모드를 설정할 수 있다.

```bash
docker run --rm \
    --mount type=bind,source="$PWD/secrets/development",target=/setup/secrets \
    --mount type=bind,source="$PWD/data/development/mosquitto",target=/setup/data \
    --entrypoint sh eclipse-mosquitto:2.0.23 -c \
    'chown 1883:1883 /setup/secrets/boodibuddy.passwd /setup/data &&
     chmod 600 /setup/secrets/boodibuddy.passwd &&
     chmod 700 /setup/data'
```

```bash
docker compose -p boodi-sim-development config --quiet
docker compose -p boodi-sim-development up -d
docker compose -p boodi-sim-development ps
docker compose -p boodi-sim-development logs --tail 100
```

호스트에서는 TCP `127.0.0.1:11883`과 WebSocket `ws://127.0.0.1:19001/mqtt`로 연결한다. 포트 충돌 시 `.env.example`을 `.env`로 복사한 뒤 해당 포트만 변경한다. 종료하려면 `docker compose -p boodi-sim-development down`을 실행한다.
