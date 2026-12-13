# 테이블 정의서

> 상태: 기본 펫 세 마리와 현재 선택을 저장하는 활성 펫 테이블을 포함한다. 후속 검토 항목은 7절에서 관리한다.

## 1. 작성 기준

- 원본: 「부디버디 기획안 상세 ver」 17~19페이지, 7 SQLite 데이터베이스 설계, 그림 8 및 표 2~6.
- 개발 정책: [SQLite 가이드라인](../guidelines/sqlite.md), [보안 가이드라인](../guidelines/security.md), [시스템 아키텍처](../../ARCHITECTURE.md).
- 원본 테이블명·업무 컬럼명·SQLite 타입·기본키를 유지한다. 단, 제출 전 필수 기능인 비동기 웹 요청 추적 및 실행 결과 처리를 위해 game_events에 request_id와 execution_status를 추가하고 validation_status의 NULL 허용을 변경한다. 이 세 가지 변경은 원본에 대한 구현 우선 보완이다. 원본의 업무 범위 및 값 범위는 서버 검증 규칙으로 반영한다.
- 이후 합의한 공통 데이터 관리 컬럼, KST 일시 형식 및 논리 삭제 정책을 적용한다.
- 기본키, NOT NULL, 필요한 UNIQUE·DEFAULT 및 인덱스를 활용한다. 물리 FOREIGN KEY/REFERENCES와 CHECK는 기본 DDL에 정의하지 않는다. 논리적 참조 관계 및 값 범위는 문서와 서버 검증으로 관리한다.
- 원본의 PRAGMA foreign_keys = ON을 통한 참조 강제 방향은 이후 합의한 물리 FK 미정의 정책으로 변경한다.
- NOT NULL의 O/X는 물리 제약 적용 여부이다. Key는 물리 기본키(PK) 등을 뜻하며 논리적 FK는 별도 관계란에 정의한다. 기본값 '-'는 DEFAULT를 지정하지 않음을, '미정'은 협의가 필요한 값을 의미한다. 'NULL(암시적)'은 별도 DEFAULT 없이 NULL 허용인 컬럼이다.
- 비동기 요청 중복 방지를 위한 game_events.request_id의 UNIQUE는 필수 적용한다. 그 외 추가 인덱스는 후보로 표시하고 검토 후 DDL에 반영한다.

## 2. 테이블 목록

| 번호 | 테이블명 | 한글명 | 업무 컬럼 수 | 공통 컬럼 포함 | 기본키 |
| ---: | --- | --- | ---: | ---: | --- |
| 1 | pets | 펫 정보 | 8 | 12 | pet_id |
| 2 | game_events | 게임 이벤트 이력 | 10 | 14 | event_id |
| 3 | walk_sessions | 산책 정산 이력 | 5 | 9 | session_id |
| 4 | campus_places | 캠퍼스 지정 지점 | 5 | 9 | place_id |
| 5 | walk_visits | 산책 방문 지점 이력 | 2 | 6 | (session_id, place_id), 복합 기본키 |
| 6 | active_pet | 게임기의 활성 펫 | 2 | 6 | selection_id |

총 6개 테이블, 56개 컬럼(공통 컬럼 반복 포함).

## 3. 공통 데이터 관리 컬럼

모든 자체 애플리케이션 테이블 마지막에 아래 4개 컬럼을 동일 순서로 배치한다. 각 테이블의 전체 컬럼 정의에서도 생략하지 않는다.

| 컬럼명 | 한글명 | 타입 | NOT NULL | 물리 Key | 기본값 | 설명 |
| --- | --- | --- | :---: | --- | --- | --- |
| created_at | 생성 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | 최초 생성 일시(KST) |
| updated_at | 수정 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | 최종 변경 일시(KST) |
| delete_yn | 삭제 여부 | TEXT | O | - | `'N'` | N: 정상, Y: 삭제 |
| deleted_at | 삭제 일시 | TEXT | X | - | `NULL` | 논리 삭제 일시(KST) |

