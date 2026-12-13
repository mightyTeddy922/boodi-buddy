# AGENTS.md

이 문서는 Boodi Buddy 저장소에서 작업하는 개발자와 AI 개발 에이전트의 공통 작업 지침이다. 프로젝트의 목적은 [README.md](README.md), 전체 시스템 구조는 [ARCHITECTURE.md](ARCHITECTURE.md)를 확인한다.

## 1. 필수 개발 원칙

- 본 프로젝트는 문서 중심 개발(Document-Driven Development)을 원칙으로 한다.
- 모든 개발 작업은 승인된 컴포넌트 정의, 개발 가이드라인, 상세 명세에 근거해야 한다.
- 문서에 정의되지 않은 기능이나 변경 요청의 구현은 거부한다. 누락된 문서, 불명확한 내용 및 필요한 결정을 사용자에게 보고하고, 명세 작성 또는 변경 합의 이후에만 개발을 재개한다.
- 빈 문서, 미정(TBD) 항목, 예시 및 가안은 구현 승인을 의미하지 않는다.
- 불가피하게 기존 문서와 다른 개발이 필요한 경우 변경 사유와 영향 범위를 먼저 확인하고, 사용자와 협의한 후 관련 문서를 최신화하여 구현한다. 이미 발견된 코드와 문서의 불일치도 숨기지 않고 보고한다.
- 명시적 요청 없이 기능 범위, 기술 스택, 외부 인터페이스, 데이터 구조 및 다른 담당자의 개발 영역을 변경하지 않는다.
- 요청 범위 밖의 기능 추가, 리팩터링, 의존성 도입을 금지한다.
- 코드와 문서는 같은 변경 작업에서 정합성을 확보한다. 검증하지 않은 기능을 완료로 보고하지 않는다.

## 2. 문서 탐색 및 기준

작업 전 해당 컴포넌트 문서와 관련 가이드라인 및 명세서를 함께 읽는다. 서로 충돌하는 정의가 있다면 임의로 선택하거나 보완하지 않고 사용자에게 확인한다.

### 개발 가이드라인

| 문서 | 책임 |
| --- | --- |
| [python.md](docs/guidelines/python.md) | Python 공통 및 MicroPython 환경별 개발 규칙 |
| [html.md](docs/guidelines/html.md) | HTML 구조 및 접근성 |
| [javascript.md](docs/guidelines/javascript.md) | JavaScript 및 브라우저 동작 |
| [css.md](docs/guidelines/css.md) | CSS 및 스타일 작성 |
| [sqlite.md](docs/guidelines/sqlite.md) | SQLite 개발과 트랜잭션 |
| [mqtt.md](docs/guidelines/mqtt.md) | MQTT 통신 원칙 |
| [docker.md](docs/guidelines/docker.md) | 컨테이너 및 개발 환경 |
| [logging.md](docs/guidelines/logging.md) | 로그, 이벤트 추적 및 오류 기록 |
| [ui-design.md](docs/guidelines/ui-design.md) | 공통 UI 디자인 및 사용성 |
| [security.md](docs/guidelines/security.md) | 공통 인증·인가, 입력 검증, 통신 및 비밀정보 보안 |

### 컴포넌트 및 개발 위치

| 컴포넌트 | 정의 문서 | 개발 위치 |
| --- | --- | --- |
| Jetson | [jetson.md](docs/components/jetson.md) | jetson/ |
| Arduino | [arduino.md](docs/components/arduino.md) | arduino/ |
| Raspberry Pi | [raspberry-pi.md](docs/components/raspberry-pi.md) | raspberry-pi/ |
| Simulator | [simulator.md](docs/components/simulator.md) | simulator/ |
| Web | [web.md](docs/components/web.md) | web/ |

### 상세 명세

| 문서 | 책임 |
| --- | --- |
| [restful-api.md](docs/specifications/restful-api.md) | HTTP API 요청·응답 |
| [table-definition.md](docs/specifications/table-definition.md) | 테이블, 컬럼 및 제약조건 |
| [ddl.sql](docs/specifications/ddl.sql) | SQLite 스키마 생성 |
| [seed-dev.sql](docs/specifications/seed-dev.sql) | 개발·검증용 초기 데이터 |
| [seed-prod.sql](docs/specifications/seed-prod.sql) | 운영 필수 초기 데이터 |
| [mqtt-protocol.md](docs/specifications/mqtt-protocol.md) | MQTT 버전, 연결, 토픽, 메시지, QoS, Retain, 인증 및 장애 복구 계약 |
| [ble-protocol.md](docs/specifications/ble-protocol.md) | GATT, 패킷, 명령 및 ACK |
| [llm-interface.md](docs/specifications/llm-interface.md) | LLM 요청·응답과 함수 호출 계약 |
| [game-rules.md](docs/specifications/game-rules.md) | 캐릭터 상태, 게임 규칙 및 수치 계산 |

