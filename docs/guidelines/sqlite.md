# SQLite 개발 가이드라인

## 1. 기본 원칙

- SQLite는 Jetson 내부 게임 상태와 이력을 관리하는 파일 DB이다. 별도 DB 서버를 설치하지 않는다.
- SQLite 3.37.2 계열 및 Python 3.10 sqlite3 환경을 초기 기준으로 하고 실제 런타임 버전을 확인한다.
- DB는 Jetson의 Repository/데이터 접근 계층에서만 사용한다. Flask 라우트, Arduino, Web, Raspberry Pi 및 LLM이 DB 파일에 직접 접근하지 않는다.
- SQL은 사람이 쉽게 읽고 유지보수할 수 있도록 명시적인 쿼리와 일관된 포맷을 사용한다.
- 기본키와 필요한 인덱스, NOT NULL, UNIQUE, DEFAULT, 외래키를 데이터 모델에 맞게 적용한다. 값의 범위와 논리 삭제 상태는 게임 엔진이 검증한다.
- Docker Compose의 환경별 호스트 로컬 디렉터리를 bind mount로 연결하고 컨테이너의 생명주기와 DB 데이터를 분리한다.

## 2. 명세 및 SQL 관리

| 파일 | 책임 |
| --- | --- |
| table-definition.md | 테이블, 컬럼, 타입, 필수 여부·유일성·기본값·허용 범위, 기본키, 외래키, 물리 제약, 인덱스 및 검증 책임 |
| ddl.sql | 물리 테이블, 기본키, 인덱스 및 승인된 컬럼 제약 생성 |
| seed-dev.sql | 개발 및 검증용 초기 데이터 |
| seed-prod.sql | 운영 필수 초기 데이터 |

- 테이블 정의서를 먼저 확정하고 DDL과 초기 SQL을 그 기준으로 작성한다. ERD는 정의서 확정 후 별도 작성한다.
- [테이블 정의서](../specifications/table-definition.md)의 외래키를 [DDL](../specifications/ddl.sql)에 정의한다. 참조 중인 부모 키의 수정과 행 삭제는 `ON UPDATE RESTRICT ON DELETE RESTRICT`로 제한한다.
- SQLite 연결마다 첫 트랜잭션 전에 `PRAGMA foreign_keys = ON`을 실행한다. 초기화와 기존 DB 이관 후에는 `PRAGMA foreign_key_check` 결과가 비어 있는지 확인한다.
- 외래키는 행의 존재를 보장한다. 게임 엔진은 새 요청을 처리할 때 부모 행의 논리 삭제 여부와 업무 조건을 검사한다. 기존 이력은 보존한다.
- 실제 컬럼과 관계는 상세 명세 작성 후 확정한다. 빈 명세나 아래 예시를 구현 승인으로 간주하지 않는다.

## 3. 테이블 및 타입 설계

- 테이블명·컬럼명·인덱스명은 소문자 snake_case를 사용한다. 기존 기획안의 pets, game_events, walk_sessions, campus_places, walk_visits 등 합의된 명칭은 유지한다.
- 의미 있는 이름을 사용하고 식별자, 상태, 시간, 단위의 의미를 명확히 한다. 예: pet_id, event_id, campus_minutes.
- SQLite의 타입은 INTEGER, REAL, TEXT, BLOB 등 실제 저장 형식과 Python 타입을 기준으로 정한다. SQLite의 타입 친화성은 강제 타입 검증이 아니므로 Repository 경계에서 실제 타입을 검증한다.
- Boolean, 날짜·시간, 상태 코드 등의 저장 형식과 값 범위는 테이블 정의서에 명시한다. DB의 일반 날짜·시간 값은 TEXT, 한국 표준시(KST, UTC+09:00), yyyy-MM-dd HH:mm:ss 형식을 사용한다. 예: 2026-12-12 09:30:00. 날짜만 또는 고정밀 시간이 필요한 필드는 명세에서 별도로 정의한다. JSONL 로그는 기존 logging.md의 KST ISO 8601 형식을 유지하고 외부 통신 시각은 각 명세에서 확정한다.
- 불필요한 컬럼 중복, 의미 없는 약어, 하나의 컬럼에 여러 값을 섞는 설계를 피한다. 실제 조회 목적 및 데이터 정합성을 고려한다.
- 모든 자체 애플리케이션 테이블에 아래 공통 관리 컬럼 4개를 반드시 정의한다. SQLite 내부 시스템 테이블은 적용 대상이 아니다.