- 시간대: KST(UTC+09:00). 저장 타입: TEXT. 형식: yyyy-MM-dd HH:mm:ss. 예: `2026-12-12 09:30:00`.
- 생성 시 두 일시를 동일 시각으로 설정하고 delete_yn='N', deleted_at=NULL을 사용한다. 수정·논리 삭제·승인된 복구 시 updated_at은 애플리케이션에서 갱신한다.
- 논리 삭제 시 delete_yn='Y', deleted_at과 updated_at은 동일 현재 시각이다. 일반 업무 조회는 delete_yn='N'을 조건으로 사용한다.
- 복구가 승인된 경우 delete_yn='N', deleted_at=NULL로 변경한다. 생성 일시는 유지한다.
- Y/N 허용값, 업무 값 범위, 논리 참조 및 삭제 상태 일관성은 서버가 검증한다. 물리 FK, CHECK, 자동 갱신 TRIGGER는 생성하지 않는다.
- 이력 테이블에도 공통 컬럼은 포함하지만 일반 수정·삭제 기능까지 허용하는 것은 아니다. ID 및 복합 기본키는 논리 삭제 후에도 재사용하지 않는다.
- JSONL 로그의 시간 형식은 logging.md를 따르며 DB 일시 형식과 구분한다.

## 4. 상세 테이블 정의

### 4.1 pets — 펫 정보

펫 개체별 캐릭터, 성격 및 현재 게임 상태를 관리한다.

출처: 기획안 18페이지 표 2.

| 컬럼명 | 한글명 | 타입 | NOT NULL | 물리 Key | 기본값 | 설명 |
| --- | --- | --- | :---: | --- | --- | --- |
| pet_id | 펫 ID | INTEGER | O | PK | - | 펫 개체 식별자 |
| character_code | 캐릭터 코드 | TEXT | O | - | - | 상상부기 등 캐릭터 코드 |
| name | 표시 이름 | TEXT | O | - | - | 펫의 표시 이름 |
| satiety | 포만감 | INTEGER | O | - | - | 0~100 |
| happiness | 행복도 | INTEGER | O | - | - | 0~100 |
| energy | 체력 | INTEGER | O | - | - | 0~100 |
| sleeping | 수면 여부 | INTEGER | O | - | - | 0: 수면 아님, 1: 수면 중 |
| traits_json | 성격 및 음식 선호 정보 | TEXT | O | - | - | 식탐·활발함·까칠함 및 선호·비선호 음식 JSON |
| created_at | 생성 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | 최초 생성 일시(KST) |
| updated_at | 수정 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | 상태 및 레코드 최종 수정 일시(KST) |
| delete_yn | 삭제 여부 | TEXT | O | - | `'N'` | N: 정상, Y: 삭제 |
| deleted_at | 삭제 일시 | TEXT | X | - | `NULL` | 논리 삭제 일시(KST) |

**키 및 인덱스**

- 기본키: pet_id
- 논리 FK: 없음
- 인덱스: 기본키 인덱스 외 추가 인덱스는 조회 패턴 확인 후 결정한다. character_code의 유일성은 원본에 정의되어 있지 않으므로 UNIQUE를 지정하지 않는다.

**데이터 검증 및 관리**

- 포만감·행복도·체력은 정수 0~100, sleeping은 정수 0 또는 1로 검증한다. 범위 CHECK는 DDL에 생성하지 않는다.
- 개발 시드에서 traits_json은 정수 appetite·activity·pickiness와 음식 코드 문자열 배열 liked_foods·disliked_foods를 사용한다. 게임 규칙과 LLM 연동의 허용 범위는 game-rules.md와 llm-interface.md에서 관리한다. JSON 형식 및 값은 서버에서 검증한다.
- 원본 updated_at은 상태 수정 시각(UTC)이었으나 합의에 따라 공통 updated_at(KST)으로 통합한다.
- 펫 생성 시 네 상태값을 명시한다. 초기 캐릭터는 상상부기(`sangsang_bugi`), 한성냥이(`nyangi`), 상찌(`sangjji`)다. 초기값과 성격 JSON은 [개발 초기 데이터](seed-dev.sql)와 [운영 초기 데이터](seed-prod.sql)에 기록한다.
- 이벤트 또는 산책 이력이 연결된 펫의 삭제·복구 허용 범위는 협의한다. 자동 연쇄 삭제는 하지 않는다.

### 4.2 game_events — 게임 이벤트 이력

