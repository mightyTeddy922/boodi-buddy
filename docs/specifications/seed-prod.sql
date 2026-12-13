PRAGMA foreign_keys = ON;
BEGIN TRANSACTION;

-- 운영 캠퍼스 지점은 현장에서 확인한 좌표와 판정 반경으로 등록한다.

-- 상상부기 기본 상태를 등록한다.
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
    DATETIME('now', '+9 hours'),
    DATETIME('now', '+9 hours')
)
-- 시드를 다시 실행해도 기존 펫의 상태와 논리 삭제 이력을 보존한다.
ON CONFLICT (pet_id) DO NOTHING;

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