restful-api.md에서 HTTP API 계약을 관리하며 별도의 OpenAPI 파일을 기본 구성에 추가하지 않는다. ERD는 테이블 정의 확정 이후 필요에 따라 별도 생성한다. 문서 간 동일한 정의를 중복 관리하지 않는다. 기술 사용 규칙은 가이드라인, 기능과 책임은 컴포넌트, 구체적인 계약과 데이터 구조는 상세 명세에 정의하고 다른 문서에서는 상대 경로 링크로 참조한다.

## 3. 개발 계획 관리

모든 기능 개발은 docs/plans/ 아래의 계획 문서를 통해 관리한다. 파일명은 컴포넌트-기능.md 형식을 따른다. 컴포넌트 이름은 jetson, arduino, raspberry-pi, simulator, web 중 해당 담당 영역을 사용한다.

예: jetson-game-engine.md, arduino-gps.md, web-dashboard.md

| 경로 | 상태 및 이동 조건 |
| --- | --- |
| [requested](docs/plans/requested/) | 요청 등록, 관련 명세 확인, 개발 범위·완료 기준 정의 |
| [progress](docs/plans/progress/) | 명세와 계획이 합의된 후 구현 및 검증 진행 |
| [completed](docs/plans/completed/) | 개발·필수 검증·관련 문서 최신화가 모두 완료됨 |

- 동일한 계획 문서를 복제하지 않고 상태에 따라 이동한다. 이동 시 문서를 가리키는 링크도 최신화한다.
- 계획 문서에는 컴포넌트, 기능, 목적, 범위, 관련 문서 링크, 작업 체크리스트, 검증 방법 및 결과, 완료 기준, 변경 사항과 미해결 사항을 기록한다.
- 작업 중 문제가 발생하면 progress에 유지하고 원인, 영향 및 필요한 조치를 기록한다.
- 이미 완료된 기능에 대한 별도 변경 요청은 새로운 계획으로 관리하며 기존 완료 이력을 보존한다. 파일명 충돌은 사용자와 협의하여 해소한다.
- 여러 컴포넌트가 연관되는 작업은 관련 계획과 인터페이스를 서로 참조하고 변경 범위를 확인한다.
- 단순 문서 작성·정리 요청은 기능 구현과 구분한다. 승인된 문서화 작업 자체는 수행할 수 있으나 이를 근거로 승인되지 않은 기능을 구현하지 않는다.

## 4. 개발 절차

1. 요청 범위 및 관련 문서를 확인한다.
2. 명세 누락·충돌이 있는지 검토한다. 문제가 있으면 구현을 중단하고 사용자에게 보고한다.
3. requested에 기능별 개발 계획을 등록한다.
4. 착수 조건을 충족하면 계획을 progress로 이동한다.
5. 승인된 명세에 따라 최소 범위로 구현하고 계획의 진행 내역을 갱신한다.
6. 정의된 검증을 수행하고 결과 및 미검증 항목을 기록한다.
7. 변경된 인터페이스, 명세 및 실행 절차를 관련 문서에 반영하고 정합성을 확인한다.
8. 관련 상세 명세 및 SQL이 실제 구현과 일치하는지 확인하고 완료 기준을 모두 충족한 경우에만 계획을 completed로 이동한다.
9. 변경 파일, 검증 결과, 제한 사항 및 남은 문제를 사용자에게 보고한다.

## 5. 기술 및 명명 규칙

- 주 개발 언어는 Python이다. Arduino는 MicroPython을 우선 검토하며 실물 검증 실패 시 다른 언어로 임의 전환하지 않는다.
- 웹은 HTML, CSS, JavaScript 기반 CSR을 사용한다. Flask는 게임 데이터 없는 화면·정적 자원 및 REST API를 제공하고 브라우저는 공통 AJAX(fetch)와 MQTT 모듈을 사용한다. SSR 게임 데이터 주입과 별도 프론트엔드 프레임워크를 임의 도입하지 않는다.
- 모든 개발에서 security.md를 확인한다. 세션 인증·인가·CSRF, MQTT 인증·ACL, 서버 측 검증을 적용한다. HTTPS/TLS/WSS는 초기 필수 범위가 아니며 평문 통신은 팀 전용 신뢰망에서만 허용한다. 실물 BLE 보안 지원 확인 및 미지원 시 보고·협의가 필요하다.
- 명명 규칙은 각 언어와 기술의 표준 및 관례를 따르고 구체적 규칙은 관련 가이드라인에 정의한다. 모든 파일에 kebab-case를 강제하지 않는다. 단, 개발 계획 파일명은 3절의 규칙을 따른다.
- 프로젝트 문서는 한국어를 기본으로 작성하되 코드 식별자와 프로토콜 원문을 유지한다.
- 비밀번호, 토큰 및 개인 정보는 소스·로그·문서에 기록하지 않는다. 필요한 제외 규칙은 .gitignore에 반영하고 실제 비밀값은 커밋하지 않는다.
- llm-training/은 별도 담당자 영역이다. 명시적인 요청 없이 파일을 추가하거나 수정하지 않는다. LLM 연동은 llm-interface.md에 정의된 계약으로 수행한다.