먹이 인식, 환경 변화, 산책 복귀 등의 이벤트 입력, LLM 판단·검증 및 보고를 저장한다. 수면 상태로 전이할 때 같은 트랜잭션에서 `sleep_started` 이벤트를 기록한다. 수면 시작 시각은 해당 펫의 최신 유효 `sleep_started.created_at`을 사용한다. 이 이벤트는 `input_json`에 빈 객체를 저장하고 `execution_status`는 `success`, `report_text`는 NULL로 기록한다.

출처: 기획안 18페이지 표 3. 필수 보완 근거: 8~10페이지 3.4~3.6절의 BLE 성공 ACK, 비동기 HTTP 요청, request_id 중복 방지 및 SQLite 결과 조회 요구사항.

| 컬럼명 | 한글명 | 타입 | NOT NULL | 물리 Key | 기본값 | 설명 |
| --- | --- | --- | :---: | --- | --- | --- |
| event_id | 이벤트 ID | TEXT | O | PK | - | 이벤트 고유 식별자 |
| request_id | 웹 요청 ID | TEXT | X | UNIQUE | NULL(암시적) | HTTP 자연어 요청 추적 ID; 웹 요청 아닌 이벤트는 NULL |
| pet_id | 펫 ID | INTEGER | O | - | - | 대상 펫 ID(논리 FK) |
| event_type | 이벤트 유형 | TEXT | O | - | - | 먹이 인식, 환경 변화, 산책 복귀 등 |
| input_json | 입력 정보 | TEXT | O | - | - | 검출 결과·센서값·요청 등 JSON |
| function_name | 함수명 | TEXT | X | - | NULL(암시적) | 선택한 함수명; 호출 없음은 NULL |
| function_args_json | 함수 인자 | TEXT | X | - | NULL(암시적) | 함수에 전달한 인자 JSON |
| validation_status | 검증 상태 | TEXT | X | - | NULL(암시적) | accepted / fallback / no_call; 판단 전 또는 판단을 완료하지 못한 경우 NULL |
| execution_status | 실행 상태 | TEXT | O | - | `'pending'` | pending / processing / success / failed / unknown |
| report_text | 행동 보고 | TEXT | X | - | NULL(암시적) | 대시보드 표시용 한국어 보고 |
| created_at | 생성 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | 이벤트 기록 생성 일시(KST); 원본 이벤트 시각 통합 |
| updated_at | 수정 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | 최종 변경 일시(KST) |
| delete_yn | 삭제 여부 | TEXT | O | - | `'N'` | N: 정상, Y: 삭제 |
| deleted_at | 삭제 일시 | TEXT | X | - | `NULL` | 논리 삭제 일시(KST) |

**키 및 인덱스**

- 기본키: event_id
- 유일성 제약: request_id (웹 요청에만 값 지정, 전역 유일; NULL은 여러 건 허용). 논리 삭제 후에도 같은 ID를 재사용하지 않는다. UNIQUE가 제공하는 인덱스 외 별도 단일 request_id 인덱스를 중복 생성하지 않는다.
- 논리 FK: pet_id → pets.pet_id (N:1)
- 인덱스: idx_game_events_pet_id_created_at (pet_id, created_at): 펫별 최신 이벤트·이력 조회용 후보.

**데이터 검증 및 관리**

- event_id의 유일성은 기본키로 보장한다. 이벤트 재수신 시 동일 이벤트로 인한 상태 중복 변경을 방지한다.
- pet_id의 참조 대상 존재와 신규 처리 가능 상태를 서버에서 검증한다.
- input_json 및 function_args_json은 명세에 맞는 JSON 구조를 검증한다. 비밀번호·토큰·개인정보 등 불필요한 민감정보를 저장하지 않는다.
- validation_status는 판단 완료 후 accepted, fallback, no_call 중 하나로 검증한다. 판단 전 및 판단 실패로 결과가 확정되지 않은 경우 NULL로 유지한다. function_name 및 function_args_json의 NULL 허용 조건과 실제 이벤트 유형 목록은 관련 명세에서 확정한다.
- execution_status는 전체 요청/이벤트 실행 결과를 나타내며 LLM 판단의 유효성과 별도로 관리한다. 장치 동작이 필요 없는 상태 조회/대화도 정상 처리 및 결과 저장이 완료되면 success로 처리한다.

