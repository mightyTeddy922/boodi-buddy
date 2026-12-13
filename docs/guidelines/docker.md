# Docker 개발 및 운영 가이드라인

## 1. 기본 원칙

부디버디의 컨테이너 기반 인프라 및 애플리케이션은 Docker Compose로 구성한다. 인프라 실행 구성, 서비스별 설정 파일, 영속 데이터는 분리한다. 컨테이너와 이미지의 생명주기가 실제 데이터의 생명주기를 결정하지 않도록 한다.

- Docker Compose를 개발·운영 환경의 기본 실행 및 종료 방식으로 사용한다. 개별 docker run 명령은 진단 목적에 한정한다.
- compose.yaml은 서비스 구성, 네트워크, 포트, 이미지, 마운트 및 실행 관계를 정의한다. 개별 서비스의 상세 설정은 별도 설정 파일로 분리한다.
- SQLite, MQTT 영속 데이터 등 보존이 필요한 데이터는 Docker 호스트의 독립적인 로컬 디렉터리에 저장하고 컨테이너에 bind mount 방식으로 연결한다.
- 영속 데이터의 기본 저장 방식으로 Docker 관리 named volume, anonymous volume 또는 컨테이너 쓰기 계층을 사용하지 않는다. 예외가 필요한 경우 사용자와 협의한다.
- 컨테이너 삭제·재생성·이미지 업데이트가 데이터 초기화 또는 삭제로 이어지지 않아야 한다.
- 개발·운영·시뮬레이터의 데이터, 설정, 자격 증명 및 실행 프로젝트를 분리한다.
- 실제 서비스명, 이미지 태그, 경로 및 설정 항목은 컴포넌트와 명세에 따라 개발 계획에서 확정한다. 아래 구조와 예시는 가이드이며 아직 구현된 파일이 아니다.

## 2. 컴포넌트별 구성

| 컴포넌트 | Compose 적용 범위 |
| --- | --- |
| Jetson | Game Engine, AI 추론 관련 서비스, SQLite 파일 DB 및 연동 구성 |
| Raspberry Pi | Mosquitto MQTT 브로커 |
| Simulator | 가상 Jetson/Arduino, 개발용 브로커 및 필요한 가상 연동 |
| Arduino | MCU에 펌웨어 직접 설치; Docker Engine을 실행하지 않음 |
| Web | Flask와 브라우저 자원을 web/의 Compose로 배포한다. 별도 Node.js 컨테이너는 기본 구성에 포함하지 않는다. |

Jetson, Web, Raspberry Pi, Simulator는 각 실행 호스트에서 독립적인 Compose 프로젝트로 관리한다. 물리 호스트 간 통신은 LAN을 사용하며 Compose 내부 네트워크가 다른 호스트까지 확장된다고 가정하지 않는다. JetPack, NVIDIA 드라이버, 커널, 호스트 BlueZ 및 Docker Engine은 호스트 환경에 해당한다.

## 3. 디렉터리와 파일 구성

컴포넌트 루트에 compose.yaml을 두고 설정과 영속 데이터를 분리한다. 아래는 권장 구조이며 실제 구성은 승인된 개발 계획에 따라 생성한다.

```text
<component>/
├── compose.yaml
├── Dockerfile                # 자체 이미지 빌드가 필요한 경우
├── .dockerignore            # 자체 빌드가 필요한 경우
├── .env.example             # 공개 가능한 환경 변수 예시
├── config/
│   └── <service>/           # 서비스별 설정 파일
├── data/
│   ├── development/
│   │   └── <service>/       # 개발 데이터
│   ├── production/
│   │   └── <service>/       # 운영 데이터
│   └── test/
│       └── <service>/       # 검증 데이터
└── secrets/                 # 실제 자격 증명; Git 제외
```

