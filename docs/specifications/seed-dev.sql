PRAGMA foreign_keys = ON;
BEGIN TRANSACTION;

-- BLE 코드 1의 방문 정산용 가상 동상 지점이다. 좌표와 반경은 개발 테스트 값이다.
INSERT INTO campus_places (place_id, name, latitude, longitude, radius_m)
VALUES ('statue', '상상부기 동상', 0.0, 0.0, 10.0)
ON CONFLICT (place_id) DO NOTHING;

-- 상상부기의 현재 상태는 아래 산책 두 건을 정산한 뒤의 상태다.
INSERT INTO pets (
    pet_id,
    character_code,
    name,
    satiety,
    happiness,
    energy,
    sleeping,
    traits_json,
    created_at,
    updated_at
)
VALUES (
    1,
    'sangsang_bugi',
    '상상부기',
    30,
    50,
    50,
    0,
    '{"appetite":80,"activity":30,"pickiness":20,"liked_foods":["banana"],"disliked_foods":["broccoli"]}',
    DATETIME('now', '+9 hours', '-2 days'),
    DATETIME('now', '+9 hours')
)
-- 시드를 다시 실행해도 기존 펫의 상태와 논리 삭제 이력을 보존한다.
ON CONFLICT (pet_id) DO NOTHING;

-- 직전 INSERT에서 시연 펫을 새로 등록했을 때만 이력을 생성한다.
-- 체력 0에서 10분 산책으로 10을 회복하고, 45분 산책으로 상한인 40을 회복한다.
WITH sample_walks (session_id, campus_minutes, hp_gain, settled_at) AS (
    SELECT 'dev-walk-001', 10, 10, DATETIME(created_at, '+1 day')
    FROM pets
    WHERE pet_id = 1
    UNION ALL
    SELECT 'dev-walk-002', 45, 40, updated_at
    FROM pets
    WHERE pet_id = 1
)
INSERT INTO walk_sessions (
    session_id,
    pet_id,
    campus_minutes,
    hp_gain,
    settled_at,
    created_at,
    updated_at
)
SELECT
    session_id,
    1,
    campus_minutes,
    hp_gain,
    settled_at,
    settled_at,
    settled_at
FROM sample_walks
WHERE CHANGES() = 1;

-- 캐릭터별 초기 상태를 만들고, 이미 저장된 펫은 그대로 둔다.
WITH default_pets (character_code, name, traits_json) AS (
    VALUES
    ('nyangi', '한성냥이', '{"appetite":40,"activity":60,"pickiness":80,"liked_foods":["apple"],"disliked_foods":["carrot"]}'),
    ('sangjji', '상찌', '{"appetite":50,"activity":90,"pickiness":30,"liked_foods":["broccoli","carrot"],"disliked_foods":["orange"]}')
)
INSERT INTO pets (character_code, name, satiety, happiness, energy, sleeping, traits_json)
SELECT character_code, name, 30, 50, 50, 0, traits_json
FROM default_pets AS defaults
WHERE NOT EXISTS (SELECT 1 FROM pets WHERE pets.character_code = defaults.character_code);

-- 최초 선택은 기존에 가장 먼저 등록된 활성 펫으로 설정한다.
INSERT INTO active_pet (selection_id, pet_id)
SELECT 1, pet_id FROM pets WHERE delete_yn = 'N' ORDER BY pet_id LIMIT 1
ON CONFLICT (selection_id) DO NOTHING;

COMMIT;