| execution_status | 의미 |
| --- | --- |
| pending | 접수되어 실행 전 |
| processing | 처리 중 |
| success | 실제 요구 동작 및 결과 저장 완료 |
| failed | 처리 실패가 확인됨 |
| unknown | BLE ACK 유실 또는 처리 중 장애 등으로 실제 실행 결과를 확정할 수 없음 |

- 웹 명령은 큐 접수 가능 여부와 요청 유효성을 확인한 뒤 request_id와 input_json, 대상 pet_id, pending 상태를 영속적으로 확보하고 202를 반환한다. 큐 접수가 실패하면 503 처리하고 실행 가능한 pending 행만 남지 않도록 접수 실패를 정리한다. 큐/DB 경계의 상세 계약은 REST API 명세에서 확정한다.
- 동일 request_id에 대해 원래 요청 내용과 대상이 일치하는지 확인하고 중복 실행하지 않는다. 서로 다른 요청에 같은 ID가 사용되면 거절한다. 처리 중/완료 결과는 저장된 상태에 따라 조회한다. 권한 검증은 항상 적용한다. DB에는 필요한 정제된 요청 및 결과만 보관한다.
- 처리 시작 시 processing을 저장하고 성공한 게임 상태 갱신과 이벤트 success 및 report_text 저장은 같은 DB 트랜잭션에서 완료한다. BLE 동작이 필요한 경우 성공 ACK를 확인한 후에만 성공으로 처리한다. 장치 실패가 확인되면 failed, ACK 유실 등 실제 동작 여부가 불명확하면 unknown으로 기록하고 성공으로 추정하지 않는다.
- HTTP 결과 조회 및 MQTT 발행은 확정된 event_id, request_id, report_text를 활용한다. 실패/미확인 응답 형식 및 상태 코드는 REST API/MQTT 명세에서 결정한다. MQTT 발행 실패만으로 커밋된 게임 결과를 실패로 되돌리지 않는다.
- Simulator 게임 모드의 ACTION 보고는 `event_type=action`으로 저장한다. `input_json`에는 BLE 명령 ID 및 동작·LED·부저 코드가 들어간다. 동일 명령 재전송은 기존 이벤트 ID를 사용하며 미확인 상태만 확인된 결과로 바뀐다. [시뮬레이터 사용법](simulator-usage.md)
- Simulator 밥 주기는 `event_type=feed`로 저장한다. `input_json`에는 음식, 온습도, 거절 사유와 BLE 명령 ID를 기록한다. 동일 명령의 성공 ACK를 한 번만 정산하며, 같은 트랜잭션에서 대상 펫의 포만감과 이벤트 결과를 확정한다.
- 재시작 시 미완료 행을 확인하고 실제 동작이 이미 발생했을 가능성이 있는 processing/unknown 건은 자동 재실행하지 않는다. pending 복구 또는 실패 처리 절차는 개발 계획에서 확정한다. SQLite의 유일성만으로 BLE 외부 동작의 정확히 한 번 실행을 보장한다고 가정하지 않는다.
- cmd_id, ACK 세부 결과, 오류 종류 및 처리 시간은 기존 공통 JSONL 로그에서 event_id/request_id와 연결한다. 현재 제출 범위에서는 이들을 위한 추가 DB 컬럼을 생성하지 않는다.
- 원본 created_at은 이벤트 시각(UTC)이며 공통 created_at(KST)으로 통합한다. 이벤트 시각과 실제 DB 생성 시각이 달라질 수 있는 경우 별도 발생 시각 컬럼 필요 여부를 검토한다. 그 전까지 별도 컬럼을 임의 추가하지 않는다.
- pending/processing에서 결과를 확정하기 위한 시스템 내부 갱신은 허용한다. 이력의 일반 수정·삭제 기능을 제공하는 것은 아니다. 실제 변경 권한과 보존 정책은 별도 협의한다.

### 4.3 walk_sessions — 산책 정산 이력

GPS로 확인한 교내 유효 산책 시간과 실제 체력 회복 정산 결과를 저장한다.

출처: 기획안 19페이지 표 4.