### 3.1 공통 데이터 관리 컬럼

모든 테이블 정의서 및 DDL에서 업무 컬럼 뒤에 아래 순서로 동일하게 배치한다.

| 컬럼 | SQLite 타입 | 필수 여부 | DEFAULT | 의미 |
| --- | --- | --- | --- | --- |
| created_at | TEXT | NOT NULL | (DATETIME('now', '+9 hours')) | 최초 생성 일시 |
| updated_at | TEXT | NOT NULL | (DATETIME('now', '+9 hours')) | 최종 변경 일시 |
| delete_yn | TEXT | NOT NULL | 'N' | 삭제 여부: N 정상, Y 삭제 |
| deleted_at | TEXT | NULL 허용 | NULL | 논리 삭제 일시 |

- DB 일시는 KST 고정, 초 단위 24시간제 문자열로 저장한다. 시간대 접미사, T 구분자, 밀리초를 공통 관리 컬럼에 붙이지 않는다. 호스트의 로컬 시간대 설정에 의존하지 않고 명시적으로 KST로 변환한다. 날짜 문자열을 비교하거나 정렬할 때도 같은 형식을 유지한다.
- 생성 시 created_at과 updated_at은 동일한 현재 일시를 사용하고 delete_yn은 'N', deleted_at은 NULL로 설정한다. DB 기본값은 컬럼 생략 시 적용된다. 애플리케이션이 값을 지정할 경우 동일한 시간 기준과 형식을 사용한다.
- 수정 시 created_at을 유지하며 updated_at을 현재 일시로 명시적으로 갱신한다. DEFAULT는 UPDATE 시 자동 갱신되지 않으며 트리거를 기본 사용하지 않는다.
- 삭제 여부는 대문자 'Y' 또는 'N'만 허용한다. 숫자 0/1, true/false 및 다른 문자열을 DB 값으로 혼용하지 않는다. CHECK를 기본 생성하지 않는 정책을 유지하고 Repository/Service의 타입·허용값 검증으로 강제한다.
- 삭제는 Soft Delete를 기본으로 하며 delete_yn='Y', deleted_at 및 updated_at을 동일 현재 일시로 변경한다. 일반 업무 조회와 수정은 delete_yn='N'인 데이터만 대상으로 한다. 삭제 데이터 조회는 승인된 관리 목적에서 명시적으로 수행한다.
- 복구 기능이 승인된 경우 delete_yn='N', deleted_at=NULL, updated_at=현재 일시로 변경한다. 논리적 참조 및 유일성 충돌 여부를 같은 트랜잭션에서 검증한다. 복구 기능 자체를 임의 추가하지 않는다.
- 데이터 생성·수정·삭제·복구는 공통 관리 컬럼의 일관성을 동일 트랜잭션에서 보장한다. 이력 테이블에도 4개 컬럼을 정의하되 이력 변경·삭제 권한을 자동으로 허용하지 않는다. 물리 삭제는 별도 승인된 절차에서만 수행한다.
- 논리 삭제 후에도 일반 UNIQUE 제약은 기존 행을 대상으로 적용된다. 삭제한 값의 재사용이 필요한 경우 명세에서 정책을 확정하고 필요한 경우 활성 행만 대상으로 하는 부분 UNIQUE INDEX를 검토한다. 기존 유일성 계약을 임의 변경하지 않는다.
- delete_yn 단독 인덱스 등 공통 컬럼의 인덱스를 모든 테이블에 기계적으로 추가하지 않는다. 실제 조회 패턴에 따라 복합 또는 부분 인덱스를 검토한다.

