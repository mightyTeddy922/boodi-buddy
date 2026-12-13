# Boodi Buddy Architecture

## 1. 개요

부디버디는 Jetson Orin Nano를 중앙 게임 서버로 사용하고, Arduino Nano 33 BLE를 휴대형 게임기로 사용한다. Raspberry Pi 4의 MQTT 브로커는 웹 대시보드에 상태와 이벤트를 전달하며, 실제 게임 제어 경로와 분리된다.

이 문서는 원본 기획안의 시스템 구성과 현재 합의된 개발 방향을 정의한다. 상세 계약은 관련 명세에서 확정한다. 아래는 목표 아키텍처이며 구현 완료를 의미하지 않는다.

## 2. 시스템 구성

```mermaid
flowchart LR
    WEB["Web Browser / CSR"]
    subgraph PI["Raspberry Pi 4"]
        MQTT["Mosquitto"]
    end
    subgraph JETSON["Jetson Orin Nano"]
        HTTP["Web / Flask / Session Auth"]
        GAME["Game Engine"]
        VISION["YOLO26n / TensorRT"]
        LLM["llama-server"]
        DB[("SQLite")]
        BLE["BLE Central"]
        PUB["MQTT Publisher"]
        HTTP --> GAME
        VISION --> GAME
        GAME <--> LLM
        GAME <--> DB
        GAME <--> BLE
        GAME --> PUB
    end
    subgraph ARDUINO["Arduino Nano 33 BLE"]
        FW["Arduino C++ · ArduinoBLE (시연)"]
        SENSOR["온습도 / IMU / 입력"]
        OUTPUT["TFT / LED / Buzzer"]
        SENSOR --> FW
        FW --> OUTPUT
    end
    UNO["Arduino Uno"] -->|5 V 전원| GPS["GY-NEO6MV2 GPS"]
    GPS -->|UART TX → RX| FW
    CAMERA["USB Webcam"] --> VISION
    WEB <-->|HTTP 5000| HTTP
    PUB -->|MQTT TCP 1883| MQTT
    MQTT -->|MQTT WebSocket 9001| WEB
    BLE <-->|BLE GATT| FW
```

## 3. 컴포넌트 책임

| 컴포넌트 | 책임 |
| --- | --- |
| [Jetson](docs/components/jetson.md) | 게임 상태의 기준 저장소 및 상태 변경, 이벤트 처리, 음식 인식, LLM 호출·검증, BLE 제어, SQLite, MQTT 발행 |
| [Arduino](docs/components/arduino.md) | 센서·조작 입력, GPS 산책 기록, BLE 송수신, TFT 애니메이션 및 LED·부저 실행, 실행 ACK |
| [Raspberry Pi](docs/components/raspberry-pi.md) | Mosquitto 브로커 운영 및 웹 구독에 필요한 통신 경로 제공 |
| [Web](docs/components/web.md) | Flask, 세션 인증, 상태·이력 표시, 사용자 입력, HTTP 요청, MQTT 실시간 구독 및 재접속 복구 |
| [Simulator](docs/components/simulator.md) | 가상 Arduino, 가상 Jetson 및 AI 응답을 통한 독립 개발·통합 검증 |
| LLM Training | 별도 담당자의 데이터 구축·학습·모델 변환; 게임 서버와는 LLM 인터페이스를 통해 연동 |

Jetson 내부 모듈의 구체적인 패키지·클래스 구조는 jetson.md에서 정의한다. Web 컴포넌트는 Flask 코드와 인증을 관리한다. 브라우저는 Flask가 게임 데이터 없이 제공하는 HTML/CSS/JS를 로드하고 공통 AJAX(fetch)로 데이터를 조회하는 CSR 방식이다. 독립 프론트엔드 서버와 게임 데이터 SSR을 전제하지 않는다.

## 4. 통신 구성

원본 기획안 6~11페이지에 제시된 경로 및 예정 접속 정보이다. 실제 값과 메시지 계약은 상세 명세에서 확정한다.