- 설정(config), 데이터(data), 비밀정보(secrets), 모델(models, 필요한 경우), 로그(logs, 파일 저장이 필요한 경우)는 목적에 따라 분리한다.
- config/에는 재현 가능한 비밀값 없는 설정을 저장한다. 환경별 설정이 다르면 명확히 구분하고 실제 비밀값은 config/의 공개 파일에 넣지 않는다.
- data/는 Docker 호스트의 파일 시스템에 위치해야 한다. 서비스마다 별도 하위 디렉터리를 사용하고 다른 환경 또는 컴포넌트와 쓰기 디렉터리를 공유하지 않는다.
- 상대 경로는 Compose 파일 기준으로 ./ 또는 ../를 명시한다. 호스트별로 다른 저장 디스크를 쓰는 경우 승인된 절대 경로 또는 환경 변수로 지정할 수 있다. 실제 운영 호스트의 경로와 복원 방법을 기록한다.
- data/, 실제 secrets/, 환경 파일, 로그, DB 백업 및 대용량 모델은 Git에 커밋하지 않는다. 필요한 .gitignore와 .dockerignore는 실제 디렉터리 생성과 함께 반영한다. 원본 명세와 초기 SQL은 docs/specifications/에서 관리한다.

## 4. Compose 작성 규칙

- Docker Compose V2 CLI(docker compose)를 기본으로 사용한다. 실제 Engine/Compose 버전 및 ARM64 지원은 호스트에서 검증한다.
- 기본 파일명은 compose.yaml로 한다. 폐기된 최상위 version 필드는 작성하지 않는다. 환경별 차이가 필요한 경우 승인된 override 파일 또는 명시적인 환경 설정을 사용하고 구성 중복을 피한다.
- 공식 또는 승인된 이미지를 사용하고 호스트 아키텍처와 호환되는 검증된 버전 태그 또는 digest를 고정한다. latest를 기본 사용하지 않는다.
- 서비스 이름은 책임이 드러나도록 작성한다. container_name을 불필요하게 고정하지 않고 Compose 프로젝트 이름을 환경별로 분리한다.
- Dockerfile에는 애플리케이션 실행에 필요한 코드와 의존성을 포함한다. 실제 운영 데이터, 개인 환경 파일 및 비밀값은 이미지에 COPY하지 않는다. 빌드 컨텍스트를 최소화한다.
- 서비스 내부 설정은 별도 config 파일을 참조한다. 큰 설정을 compose.yaml의 command, environment 또는 셸 스크립트 안에 인라인으로 작성하지 않는다.
- Compose 변수 치환에 사용하는 .env/--env-file과 서비스 컨테이너의 env_file은 구분한다. 환경 변수는 필요한 값만 전달하며 실제 비밀값은 접근 제한된 별도 파일 또는 승인된 런타임 설정으로 공급한다.
- 재시작 정책, healthcheck, 종료 유예 시간 및 자원 제한은 실제 서비스 특성에 맞게 설정한다. depends_on의 단순 시작 순서를 서비스 준비 완료로 간주하지 않는다.
- Jetson의 GPU, BLE, USB 카메라는 실제 필요 장치 및 호스트 권한만 매핑한다. privileged, Docker 소켓 마운트, 전체 호스트 파일 시스템 마운트를 기본 사용하지 않는다.

## 5. 인프라 설정 파일 분리

| 항목 | 관리 방식 |
| --- | --- |
| Mosquitto | config/mosquitto/ 내 mosquitto.conf, ACL 파일 등 |
| Flask/Game Engine | 필요한 애플리케이션 설정 파일 또는 명시적 환경 변수 |
| llama-server | 모델 경로 및 실행 설정을 분리; 지원 형식 확인 |
| 비밀정보 | secrets/ 또는 보호된 런타임 파일; 실제 값 Git 제외 |

설정 파일은 기본적으로 읽기 전용(read_only: true) bind mount로 연결한다. 이미지 자체에 있는 필수 설정 디렉터리를 통째로 덮어쓸 경우 기존 파일이 가려지므로 필요한 파일만 연결하거나 완전한 디렉터리 구성을 먼저 검증한다. 파일이 없을 때 빈 디렉터리가 자동 생성되어 잘못 실행되는 것을 막기 위해 Compose 긴 마운트 문법과 bind.create_host_path: false를 기본으로 한다. 사용 중인 Compose 버전이 해당 옵션을 지원하는지 확인한다.