| 작업 | created_at | updated_at | delete_yn | deleted_at |
| --- | --- | --- | --- | --- |
| 생성 | 현재 일시 | 현재 일시 | N | NULL |
| 수정 | 유지 | 현재 일시 | N | NULL |
| 논리 삭제 | 유지 | 현재 일시 | Y | 현재 일시 |
| 승인된 복구 | 유지 | 현재 일시 | N | NULL |

## 4. 물리 제약 및 인덱스

| 항목 | 기본 정책 |
| --- | --- |
| PRIMARY KEY | 모든 엔티티 테이블에 명확한 기본키 정의 |
| INDEX | 실제 조회·JOIN·정렬·중복 확인에 필요한 일반 인덱스 |
| FOREIGN KEY / REFERENCES | 참조 무결성 보장. 부모 키 변경 및 물리 삭제에 RESTRICT 적용 |
| NOT NULL | 필수 컬럼과 NULL을 허용하지 않는 식별자에 적용 |
| UNIQUE / UNIQUE INDEX | 업무상 유일성이 필요한 단일·복합 컬럼에 적용 |
| DEFAULT | 명세에 확정된 합리적인 초기값에 적용 |
| CHECK | 기본적으로 지양; 값 범위와 업무 규칙은 서버에서 검증 |
| TRIGGER / CASCADE | 기본 사용하지 않음; 숨은 상태 변경 금지 |

- 기본키는 해당 레코드를 명확히 식별해야 한다. SQLite의 INTEGER PRIMARY KEY는 정수 rowid와 연계되며 일반 rowid 테이블의 TEXT 등 다른 PRIMARY KEY는 NULL을 허용할 수 있는 SQLite 특성이 있으므로 NULL을 허용하지 않는 기본키에는 명시적 NOT NULL을 적용한다.
- 단일·복합 기본키, 자연키 또는 대리키 선택은 실제 도메인 식별과 접근 패턴에 따라 결정한다. AUTOINCREMENT는 필요한 경우에만 사용한다.
- 조회 조건, 외래키 JOIN, 자주 사용되는 이력 순서와 필요한 식별자에 인덱스를 검토한다. 인덱스 명칭은 idx_<table>_<column...>, 필요한 유일 인덱스는 uq_<table>_<column...> 형태를 기본으로 한다.
- 복합 인덱스의 컬럼 순서는 실제 WHERE, JOIN, ORDER BY 및 조회 패턴을 고려한다. EXPLAIN QUERY PLAN으로 사용 여부를 확인한다.
- 기본키나 기존 복합 인덱스가 이미 지원하는 경로에 중복 인덱스를 무조건 생성하지 않는다. 읽기 성능뿐 아니라 쓰기 비용·파일 크기도 검증한다.
- 일반 인덱스는 중복을 막지 않는다. request_id, session_id 등 업무상 유일해야 하는 값은 유일성의 범위(전역 또는 복합키)를 정의서에서 확정하고 UNIQUE 또는 UNIQUE INDEX를 적용한다. 중복 요청의 판정·기존 처리 결과 반환은 서버의 트랜잭션과 함께 관리한다.
- NOT NULL은 실제 필수값에만 적용한다. 선택값을 빈 문자열, 0 등으로 강제 대체하지 않는다. UNIQUE는 SQLite에서 여러 NULL을 허용하므로 반드시 값이 존재하고 유일해야 하는 컬럼에는 NOT NULL과 함께 적용한다.
- DEFAULT는 명세상 의미 있는 초기값에만 사용한다. 컬럼 생략 시 기본값이 적용되며 명시적인 NULL을 자동으로 기본값으로 바꾸지 않는다. 필수 입력 누락을 숨기는 임의 기본값, 보안 자격 증명의 고정 기본값을 금지한다.
- UNIQUE 제약이 자동 생성하는 인덱스와 동일한 일반 인덱스를 중복 생성하지 않는다. 제약 위반은 sqlite3.IntegrityError 등으로 명확히 처리하고 임의 성공 처리나 무조건 덮어쓰기를 하지 않는다.
- 데이터 제약 최소화는 데이터 검증을 생략한다는 의미가 아니다. 필수값·타입·범위·참조 대상 존재·중복·삭제 정책의 검증은 서버에서 명시적으로 수행한다.