## 6. 검증 및 작업 완료 기준

- 검증 방법과 기대 결과를 계획에 명시하고 실제 결과를 기록한다.
- 독립적인 가상 구현을 통해 장비나 모델이 준비되지 않아도 승인된 인터페이스를 검증할 수 있도록 한다.
- Simulator 결과와 실제 장비 결과를 구분한다. 가상 검증을 실물 검증으로 보고하지 않는다.
- 필요한 검증 코드와 실행 절차는 해당 컴포넌트 내부에 관리한다. 최상위 tests/ 디렉터리를 추가하지 않는다.
- 정의된 검증 명령이 있다면 우선 사용하고, 실패하거나 실행할 수 없는 검증은 사유와 결과를 보고한다.
- 관련 보안 요구사항의 정상 및 거절 사례를 검증한다. 인증·인가 우회 또는 미검증 보안 기능을 완료로 보고하지 않는다.
- 완료 기준을 만족하지 못한 작업은 progress에 남긴다. 문서 변경만으로 검증 완료를 선언하지 않는다.

## 7. 상세 명세 및 SQL 변경 관리

- docs/specifications/는 기능 간 계약과 구현에 필요한 명세 및 실행 가능한 SQL 원본을 관리하는 위치이다.
- 개발 시작 전 사용자는 명세, DDL 및 초기 개발 데이터를 수정할 수 있다. 작업 착수 전 관련 파일의 최신 내용을 확인하고 사용자가 변경한 내용을 기준으로 개발한다. 빈 파일과 미정 항목은 구현 승인으로 간주하지 않는다.
- table-definition.md는 테이블의 논리적 정의, ddl.sql은 SQLite 스키마를 재현하는 SQL, seed-dev.sql은 개발·검증용 초기 데이터, seed-prod.sql은 실제 운영에 필요한 필수 초기 데이터를 재현하는 SQL로 관리한다. 스키마 생성 후 대상 환경에 맞는 초기 데이터 SQL만 적용한다. 운영에 테스트 데이터를 넣지 않으며, 어느 SQL에도 실제 개인정보, 비밀번호 및 토큰을 넣지 않는다. 두 초기 데이터 SQL의 공통 필수 기준 데이터는 일관되게 유지한다.
- SQLite의 외래키는 table-definition.md와 ddl.sql에 함께 정의한다. 연결마다 트랜잭션 시작 전에 PRAGMA foreign_keys = ON을 적용한다. 참조 중인 부모 키 변경과 물리 삭제는 RESTRICT로 제한한다. 기본키와 필요한 인덱스 및 NOT NULL·UNIQUE·DEFAULT를 활용하고 CHECK 등 기타 불필요한 물리 제약은 지양하며 필수값·참조·중복 및 삭제 정책을 서버의 트랜잭션으로 검증한다. 모든 자체 애플리케이션 테이블은 created_at, updated_at, delete_yn, deleted_at을 마지막에 동일 순서로 정의한다. DB 일시는 KST yyyy-MM-dd HH:mm:ss 형식의 TEXT로 관리하고 삭제 여부는 TEXT 'Y'/'N'(기본 'N')으로 기록한다. 논리 삭제를 기본으로 한다. 상세 규칙은 sqlite.md를 따른다.
- 개발 과정에서 API, 데이터 구조, SQL, MQTT 토픽, BLE 프로토콜, LLM 인터페이스 또는 게임 규칙이 변경되면 관련 상세 명세 및 SQL을 같은 작업에서 반드시 최신화한다.
- 기존 합의된 계약이나 기능 범위를 변경할 필요가 있다면 변경 사유와 영향 범위를 사용자에게 보고하고 협의 후 문서를 수정한 뒤 구현한다. 변경 사항, 관련 파일 및 검증 결과는 해당 개발 계획에 기록한다.
- 테이블 정의 변경 시 table-definition.md, ddl.sql, seed-dev.sql, seed-prod.sql 및 관련 구현의 정합성을 검토한다. 기존 DB에 대한 마이그레이션이 필요하면 별도 계획에서 정의하며 기존 데이터를 임의 삭제하거나 덮어쓰지 않는다.
- 서로 분리된 검증용 SQLite 환경에서 ddl.sql과 seed-dev.sql, ddl.sql과 seed-prod.sql의 순차 적용 가능 여부, 제약조건 및 환경별 초기 데이터의 적합성을 각각 검증한다. 실제 운영 DB에서 개발용 SQL을 실행하지 않는다. 실제 구현 및 명세가 불일치하거나 필수 검증이 미완료인 경우 개발 계획을 completed로 이동하지 않는다.

## 8. 현재 초기화 상태

README.md, AGENTS.md, ARCHITECTURE.md는 상위 방향을 정의한다. 세부 가이드라인, 컴포넌트 및 명세 문서가 비어 있는 동안에는 관련 기능의 구현을 시작하지 않는다. 빈 폴더의 .gitkeep은 Git 추적을 위한 파일이며 실행 코드가 아니다.