설정 변경 시 컨테이너 재빌드가 불필요하도록 구성하되 해당 서비스가 재시작 또는 재로드를 요구하는지 확인한다. 변경된 설정의 실제 적용 여부와 보안 정책을 검증한다.

## 6. 로컬 데이터와 bind mount

영속 데이터는 호스트에서 직접 접근하고 백업·이관·복원할 수 있어야 한다. 컨테이너에 복사하는 방식이 아니라 호스트 디렉터리를 실행 시 연결한다.

| 데이터 | 호스트 경로 예시 | 컨테이너 경로 예시 | 권한 |
| --- | --- | --- | --- |
| SQLite | jetson/data/production/sqlite/ | /app/data/sqlite | 읽기·쓰기 |
| Mosquitto | raspberry-pi/data/production/mosquitto/ | /mosquitto/data | 읽기·쓰기 |
| AI 모델 | jetson/models/ | /app/models 또는 서비스 모델 경로 | 추론은 읽기 전용 기본 |
| 개발용 DB/브로커 | simulator/data/development/ 아래 서비스별 경로 | 서비스별 데이터 경로 | 읽기·쓰기 |
| 별도 파일 로그 | 컴포넌트 logs/ 아래 환경·서비스별 경로 | 승인된 로그 경로 | 필요한 서비스만 쓰기 |

- 기동 전에 디렉터리 및 설정 파일을 명시적으로 준비하고 실제 컨테이너 UID/GID에 맞는 소유권과 최소 권한을 설정한다. chmod 777로 권한 문제를 해결하지 않는다.
- 필요한 서비스만 해당 데이터 디렉터리에 접근하게 한다. SQLite 파일을 Web, Raspberry Pi, Arduino 또는 독립 모델 서비스에 공유하지 않는다.
- SQLite는 별도 DB 서버 컨테이너를 만들지 않고 Jetson 애플리케이션이 로컬 파일로 접근한다. DB 파일 하나가 아니라 WAL/SHM을 포함한 동일 데이터 디렉터리를 마운트한다. 운영 SQLite는 Jetson의 로컬 파일 시스템을 사용하고 네트워크 공유 폴더를 기본 사용하지 않는다.
- Mosquitto는 persistence 설정에 따라 /mosquitto/data를 사용한다. 설정 파일, ACL, 암호 파일은 데이터와 분리한다.
- 호스트 데이터 디렉터리를 컨테이너에 마운트하면 이미지에 기존에 있던 같은 경로의 파일이 가려진다. 초기화에 필요한 파일은 별도 읽기 전용 경로 또는 이미지 내 다른 경로에 둔다.
- 개발 DB, 운영 DB, 가상 테스트 DB 및 브로커는 물리적으로 별도 저장 경로를 사용한다. 기존 환경의 데이터 또는 자격 증명을 다른 환경에 자동 공유하지 않는다.
- 컨테이너에 연결된 데이터는 컨테이너 없이도 호스트에 존재한다. 단, 여러 프로세스가 동일 데이터 파일에 무제한 동시 접근해도 안전하다는 의미는 아니다.

### Compose 마운트 예시

다음은 Raspberry Pi의 설정 및 데이터 분리 예시이다. 실제 이미지 버전, 리스너, 설정 내용, UID/GID 및 경로는 구현 단계에서 확정한다. 환경 변수 MOSQUITTO_IMAGE, APP_ENV, MQTT_BIND_IP는 검증된 값으로 기동 전에 제공한다. APP_ENV는 development, production, test 중 하나를 사용한다.