## 5. SQL 작성 규칙

SQL 키워드는 대문자, 테이블 및 컬럼·별칭은 snake_case 소문자를 사용한다. SELECT, FROM, JOIN, WHERE, GROUP BY, HAVING, ORDER BY, LIMIT 등 주요 절은 별도 줄에 둔다. JOIN의 ON은 별도 줄에 작성한다.

- DDL을 작성하거나 변경할 때는 각 `CREATE TABLE` 바로 위에 테이블의 용도를, 각 컬럼 정의 끝에 업무상 의미를 한국어 `--` 주석으로 남긴다. 단위, 시간대, 상태값 또는 NULL의 의미는 해석에 필요한 경우 함께 적는다. 별도의 `CREATE INDEX` 바로 위에는 지원하는 조회 목적을 적는다. 주석은 [테이블 정의서](../specifications/table-definition.md)와 일치하도록 갱신한다.
- 들여쓰기는 4칸 공백을 기본으로 한다. 여러 컬럼은 한 줄에 하나씩 작성하고 쉼표는 앞 항목의 끝에 둔다.
- 주요 절은 같은 기준 열에서 시작하며 절 내부 항목, JOIN 조건, AND/OR, 서브쿼리는 한 단계 들여쓴다.
- 조건이 복잡하면 괄호로 우선순위를 드러내고 가독성에 맞춰 줄바꿈한다.
- SQL 끝에 세미콜론을 작성한다. 불필요한 한 줄 쿼리, 문자열 조합으로 인한 중복 들여쓰기, 의미 없는 별칭을 지양한다.
- SELECT *는 일반 애플리케이션 조회에 사용하지 않고 필요한 컬럼을 명시한다. 임시 진단·탐색용으로는 사용할 수 있다.
- JOIN은 INNER JOIN, LEFT JOIN 등 의도를 명시하고 복수 테이블의 컬럼에는 별칭을 붙여 출처를 명확히 한다.
- INSERT에는 대상 컬럼을 명시한다. UPDATE/DELETE에는 의도한 대상 범위를 명확히 지정하고 WHERE가 누락된 변경은 금지한다(승인된 전체 변경은 예외).
- 값은 파라미터 바인딩으로 전달한다. Python 문자열 포매팅, f-string, 사용자 입력 연결로 SQL 값을 만들지 않는다. 동적 식별자는 허용 목록으로 제한한다.

### SELECT 및 JOIN 예시

아래 SQL은 스타일 설명용이며 실제 테이블 컬럼을 확정하지 않는다.

```sql
SELECT
    p.pet_id,
    p.name,
    p.energy,
    e.event_id
FROM pets AS p
INNER JOIN game_events AS e
    ON e.pet_id = p.pet_id
WHERE p.pet_id = :pet_id
    AND p.energy >= :min_energy
    AND p.delete_yn = 'N'
    AND e.delete_yn = 'N'
ORDER BY e.event_id DESC
LIMIT :limit;
```

### DDL 및 인덱스 예시

```sql
-- 예시 펫의 이름과 체력을 저장한다.
CREATE TABLE example_pets (
    pet_id INTEGER PRIMARY KEY,  -- 대상 펫 식별자
    name TEXT NOT NULL,  -- 화면에 표시할 이름
    energy INTEGER NOT NULL DEFAULT 0,  -- 체력 (0~100)
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최초 생성 일시(KST)
    updated_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최종 수정 일시(KST)
    delete_yn TEXT NOT NULL DEFAULT 'N',  -- 논리 삭제 여부 (N은 정상, Y는 삭제)
    deleted_at TEXT DEFAULT NULL  -- 논리 삭제 일시(KST), 정상 행은 NULL
);

-- 예시 펫에서 발생한 이벤트를 기록한다.
CREATE TABLE example_events (
    event_id INTEGER PRIMARY KEY,  -- 이벤트 식별자
    pet_id INTEGER NOT NULL REFERENCES example_pets(pet_id) ON UPDATE RESTRICT ON DELETE RESTRICT,  -- 대상 펫 식별자
    event_code TEXT NOT NULL UNIQUE,  -- 이벤트 고유 코드
    event_type TEXT NOT NULL,  -- 먹이 인식, 환경 변화 등 이벤트 유형
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최초 생성 일시(KST)
    updated_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최종 수정 일시(KST)
    delete_yn TEXT NOT NULL DEFAULT 'N',  -- 논리 삭제 여부 (N은 정상, Y는 삭제)
    deleted_at TEXT DEFAULT NULL  -- 논리 삭제 일시(KST), 정상 행은 NULL
);

-- 펫별 이벤트 조회에 사용한다.
CREATE INDEX idx_example_events_pet_id
    ON example_events (
        pet_id
    );
```

