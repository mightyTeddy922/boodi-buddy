-- 빈 SQLite DB에 최초 한 번 적용한다.
PRAGMA foreign_keys = ON;
BEGIN TRANSACTION;

-- 펫의 캐릭터, 성격과 현재 게임 상태를 저장한다.
CREATE TABLE pets (
    pet_id INTEGER NOT NULL PRIMARY KEY,  -- 대상 펫 식별자
    character_code TEXT NOT NULL,  -- 캐릭터 종류를 나타내는 코드
    name TEXT NOT NULL,  -- 화면에 표시할 이름
    satiety INTEGER NOT NULL,  -- 포만감 (0~100)
    happiness INTEGER NOT NULL,  -- 행복도 (0~100)
    energy INTEGER NOT NULL,  -- 체력 (0~100)
    sleeping INTEGER NOT NULL,  -- 수면 상태 (0은 깨어 있음, 1은 수면 중)
    traits_json TEXT NOT NULL,  -- 성격 수치와 선호·비선호 음식 목록을 담은 JSON
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최초 생성 일시(KST)
    updated_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최종 수정 일시(KST)
    delete_yn TEXT NOT NULL DEFAULT 'N',  -- 논리 삭제 여부 (N은 정상, Y는 삭제)
    deleted_at TEXT DEFAULT NULL  -- 논리 삭제 일시(KST), 정상 행은 NULL
);

-- 게임 이벤트의 입력, LLM 판단과 실행 결과를 기록한다.
CREATE TABLE game_events (
    event_id TEXT NOT NULL PRIMARY KEY,  -- 이벤트 식별자
    request_id TEXT UNIQUE,  -- 웹 요청 추적 ID, 웹 요청 외 이벤트는 NULL
    pet_id INTEGER NOT NULL REFERENCES pets(pet_id) ON UPDATE RESTRICT ON DELETE RESTRICT,  -- 대상 펫 식별자
    event_type TEXT NOT NULL,  -- 먹이 인식, 환경 변화 등 이벤트 유형
    input_json TEXT NOT NULL,  -- 검출 결과, 센서값 또는 요청 내용을 담은 JSON
    function_name TEXT,  -- LLM이 선택한 함수명, 호출이 없으면 NULL
    function_args_json TEXT,  -- 선택한 함수에 전달할 인자 JSON
    validation_status TEXT,  -- LLM 판단 검증 결과, 결과가 확정되기 전에는 NULL
    execution_status TEXT NOT NULL DEFAULT 'pending',  -- 접수부터 종료까지의 이벤트 처리 상태
    report_text TEXT,  -- 대시보드에 표시할 한국어 행동 보고
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최초 생성 일시(KST)
    updated_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최종 수정 일시(KST)
    delete_yn TEXT NOT NULL DEFAULT 'N',  -- 논리 삭제 여부 (N은 정상, Y는 삭제)
    deleted_at TEXT DEFAULT NULL  -- 논리 삭제 일시(KST), 정상 행은 NULL
);

-- 산책 세션별 유효 시간과 체력 회복 정산 결과를 기록한다.
CREATE TABLE walk_sessions (
    session_id TEXT NOT NULL PRIMARY KEY,  -- 재전송 시에도 유지하는 산책 세션 식별자
    pet_id INTEGER NOT NULL REFERENCES pets(pet_id) ON UPDATE RESTRICT ON DELETE RESTRICT,  -- 대상 펫 식별자
    campus_minutes INTEGER NOT NULL,  -- GPS로 확인한 교내 유효 산책 시간(분)
    hp_gain INTEGER NOT NULL,  -- 체력 상한을 적용한 실제 회복량
    settled_at TEXT NOT NULL,  -- 산책 정산 완료 일시(KST)
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최초 생성 일시(KST)
    updated_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최종 수정 일시(KST)
    delete_yn TEXT NOT NULL DEFAULT 'N',  -- 논리 삭제 여부 (N은 정상, Y는 삭제)
    deleted_at TEXT DEFAULT NULL  -- 논리 삭제 일시(KST), 정상 행은 NULL
);

-- GPS 방문 판정에 사용할 캠퍼스 지점과 반경을 저장한다.
CREATE TABLE campus_places (
    place_id TEXT NOT NULL PRIMARY KEY,  -- 캠퍼스 지정 지점 식별자
    name TEXT NOT NULL,  -- 화면에 표시할 이름
    latitude REAL NOT NULL,  -- 지점의 위도(도), 운영 환경은 현장 확인값
    longitude REAL NOT NULL,  -- 지점의 경도(도), 운영 환경은 현장 확인값
    radius_m REAL NOT NULL,  -- 방문 판정에 사용하는 반경(m)
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최초 생성 일시(KST)
    updated_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최종 수정 일시(KST)
    delete_yn TEXT NOT NULL DEFAULT 'N',  -- 논리 삭제 여부 (N은 정상, Y는 삭제)
    deleted_at TEXT DEFAULT NULL  -- 논리 삭제 일시(KST), 정상 행은 NULL
);

-- 산책 세션별 방문 지점을 기록한다. 같은 지점은 세션당 한 번만 기록한다.
CREATE TABLE walk_visits (
    session_id TEXT NOT NULL REFERENCES walk_sessions(session_id) ON UPDATE RESTRICT ON DELETE RESTRICT,  -- 재전송 시에도 유지하는 산책 세션 식별자
    place_id TEXT NOT NULL REFERENCES campus_places(place_id) ON UPDATE RESTRICT ON DELETE RESTRICT,  -- 캠퍼스 지정 지점 식별자
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최초 생성 일시(KST)
    updated_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최종 수정 일시(KST)
    delete_yn TEXT NOT NULL DEFAULT 'N',  -- 논리 삭제 여부 (N은 정상, Y는 삭제)
    deleted_at TEXT DEFAULT NULL,  -- 논리 삭제 일시(KST), 정상 행은 NULL
    PRIMARY KEY (session_id, place_id)
);

-- 게임기와 Web이 함께 사용할 현재 펫을 저장한다.
CREATE TABLE active_pet (
    selection_id INTEGER NOT NULL PRIMARY KEY,  -- 단일 게임 세션 식별자 1
    pet_id INTEGER NOT NULL REFERENCES pets(pet_id) ON UPDATE RESTRICT ON DELETE RESTRICT,  -- 선택된 펫 식별자
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최초 선택 일시(KST)
    updated_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 마지막 변경 일시(KST)
    delete_yn TEXT NOT NULL DEFAULT 'N',  -- 논리 삭제 여부 (N은 정상, Y는 삭제)
    deleted_at TEXT DEFAULT NULL  -- 논리 삭제 일시(KST)
);

COMMIT;