```yaml
services:
  mosquitto:
    image: "${MOSQUITTO_IMAGE:?Set the approved image tag}"
    restart: unless-stopped
    ports:
      - "${MQTT_BIND_IP:?Set the trusted LAN IP}:1883:1883"
      - "${MQTT_BIND_IP:?Set the trusted LAN IP}:9001:9001"
    volumes:
      - type: bind
        source: ./config/mosquitto/mosquitto.conf
        target: /mosquitto/config/mosquitto.conf
        read_only: true
        bind:
          create_host_path: false
      - type: bind
        source: ./config/mosquitto/boodibuddy.acl
        target: /mosquitto/config/boodibuddy.acl
        read_only: true
        bind:
          create_host_path: false
      - type: bind
        source: ./secrets/${APP_ENV:?Set the environment}/boodibuddy.passwd
        target: /mosquitto/config/boodibuddy.passwd
        read_only: true
        bind:
          create_host_path: false
      - type: bind
        source: ./data/${APP_ENV:?Set the environment}/mosquitto
        target: /mosquitto/data
        read_only: false
        bind:
          create_host_path: false
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
```

로그 크기와 파일 수는 예시값이며 운영 환경의 저장 공간과 보존 요구에 맞춰 확정한다. 위 예시는 실제 인증·ACL·persistence 설정을 포함하지 않으므로 그대로 실행 가능한 완성 구성으로 간주하지 않는다. 인증 없이 브로커를 기동하지 않는다.

## 7. 데이터 초기화, 백업 및 복원

- 데이터베이스 스키마의 원본은 docs/specifications/ddl.sql, 초기 데이터는 seed-dev.sql 및 seed-prod.sql이다.
- 새 데이터 환경에만 승인된 초기화 절차로 DDL을 적용하고 환경에 맞는 seed를 선택한다. 초기화 SQL을 컨테이너 시작마다 무조건 실행하거나 기존 데이터에 덮어쓰지 않는다.
- 기존 DB 스키마 변경은 별도 승인된 마이그레이션으로 수행한다. 실패 시 복원 절차를 준비한다.
- 데이터 백업은 서비스 특성에 맞는 일관된 스냅샷을 사용한다. SQLite는 온라인 백업 API 또는 정상 종료 후 필요한 DB 파일을 백업한다. 실행 중 DB 본체만 임의 복사하지 않는다. Mosquitto 역시 정상 종료·지속성 반영 또는 검증된 일관된 백업 방식으로 처리한다.
- 복원 대상 환경, 버전, 권한과 데이터 호환성을 확인한다. 복원 전 원본을 보존하고 운영 데이터를 덮어쓰는 작업은 사용자 승인 후 수행한다.
- 컨테이너 삭제, 이미지 재빌드, 재기동 후 데이터가 그대로 보존되는지 검증한다. 운영 데이터가 담긴 디렉터리를 초기화·삭제하는 명령을 기본 실행 스크립트에 넣지 않는다.
- 로그는 [logging.md](logging.md)에 따라 애플리케이션 JSONL 표준 출력과 Docker 로그 로테이션을 사용한다. 별도 파일 저장이 필요한 경우에만 호스트 logs/를 마운트한다.

## 8. 네트워크 및 보안

- 동일 호스트 서비스 간 통신은 Compose 내부 DNS 및 서비스명을 사용한다. 다른 물리 호스트와 브라우저는 실제 LAN 주소 및 명세의 포트를 사용한다.
- Flask 5000, MQTT TCP 1883, MQTT WebSocket 9001 등 승인된 포트만 필요한 신뢰망 인터페이스에 공개한다. llama-server 등 내부 서비스 포트는 기본 외부 공개하지 않는다.
- Web의 Flask 세션 인증·인가·CSRF, Mosquitto 계정 인증·ACL, BLE 장치 검증은 [security.md](security.md)를 따른다. HTTPS/TLS/WSS는 초기 필수 범위에서 제외되며 평문 통신은 전송 중 기밀성과 무결성을 보장하지 않는다.
- 실제 비밀값과 DB·설정·백업에 최소 접근 권한을 적용한다. Compose 설정 검사 결과나 환경 변수 출력에도 비밀값이 포함될 수 있으므로 외부에 그대로 공유하지 않는다.
- 운영 컨테이너에 개발 디버거, 운영 데이터 초기화 옵션 또는 인증 우회를 기본 설정하지 않는다. Simulator는 실제 장비 및 운영 브로커와 분리한다.