| 컬럼명 | 한글명 | 타입 | NOT NULL | 물리 Key | 기본값 | 설명 |
| --- | --- | --- | :---: | --- | --- | --- |
| session_id | 산책 세션 ID | TEXT | O | PK | - | 재연결·재전송에도 동일한 산책 ID |
| pet_id | 펫 ID | INTEGER | O | - | - | 체력이 회복된 펫 ID(논리 FK) |
| campus_minutes | 교내 유효 산책 시간 | INTEGER | O | - | - | GPS로 확인한 유효 시간(분), 0 이상 |
| hp_gain | 체력 회복량 | INTEGER | O | - | - | 상한을 적용한 실제 체력 증가량, 0 이상 |
| settled_at | 정산 완료 일시 | TEXT | O | - | - | 정산 완료 시각(KST) |
| created_at | 생성 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | 최초 생성 일시(KST) |
| updated_at | 수정 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | 최종 변경 일시(KST) |
| delete_yn | 삭제 여부 | TEXT | O | - | `'N'` | N: 정상, Y: 삭제 |
| deleted_at | 삭제 일시 | TEXT | X | - | `NULL` | 논리 삭제 일시(KST) |

**키 및 인덱스**

- 기본키: session_id
- 논리 FK: pet_id → pets.pet_id (N:1)
- 인덱스: idx_walk_sessions_pet_id_settled_at (pet_id, settled_at): 펫별 산책 이력 조회용 후보.

**데이터 검증 및 관리**

- campus_minutes 및 hp_gain은 0 이상의 정수로 검증한다. 회복 공식·회복 상한과 체력 상한은 game-rules.md에서 확정한다.
- settled_at은 실제 정산 완료 시각이며 데이터 관리용 created_at/updated_at과 별개의 업무 컬럼으로 유지한다. 원본 UTC 표기를 KST로 변경한다.
- 새 세션 정산 결과, 방문 지점 기록 및 펫 체력 변경은 동일 SQLite 트랜잭션에서 저장한다. 커밋 이후 WALK_ACK를 보낸다.
- 이미 저장된 동일 session_id를 재수신하면 기존 정산 결과를 확인하고 체력을 다시 증가시키지 않는다. 논리 삭제 여부와 관계없이 ID 재사용으로 중복 정산하지 않는다. 삭제된 세션 재수신 시 응답 계약은 BLE 명세에서 확정한다.
- 방문 지점이 0개여도 산책 세션은 성립할 수 있다.

### 4.4 campus_places — 캠퍼스 지정 지점

GPS 산책 중 방문 여부를 판정하기 위한 캠퍼스 지정 지점 정보를 관리한다.

출처: 기획안 19페이지 표 5.

| 컬럼명 | 한글명 | 타입 | NOT NULL | 물리 Key | 기본값 | 설명 |
| --- | --- | --- | :---: | --- | --- | --- |
| place_id | 지점 ID | TEXT | O | PK | - | statue 등 지정 지점 식별자 |
| name | 지점명 | TEXT | O | - | - | 화면 표시용 지점 이름 |
| latitude | 위도 | REAL | O | - | - | 현장 확인 위도, -90~90 |
| longitude | 경도 | REAL | O | - | - | 현장 확인 경도, -180~180 |
| radius_m | 판정 반경 | REAL | O | - | - | 지점 방문 판정 반경(m), 0 초과 |
| created_at | 생성 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | 최초 생성 일시(KST) |
| updated_at | 수정 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | 최종 변경 일시(KST) |
| delete_yn | 삭제 여부 | TEXT | O | - | `'N'` | N: 정상, Y: 삭제 |
| deleted_at | 삭제 일시 | TEXT | X | - | `NULL` | 논리 삭제 일시(KST) |

**키 및 인덱스**

- 기본키: place_id
- 논리 FK: 없음
- 인덱스: 기본키 인덱스 외 추가 인덱스는 초기 범위에서 제안하지 않는다.

**데이터 검증 및 관리**