example_events.pet_id는 example_pets.pet_id를 참조한다. 예시의 event_code와 DEFAULT 0은 제약 작성 형식을 보여 준다. 실제 게임 스키마는 ddl.sql에서 관리한다.

### INSERT 및 UPDATE 예시

```sql
INSERT INTO example_pets (
    pet_id,
    name,
    energy
)
VALUES (
    :pet_id,
    :name,
    :energy
);

UPDATE example_pets
SET
    energy = :energy,
    updated_at = :updated_at
WHERE pet_id = :pet_id
    AND delete_yn = 'N';

-- 논리 삭제: 동일한 KST 시각을 두 필드에 바인딩
UPDATE example_pets
SET
    delete_yn = 'Y',
    deleted_at = :deleted_at,
    updated_at = :deleted_at
WHERE pet_id = :pet_id
    AND delete_yn = 'N';
```

## 6. Python Repository 및 타입

- python.md의 명시적 타입, 객체지향, 생성자 의존성 주입을 따른다.
- sqlite3 표준 라이브러리를 기본으로 사용한다. ORM 또는 다른 DB 라이브러리는 필요성과 호환성을 검토한 후 협의한다.
- Repository는 SQL과 DB 매핑을 담당하고 도메인 유스케이스 및 상태 계산은 Game Engine/Service에서 수행한다.
- SQL은 관련 Repository 또는 승인된 별도 SQL 파일에서 관리한다. HTTP 라우트나 여러 모듈에 분산하지 않는다.
- 이름 있는 파라미터(:pet_id 등)를 기본으로 검토하고 sqlite3의 바인딩 API를 사용한다. 동일한 책임에서 ? 방식과 이름 있는 방식을 무분별하게 혼용하지 않는다.
- 조회 결과를 명확한 타입의 객체 또는 DTO로 변환한다. sqlite3.Row를 활용할 수 있으나 외부 경계로 타입 불명확한 raw row를 무분별하게 전달하지 않는다.
- 데이터 없음과 조회 실패를 구분한다. 필수 참조·상태가 없을 때 임의로 기본값을 반환하여 정합성 오류를 숨기지 않는다.
- SQL 문자열에 값이 포함된 최종 쿼리 및 비밀값을 로그에 출력하지 않는다.

## 7. 정합성 및 트랜잭션

- 게임 상태 변경의 권위는 Jetson 게임 엔진이다. 외래키의 존재, 필수값, 타입·범위, 중복 및 삭제 가능 여부를 서버에서 검증한다.
- 관계 확인 후 삽입/수정/삭제는 동일한 트랜잭션 경계에서 수행한다. 별도의 확인과 쓰기 사이에 다른 쓰기가 발생하는 경쟁 조건을 방지한다.
- 산책 정산(세션·방문 기록·체력 변경), 이벤트 및 상태 갱신 등 함께 성공해야 하는 작업은 하나의 트랜잭션으로 처리한다. DB 커밋 후에만 성공 ACK와 성공 이벤트를 발행한다.
- request_id/session_id 등 중복 방지는 조회와 기록을 원자적으로 관리한다. SQLite의 단일 쓰기 특성과 BEGIN IMMEDIATE 등 필요한 트랜잭션 방식을 검증 후 결정한다. 단순 SELECT 확인 뒤 별도 트랜잭션 INSERT를 하지 않는다.
- 참조 대상 삭제/수정 정책은 명세대로 서버에서 처리한다. 물리 CASCADE 및 트리거를 기본 사용하지 않는다. 필요한 고아 레코드 검사 쿼리와 복구 절차를 준비한다.
- 트랜잭션은 성공 시 커밋, 실패 시 롤백한다. 트랜잭션 내부에서 불필요하게 LLM 추론, BLE 응답 또는 MQTT 발행을 장시간 기다리지 않는다.
- 연결 소유자, 스레드 및 동시 접근 조건을 정의한다. sqlite3의 check_same_thread를 무조건 해제하지 않는다.
- busy timeout, WAL 모드 등은 실제 읽기/쓰기 패턴과 저장 환경을 검증해 설정한다. 잠금 오류를 무한 재시도하거나 정상 처리로 숨기지 않는다.