## 9. 실행 및 유지보수

환경별 Compose 프로젝트 이름과 환경 파일을 명시한다. 아래는 개발 환경의 예시이며 실행 전 해당 컴포넌트의 설정·데이터 디렉터리·이미지 버전·권한을 준비한다.

```bash
docker compose --env-file .env.dev -p boodi-dev config --quiet
docker compose --env-file .env.dev -p boodi-dev up -d
docker compose --env-file .env.dev -p boodi-dev ps
docker compose --env-file .env.dev -p boodi-dev logs --tail 100
docker compose --env-file .env.dev -p boodi-dev down
```

운영에서는 별도의 환경 파일과 프로젝트 이름을 사용한다. 동일 호스트에서 복수 환경을 실행할 경우 포트 충돌을 확인한다. 서비스별 이미지 변경은 승인된 태그를 수정한 뒤 검증 및 필요한 재빌드/재생성을 수행한다. docker compose down은 호스트 bind mount의 데이터 디렉터리를 삭제하지 않는다. down -v, 시스템 정리 및 파일 삭제 명령은 데이터·다른 프로젝트에 미치는 영향을 확인하고 사용자 승인 없이 실행하지 않는다.

## 10. 완료 기준 및 변경 관리

- [ ] 각 호스트의 Compose 구성과 이미지 버전이 명시되어 있는가?
- [ ] 인프라 설정이 compose.yaml과 별도 파일로 분리되어 있는가?
- [ ] 설정은 읽기 전용, 필요한 데이터는 읽기·쓰기 bind mount로 연결되었는가?
- [ ] 데이터가 호스트 로컬 디렉터리에 남으며 컨테이너 재생성 후 재사용되는가?
- [ ] 환경별 DB·브로커·자격 증명·프로젝트가 분리되어 있는가?
- [ ] 새 환경의 초기 SQL 적용 및 기존 데이터 보존을 확인했는가?
- [ ] 백업·복원 및 파일 권한을 검증했는가?
- [ ] 필요한 포트·장치만 공개하고 인증 및 ACL이 작동하는가?
- [ ] JSONL 로그 및 Docker 로그 로테이션을 확인했는가?
- [ ] 실제 GPU/BLE/카메라 및 ARM64 호환성을 가상 검증과 별도로 확인했는가?
- [ ] 실제 데이터·비밀값이 Git 및 이미지 빌드 컨텍스트에 포함되지 않는가?

실행 방식, 서비스 구성, 설정 파일, 데이터 경로, 마운트, 초기화 또는 백업 정책이 변경되면 해당 Compose 파일, 관련 컴포넌트 및 명세, 실행 문서와 개발 계획을 같은 작업에서 갱신한다. 실제 구현 및 검증 전 완료로 처리하지 않는다.

## 11. 관련 문서

- [AGENTS.md](../../AGENTS.md), [ARCHITECTURE.md](../../ARCHITECTURE.md)
- [Jetson](../components/jetson.md), [Raspberry Pi](../components/raspberry-pi.md), [Simulator](../components/simulator.md), [Arduino](../components/arduino.md), [Web](../components/web.md)
- [보안](security.md), [로깅](logging.md), [SQLite](sqlite.md), [MQTT](mqtt.md)
- [DDL](../specifications/ddl.sql), [개발 초기 데이터](../specifications/seed-dev.sql), [운영 초기 데이터](../specifications/seed-prod.sql)
- [Docker Compose](https://docs.docker.com/compose/), [Compose 서비스 설정](https://docs.docker.com/reference/compose-file/services/), [Bind mounts](https://docs.docker.com/engine/storage/bind-mounts/), [NVIDIA Jetson Cloud Native](https://developer.nvidia.com/embedded/jetson-cloud-native/)
