BEGIN IMMEDIATE;

-- 게임기와 Web이 함께 사용할 현재 펫을 저장한다.
CREATE TABLE IF NOT EXISTS active_pet (
    selection_id INTEGER NOT NULL PRIMARY KEY,  -- 단일 게임 세션 식별자 1
    pet_id INTEGER NOT NULL,  -- 선택된 펫의 논리 참조
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 최초 선택 일시(KST)
    updated_at TEXT NOT NULL DEFAULT (DATETIME('now', '+9 hours')),  -- 마지막 변경 일시(KST)
    delete_yn TEXT NOT NULL DEFAULT 'N',  -- 논리 삭제 여부 (N은 정상, Y는 삭제)
    deleted_at TEXT DEFAULT NULL  -- 논리 삭제 일시(KST)
);

-- 캐릭터별 초기 상태를 만들고, 이미 저장된 펫은 그대로 둔다.
WITH default_pets (character_code, name, traits_json) AS (
    VALUES
    ('sangsang_bugi', '상상부기', '{"appetite":80,"activity":30,"pickiness":20,"liked_foods":["banana"],"disliked_foods":["broccoli"]}'),
    ('nyangi', '한성냥이', '{"appetite":40,"activity":60,"pickiness":80,"liked_foods":["apple"],"disliked_foods":["carrot"]}'),
    ('sangjji', '상찌', '{"appetite":50,"activity":90,"pickiness":30,"liked_foods":["broccoli","carrot"],"disliked_foods":["orange"]}')
)
INSERT INTO pets (character_code, name, satiety, happiness, energy, sleeping, traits_json)
SELECT character_code, name, 30, 50, 50, 0, traits_json
FROM default_pets AS defaults
WHERE NOT EXISTS (
    SELECT 1 FROM pets
    WHERE pets.character_code = defaults.character_code
       OR (defaults.character_code = 'sangsang_bugi' AND pets.character_code = 'boogi')
);

-- 최초 선택은 기존에 가장 먼저 등록된 활성 펫으로 설정한다.
INSERT INTO active_pet (selection_id, pet_id)
SELECT 1, pet_id FROM pets
WHERE delete_yn = 'N' AND character_code IN ('sangsang_bugi', 'boogi', 'nyangi', 'sangjji')
ORDER BY pet_id LIMIT 1
ON CONFLICT (selection_id) DO NOTHING;

COMMIT;