- 위도·경도의 유효 범위와 radius_m이 0보다 큰 유한한 실수인지 서버에서 검증한다.
- 실물과 운영 환경에는 현장에서 확인한 좌표와 반경을 등록한다. 개발 시드에는 Simulator의 가상 방문 정산을 검증하기 위한 지점을 둘 수 있다. 개발 시드의 `statue` 좌표와 반경은 테스트 값이며, 가상 GPS는 위치 분류와 방문 코드를 직접 받는다.
- 지정 지점의 삭제·변경이 과거 산책 이력에 미치는 영향은 명세에서 결정한다. 과거 방문 기록을 자동으로 연쇄 삭제하지 않는다.

### 4.5 walk_visits — 산책 방문 지점 이력

산책 세션과 실제 유효 방문 지점의 관계를 관리한다. 동일 세션에서 동일 지점은 한 번만 기록한다.

출처: 기획안 19페이지 표 6.

| 컬럼명 | 한글명 | 타입 | NOT NULL | 물리 Key | 기본값 | 설명 |
| --- | --- | --- | :---: | --- | --- | --- |
| session_id | 산책 세션 ID | TEXT | O | 복합 PK(1) | - | 산책 세션 식별자(논리 FK) |
| place_id | 지점 ID | TEXT | O | 복합 PK(2) | - | 유효 방문 지점 식별자(논리 FK) |
| created_at | 생성 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | 최초 생성 일시(KST) |
| updated_at | 수정 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | 최종 변경 일시(KST) |
| delete_yn | 삭제 여부 | TEXT | O | - | `'N'` | N: 정상, Y: 삭제 |
| deleted_at | 삭제 일시 | TEXT | X | - | `NULL` | 논리 삭제 일시(KST) |

**키 및 인덱스**

- 기본키: (session_id, place_id), 복합 기본키
- 논리 FK: session_id → walk_sessions.session_id (N:1), place_id → campus_places.place_id (N:1)
- 인덱스: idx_walk_visits_place_id (place_id): 지점별 방문 조회·참조 검사에 필요한 경우 적용하는 후보. 복합 PK의 선두 컬럼 session_id에 중복 인덱스를 추가하지 않는다.

**데이터 검증 및 관리**

- 동일 session_id와 place_id 조합을 복합 기본키로 한 번만 기록한다. 두 컬럼 모두 NOT NULL이다.
- 참조 세션 및 지정 지점의 존재와 신규 방문 기록의 적합성을 서버에서 검증한다.
- 산책 세션 저장·방문 기록·펫 체력 변경은 동일 트랜잭션에서 처리한다.
- 논리 삭제 후에도 복합 PK는 유지한다. 동일 조합을 임의로 재삽입하거나 재정산하지 않는다. 필요한 복구·삭제 정책은 협의한다.

### 4.6 active_pet — 게임기의 활성 펫

| 컬럼명 | 한글명 | 타입 | NOT NULL | 물리 Key | 기본값 | 설명 |
| --- | --- | --- | :---: | --- | --- | --- |
| selection_id | 선택 식별자 | INTEGER | O | PK | - | 현재 단일 게임기의 값 1 |
| pet_id | 펫 ID | INTEGER | O | - | - | 삭제되지 않은 pets 행의 논리 참조 |
| created_at | 생성 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | KST |
| updated_at | 수정 일시 | TEXT | O | - | `DATETIME('now', '+9 hours')` | KST |
| delete_yn | 삭제 여부 | TEXT | O | - | `'N'` | 공통 규칙 |
| deleted_at | 삭제 일시 | TEXT | X | - | `NULL` | 공통 규칙 |

선택을 변경할 때 펫의 상태와 이력은 수정하지 않는다. 기존 DB에는 [활성 펫 이관 SQL](migrations/001-active-pet.sql)을 적용한다.

## 5. 논리적 관계

원본 ERD의 관계를 유지하며 실제 FOREIGN KEY 또는 REFERENCES를 생성하지 않는다.

| 참조 컬럼 | 참조 대상 | 관계 | 서버 검증 |
| --- | --- | --- | --- |
| game_events.pet_id | pets.pet_id | N:1 | 이벤트 처리 시 대상 펫 확인 |
| active_pet.pet_id | pets.pet_id | N:1 | 현재 선택의 대상 펫 확인 |
| walk_sessions.pet_id | pets.pet_id | N:1 | 정산 시 대상 펫 확인 |
| walk_visits.session_id | walk_sessions.session_id | N:1 | 같은 트랜잭션에서 세션 존재 확인 |
| walk_visits.place_id | campus_places.place_id | N:1 | 유효 방문 지점 확인 |