| 송신 → 수신 | 프로토콜 | 접속 정보 | 역할 |
| --- | --- | --- | --- |
| Web → Jetson | HTTP/TCP | Jetson IP:5000 | 정적 화면, 세션 인증 및 공통 AJAX 상태·이력 조회, 자연어 명령 |
| Jetson → Raspberry Pi | MQTT/TCP 3.1.1 | Pi IP:1883 | 웹 표시용 상태·이벤트 발행 |
| Raspberry Pi → Web | MQTT over WebSocket | ws://Pi IP:9001/mqtt | 웹 실시간 구독 |
| 게임 엔진 ↔ llama-server | 로컬 HTTP/TCP | 127.0.0.1:8081 | LLM 판단, 함수 호출 및 보고 |
| Arduino ↔ Jetson | BLE GATT | BOODI-12, 서비스 UUID | Notify, Write, 실행 ACK 및 산책 기록 |
| GPS → Arduino Nano 33 BLE | UART | 9600 bps, Nano의 RX 수신 | GPS 위치 수신. 전원 및 핀은 [Arduino 배선](docs/components/arduino.md#3-하드웨어-및-배선) 참조 |

- [HTTP API 명세](docs/specifications/restful-api.md)
- [MQTT 통신 규격](docs/specifications/mqtt-protocol.md)
- [BLE 프로토콜 명세](docs/specifications/ble-protocol.md)
- [LLM 인터페이스 명세](docs/specifications/llm-interface.md)

MQTT 브로커는 게임기 제어의 필수 경로가 아니다. 브라우저는 HTTP를 통해 명령을 요청하고 MQTT는 상태·이벤트를 읽기 전용으로 구독한다.

## 5. 주요 처리 흐름

### 음식 인식 및 물리 액션

```mermaid
sequenceDiagram
    participant A as Arduino
    participant G as Game Engine
    participant V as YOLO
    participant L as LLM
    participant D as SQLite
    participant M as Mosquitto
    A->>G: BLE 메뉴 이벤트 및 센서값
    G->>V: 음식 검출 결과 확인
    V-->>G: 음식 및 신뢰도
    G->>L: 음식, 환경, 캐릭터 상태
    L-->>G: 함수 호출 제안
    Note over G: 함수·인자·조건 검증
    G->>A: BLE 명령 (cmd_id)
    A-->>G: 실행 ACK
    G->>D: 성공 결과와 상태 변경 저장
    G->>M: 상태 및 행동 결과 발행
```

기획안의 음식 인식은 최근 5프레임 중 3프레임 이상의 동일 음식 검출로 확정한다. 구체적인 신뢰도, 시간 제한 및 상태 변경 정책은 관련 명세에서 확정한다. 먹기 이벤트는 성공 ACK를 확인한 경우에만 포만감에 반영한다.

### GPS 산책

Arduino는 BLE 연결 범위를 벗어나도 산책 ID, 캠퍼스 유효 시간 및 지정 지점 방문 정보를 유지한다. 복귀 후 동일한 세션 ID로 기록을 분할 전송한다.

Jetson은 전체 기록을 수신한 뒤 산책 정산, 방문 지점 및 체력 변경을 하나의 SQLite 트랜잭션으로 저장하고 WALK_ACK를 보낸다. 동일한 세션 ID를 다시 받으면 저장된 결과를 확인하고 ACK만 다시 전송한다. Arduino는 정산 ACK를 확인한 후 기록을 비운다.

회복량은 기획안의 잠정 공식인 유효 산책 시간(분) × 1 + 방문 지점 수 × 5 + 동상 방문 보너스 10을 기준으로 한다. 한 번에 최대 40, 체력은 최대 100이다. 계수, 지점 및 경계 조건은 game-rules.md에서 확정한다.

### 웹 대시보드

웹은 Flask에서 게임 데이터 없는 HTML/CSS/JS를 로드한 뒤 세션 인증 및 권한 확인을 거쳐 공통 AJAX로 초기 상태·이력을 조회하고 자연어 명령을 비동기 접수한다. 상태 변경 요청은 CSRF 방어를 적용한다. 결과는 MQTT로 수신하거나 HTTP로 다시 조회한다. MQTT 연결이 끊겨도 게임 로직과 HTTP 조회는 유지한다. 재접속 시 상태를 복구하고 이벤트 식별자로 중복 표시를 방지한다.

## 6. 상태 및 데이터 관리

Jetson의 게임 엔진이 영속적인 게임 상태의 기준이다. Arduino의 상태 화면은 서버의 상태와 실행 명령을 반영한다. 산책 중에는 Arduino가 기록을 임시 보관하며 복귀 후 서버에서 정산한다.

SQLite의 기획상 테이블은 다음과 같다.

| 테이블 | 책임 |
| --- | --- |
| pets | 캐릭터 상태 및 성격 |
| game_events | 이벤트, LLM 판단, 검증 및 보고 |
| walk_sessions | 산책 정산 결과 |
| campus_places | 캠퍼스 지정 지점 |
| walk_visits | 산책별 방문 지점 |

실제 컬럼 및 제약조건은 [table-definition.md](docs/specifications/table-definition.md)에서 관리한다. 외래키 5개를 [DDL](docs/specifications/ddl.sql)에 정의하고 SQLite 연결마다 검사를 켠다. 참조 중인 부모 키의 변경과 행 삭제를 RESTRICT로 제한한다. 기본키와 필요한 인덱스 및 NOT NULL·UNIQUE·DEFAULT를 활용하고 CHECK 등 기타 불필요한 물리 제약은 지양한다. 게임 엔진은 트랜잭션에서 논리 삭제 상태와 필수값, 중복 요청을 검증한다. 모든 자체 애플리케이션 테이블은 공통 관리 컬럼(created_at, updated_at, delete_yn, deleted_at)을 갖는다. DB 공통 일시는 KST yyyy-MM-dd HH:mm:ss TEXT, 논리 삭제 여부는 'Y'/'N'을 사용한다. 세부 기준은 [sqlite.md](docs/guidelines/sqlite.md)를 따른다. event_id, request_id, cmd_id, session_id의 역할 및 중복 방지 정책은 관련 명세에서 확정한다. GATT Write 응답과 장치의 실제 실행 ACK를 구분한다.

## 7. AI 연동 원칙

- YOLO는 음식 검출을 담당하고 LLM은 주어진 인식 결과와 환경·캐릭터 상태를 바탕으로 행동을 제안한다.
- 게임 엔진은 함수 이름, 인자, 실행 조건 및 중복 여부를 검증한다. 허용되지 않은 호출은 실행하지 않고 명세에 정의된 기본 반응을 적용한다.
- LLM은 DB 상태나 물리 장치를 직접 변경하지 않는다. 실제 상태 변경 및 장치 제어는 게임 엔진이 수행한다.
- 기획안의 함수는 feed(food), react(emotion, led, sound), set_sleep(on), get_status()이다. 실제 입력 및 출력 형식, 호출 실패 정책, 모델 선택은 LLM 담당자와 협의한다.
- LLM 학습 영역은 별도 담당이며 서버는 확정된 인터페이스에 의존한다.

## 8. 개발 환경 및 시뮬레이션

Python을 주 개발 언어로 사용한다. 실물 Nano는 Arduino C++로 구동하고 Jetson은 Python Bleak로 연결한다. [시연 절차](arduino/nano-game/README.md)는 게임용 BLE 계약을 따른다. BLE GATT, 내장 IMU, LCD·센서 드라이버, 저장 공간 및 메모리를 실제 보드에서 검증해야 한다.

simulator/arduino는 Jetson 개발에 필요한 장치 이벤트 및 응답을 가상화한다. simulator/jetson은 Arduino 개발에 필요한 서버 측 명령과 AI 관련 응답을 가상화하는 영역이다. 실제 BLE 사용 여부 및 가상 전송 방식은 simulator.md에서 확정한다. 실제 Jetson 애플리케이션이 AI 가상 응답을 사용할 수 있는 연동 경계도 관련 문서에서 정의한다.

실제 장치와 가상 구현은 동일한 승인된 인터페이스 계약을 따른다. Jetson, Raspberry Pi 및 Simulator의 컨테이너 기반 실행 환경은 Docker Compose로 구성한다. 인프라 설정은 별도 파일로 관리하고 환경·서비스별 호스트 로컬 데이터 디렉터리를 bind mount로 연결한다. Jetson의 GPU, BLE, USB 카메라 및 보드별 제약은 실제 환경에서 검증한다. 상세 기준은 [docker.md](docs/guidelines/docker.md)를 따른다.

## 9. 안정성, 보안 및 관측

- BLE 재연결, 명령 재시도 및 중복 실행 방지의 상세 정책을 정의한다.
- MQTT 브로커 장애가 핵심 게임 로직을 중단시키지 않도록 한다.
- Flask는 보호 API의 세션 인증·인가와 상태 변경 요청 CSRF 검증을 수행한다. 인증 전에는 게임 데이터 접근을 거절한다.
- MQTT 인증과 발행·구독 권한을 분리한다. 브라우저에는 읽기 전용 권한을 적용한다. Flask 세션과 MQTT 계정 인증은 별개이다.
- BLE 페어링·본딩·암호화 지원과 신뢰 장치 검증을 실제 보드에서 확인하고 방식은 BLE 명세에서 확정한다.
- HTTPS/TLS/WSS는 초기 필수 범위에서 제외하고 HTTP/MQTT 평문 통신은 신뢰된 팀 전용망에서만 사용한다. 인증만으로 전송 중 도청·변조를 막을 수 없으며 외부 공개하지 않는다.
- 서버 입력 및 LLM 함수 호출을 검증하고 게임 상태 변경을 게임 엔진으로 제한한다.
- 이벤트 식별자를 사용하여 센서 입력, AI 판단, BLE 명령·ACK 및 보고를 추적한다.
- 추론 지연, 성공률, 모델별 정확도, 메모리 및 전력 등은 실제 측정 후 기록한다.

세부 로그 정책은 [logging.md](docs/guidelines/logging.md), 통신 및 데이터 보안 공통 정책은 [security.md](docs/guidelines/security.md), 상세 계약은 관련 컴포넌트 및 명세에서 정의한다.

## 10. 미결정 및 검증 필요 사항

| 항목 | 필요한 결정 또는 검증 | 관련 문서 |
| --- | --- | --- |
| Arduino | ArduinoBLE·IMU·LCD·센서 지원, 플래시/RAM 및 전원 예산 | arduino.md |
| BLE | 바이트 레이아웃, ACK 상태, 분할 전송, 시간 제한 및 재시도 | ble-protocol.md |
| LLM | 모델 및 함수 호출 형식, 실패·시간 제한 정책 | llm-interface.md |
| 게임 규칙 | 초기값, 수치 변화, 임계값, GPS 경계·기록 보존 | game-rules.md |
| DB·HTTP·MQTT | 상세 스키마, 비동기 요청·장치 실행 상태, 오류 및 재연결 처리 | 관련 상세 명세 |
| Docker | 보드별 실행·장치 접근 방식 및 개발 환경 | docker.md |
| Simulator | 실제 및 가상 전송 방식과 AI 대체 방식 | simulator.md |
| Web | 화면별 기능 및 UI 구성 | web.md, ui-design.md |
| 인증 | 로그인/로그아웃/CSRF API, 계정 초기화·세션 저장·만료, MQTT 읽기 자격 증명 전달, BLE 보안 지원 및 방식 | security.md, REST API/DB/MQTT/BLE 명세 |

미정 항목은 구현 승인으로 간주하지 않는다. 각 컴포넌트 및 상세 명세를 최신화하고 합의한 후 해당 기능을 개발한다.

## 11. 출처 및 변경 원칙

원본 기획안 「부디버디 (Boodi Buddy) 기획안 상세 ver」의 2~13페이지와 17~19페이지의 게임·통신·AI·데이터 설계를 기준으로 한다. 이후 합의된 Python 중심 개발, MicroPython 검토 후 실물 C++ 적용, Simulator 병행 검증 및 문서 관리 체계는 프로젝트 개발 방향으로 반영하였다.

상세 설계 변경은 [AGENTS.md](AGENTS.md)의 절차에 따라 협의하고 관련 문서를 함께 최신화한다.