## 8. 데이터 저장 및 운영

- Docker 환경의 SQLite는 호스트 로컬 data/<environment>/sqlite/와 같은 독립 경로를 사용한다. DB 파일뿐 아니라 WAL/SHM이 필요한 경우 동일 로컬 디렉터리에 보존한다.
- 개발·운영·테스트 DB를 분리하고 운영 DB를 테스트나 시뮬레이터에 직접 연결하지 않는다.
- 최초 생성 시 ddl.sql 및 환경에 맞는 seed SQL을 승인된 절차로 적용한다. 기존 운영 DB를 시작마다 초기화하거나 자동 삭제하지 않는다.
- 스키마 변경은 별도 승인된 마이그레이션, 백업 및 복원 절차를 통해 수행한다. 기존 데이터를 임의 덮어쓰지 않는다.
- SQLite의 일관된 백업 API 또는 정상 종료 후 검증된 백업 방식을 사용한다. 실행 중 DB 본체만 복사하지 않는다. 파일 권한과 백업 데이터 접근을 제한한다.
- 실제 DB·백업·개인정보·비밀번호 및 비밀값은 Git에 커밋하지 않는다.
- 로그는 logging.md의 JSONL/KST를 사용하며 필요한 쿼리 유형, 처리 시간 및 결과만 기록한다. DB 공통 관리 일시는 3.1절의 읽기 쉬운 KST 형식을 사용하고 JSONL 로그 및 REST/MQTT 시각 계약은 별개로 유지한다.

## 9. 완료 기준

- [ ] 테이블 정의서, DDL, 환경별 seed가 일치하는가?
- [ ] 테이블 정의서와 실제 외래키가 일치하고 연결별 PRAGMA foreign_keys 설정 및 foreign_key_check 결과를 확인했는가?
- [ ] 기본키·인덱스와 NOT NULL·UNIQUE·DEFAULT가 테이블 정의서 및 업무 규칙에 맞고 과도한 제약이나 중복 인덱스가 없는가?
- [ ] 필수값 누락·명시적 NULL·중복 삽입 거절 및 컬럼 생략 시 DEFAULT 적용을 검증했는가?
- [ ] 모든 자체 테이블에 공통 관리 컬럼 4개가 동일 순서로 정의되었는가?
- [ ] KST 일시 형식, Y/N 검증, 일반 조회의 삭제 데이터 제외, 생성·수정·논리 삭제 및 승인된 복구 시 컬럼 일관성을 검증했는가?
- [ ] 필수값·타입·범위·참조·중복·삭제 정책의 서버 검증을 테스트했는가?
- [ ] 동시 요청과 산책 정산에서 중복 및 부분 저장이 없는가?
- [ ] SQL 포맷, 명시 컬럼, 파라미터 바인딩, 변경 범위를 준수하는가?
- [ ] EXPLAIN QUERY PLAN, 잠금/실패/롤백, 백업·복원 검증을 수행했는가?
- [ ] 개발·운영·테스트 DB의 분리 및 컨테이너 재생성 뒤 데이터 보존을 확인했는가?

관련: [테이블 정의서](../specifications/table-definition.md), [DDL](../specifications/ddl.sql), [개발 seed](../specifications/seed-dev.sql), [운영 seed](../specifications/seed-prod.sql), [Python](python.md), [Docker](docker.md), [보안](security.md), [로깅](logging.md), [Jetson](../components/jetson.md).