펫 하나에 여러 이벤트 및 산책 세션이 존재할 수 있다. 산책 세션은 방문 지점이 없어도 성립한다. 같은 세션의 같은 장소는 복합 기본키로 한 번만 기록한다.

## 6. 인덱스 검토 후보

| 테이블 | 인덱스 후보 | 컬럼 순서 | 목적 |
| --- | --- | --- | --- |
| game_events | idx_game_events_pet_id_created_at | pet_id, created_at | 펫별 이벤트 이력 및 시간순 조회 |
| walk_sessions | idx_walk_sessions_pet_id_settled_at | pet_id, settled_at | 펫별 산책 정산 이력 조회 |
| walk_visits | idx_walk_visits_place_id | place_id | 지정 지점별 방문 기록 조회 및 참조 확인 |

기본키가 제공하는 조회 경로는 중복 인덱스를 추가하지 않는다. delete_yn을 모든 인덱스에 포함하거나 단독 인덱스를 일괄 생성하지 않는다. 실제 REST API 및 조회 패턴 확정 후 인덱스의 컬럼 순서, 부분 인덱스 필요 여부와 EXPLAIN QUERY PLAN 결과를 검토한다.

## 7. 초기 검토 사항

| 항목 | 검토 내용 | 상태 |
| --- | --- | --- |
| 캐릭터 및 펫 | character_code 체계, 개체 생성 방식, 초기 포만감·행복도·체력·수면 값 | 개발 시연 펫 확정, 일반 생성 정책 미정 |
| 성격 정보 | traits_json 구조, 캐릭터별 성격과 음식 선호 데이터 | 개발 시연 펫 확정, 다른 캐릭터 미정 |
| 이벤트 이력 | event_type 코드, 입력/함수 인자 JSON 구조, 이벤트 발생 시각과 저장 시각 분리 필요 여부 | 미정 |
| 요청 추적 | request_id UNIQUE 및 execution_status 추가, validation_status NULL 허용; API 오류·재시작 복구 계약은 별도 확정 | 최소 컬럼 반영 |
| 산책 | 회복량 공식, 좌표·반경, ID 형식 및 재전송 계약 | 미정 |
| 삭제 및 이력 | 참조된 펫/지점의 삭제 허용 정책, 이력 보존, 삭제 세션 재수신 처리 | 미정 |
| 인증 | 제출 범위의 단일 시연 계정은 서버 측 보호 설정의 사용자명·안전한 비밀번호 해시와 Flask 세션으로 구현 가능. DB 사용자·세션 테이블은 필수가 아니므로 추가하지 않음. 인증·인가·CSRF·세션 만료/로그아웃 검증 및 비밀값 분리 정책 유지. 계정 관리·다중 사용자·서버 측 세션 폐기가 필요해지면 별도 검토 | 최소 구현 제안 |
| 인덱스 | 실제 조회 패턴에 근거한 인덱스 확정 | 후보 |

## 8. 제출 우선 범위

기존 데이터 테이블에 활성 펫 선택을 위한 `active_pet`을 추가한다. 펫마다 수면 여부는 기존 `sleeping` INTEGER 0/1로 관리한다. 사용자 인증은 Web의 단일 시연 계정으로 처리한다.

## 9. 후속 산출물

빈 DB에는 [DDL](ddl.sql)을 먼저 적용한 뒤 해당 환경의 시드를 적용한다. 두 시드가 기본 펫 세 마리와 활성 선택을 만든다. 개발 시드는 최초 상상부기의 산책 예시 두 건과 Simulator의 가상 동상 지점을 저장한다. 운영 캠퍼스 지점은 현장에서 확인한 좌표와 반경으로 등록한다.

관련: [DDL](ddl.sql), [개발 초기 데이터](seed-dev.sql), [운영 초기 데이터](seed-prod.sql), [게임 규칙](game-rules.md), [REST API](restful-api.md), [BLE](ble-protocol.md), [MQTT](mqtt-protocol.md), [LLM](llm-interface.md).
