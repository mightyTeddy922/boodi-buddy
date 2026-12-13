import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from uuid import uuid4

from jetson.peer import WalkSummary

PET_QUERY = """
    SELECT pet_id, name, satiety, happiness, energy, sleeping, character_code
    FROM pets WHERE pet_id = ? AND delete_yn = 'N'
"""
CLOCK = "DATETIME('now', '+9 hours')"
CHARACTER_IDS = {"sangsang_bugi": 1, "boogi": 1, "nyangi": 2, "sangjji": 3}
ACTIONS = ("대기", "신남", "배고픔", "먹기", "잠자기", "거절", "놀기", "걷기")
FEED_SATIETY_GAIN = 20
FULL_SATIETY = 80
HOT_TEMPERATURE = 30


class GameUnavailable(Exception):
    pass


class PetSwitchBlocked(ValueError):
    pass


@dataclass(frozen=True)
class PetState:
    pet_id: int
    name: str
    satiety: int
    happiness: int
    energy: int
    sleeping: int
    character_code: str

    def mqtt_payload(self) -> dict[str, int | str]:
        payload = asdict(self)
        del payload["character_code"]
        return payload

    def device_args(self) -> tuple[int, ...] | None:
        character = CHARACTER_IDS.get(self.character_code)
        if character is None:
            return None
        return character, self.satiety, self.happiness, self.energy, self.sleeping


@dataclass(frozen=True)
class FeedDecision:
    pet_id: int
    food: str | None
    environment: tuple[float, float] | None
    reason: str | None


class SimulatorGame:
    def __init__(self, database: Path, places: dict[int, str]) -> None:
        self._database = database.resolve().as_uri() + "?mode=rw"
        self._places = places

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._database, uri=True, timeout=2)
        db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = sqlite3.Row
        return db

    def _pet(self, db: sqlite3.Connection, pet_id: int | None = None) -> PetState:
        if pet_id is None:
            selection = db.execute("SELECT pet_id FROM active_pet WHERE selection_id = 1 AND delete_yn = 'N'").fetchone()
            if selection is None:
                raise GameUnavailable("개발 DB에 활성 펫 선택이 없습니다.")
            pet_id = selection["pet_id"]
        row = db.execute(PET_QUERY, (pet_id,)).fetchone()
        if row is None:
            raise GameUnavailable("개발 DB에 활성 펫이 없습니다.")
        return PetState(**dict(row))

    def state(self) -> PetState:
        try:
            with closing(self._connect()) as db:
                return self._pet(db)
        except sqlite3.Error:
            raise GameUnavailable("개발 DB의 펫 상태를 조회할 수 없습니다.") from None

    def available_pets(self) -> list[dict[str, int | str]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT pet_id, name FROM pets WHERE delete_yn = 'N' ORDER BY pet_id",
            )
            return [dict(row) for row in rows]

    def select_pet(self, pet_id: int) -> PetState:
        try:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                self._pet(db)
                row = db.execute(PET_QUERY, (pet_id,)).fetchone()
                if row is None:
                    raise ValueError("선택할 수 있는 캐릭터를 지정하세요.")
                db.execute(
                    f"UPDATE active_pet SET pet_id = ?, updated_at = {CLOCK} WHERE selection_id = 1 AND delete_yn = 'N'",
                    (pet_id,),
                )
                return PetState(**dict(row))
        except sqlite3.Error:
            raise GameUnavailable("개발 DB에 선택한 캐릭터를 저장할 수 없습니다.") from None

    def set_test_state(self, satiety: int, happiness: int, energy: int, sleeping: int) -> PetState:
        if not all(type(value) is int and 0 <= value <= 100 for value in (satiety, happiness, energy)):
            raise ValueError("포만감·행복도·체력은 0~100 사이 정수여야 합니다.")
        if type(sleeping) is not int or sleeping not in (0, 1):
            raise ValueError("수면 상태는 깨어 있음 또는 수면 중을 선택하세요.")
        try:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                pet = self._pet(db)
                db.execute(
                    f"""UPDATE pets SET satiety = ?, happiness = ?, energy = ?,
                         sleeping = ?, updated_at = {CLOCK} WHERE pet_id = ? AND delete_yn = 'N'""",
                    (satiety, happiness, energy, sleeping, pet.pet_id),
                )
                if sleeping and not pet.sleeping:
                    self._record_sleep_start(db, pet.pet_id)
                return replace(pet, satiety=satiety, happiness=happiness, energy=energy, sleeping=sleeping)
        except sqlite3.Error:
            raise GameUnavailable("개발 DB에 펫 상태를 저장할 수 없습니다.") from None

    @staticmethod
    def _record_sleep_start(db: sqlite3.Connection, pet_id: int) -> None:
        db.execute(
            """INSERT INTO game_events (event_id, pet_id, event_type, input_json, execution_status)
               VALUES (?, ?, 'sleep_started', '{}', 'success')""",
            (uuid4().hex, pet_id),
        )

    def change_sleep(self, sleeping: bool, test_minutes: int | None = None) -> tuple[PetState, int]:
        if test_minutes is not None and (
            sleeping or type(test_minutes) is not int or not 0 <= test_minutes <= 65535
        ):
            raise ValueError("테스트 수면 시간은 깨울 때 0~65535분의 정수로 입력하세요.")
        try:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                pet = self._pet(db)
                if pet.sleeping == sleeping:
                    raise ValueError("이미 수면 중입니다." if sleeping else "이미 깨어 있습니다.")
                happiness = pet.happiness
                if sleeping:
                    self._record_sleep_start(db, pet.pet_id)
                else:
                    minutes = test_minutes
                    if minutes is None:
                        start = db.execute(
                            """SELECT CAST(strftime('%s', 'now') AS INTEGER) -
                                      CAST(strftime('%s', created_at, '-9 hours') AS INTEGER)
                               FROM game_events
                               WHERE pet_id = ? AND event_type = 'sleep_started' AND delete_yn = 'N'
                               ORDER BY created_at DESC LIMIT 1""",
                            (pet.pet_id,),
                        ).fetchone()
                        minutes = max(0, start[0] or 0) // 60 if start is not None else 0
                    happiness = min(100, happiness + minutes // 10)
                db.execute(
                    f"""UPDATE pets
                        SET sleeping = ?, happiness = ?, updated_at = {CLOCK}
                        WHERE pet_id = ? AND delete_yn = 'N'""",
                    (int(sleeping), happiness, pet.pet_id),
                )
                return replace(pet, sleeping=int(sleeping), happiness=happiness), happiness - pet.happiness
        except sqlite3.Error:
            raise GameUnavailable("수면 상태를 저장할 수 없습니다.") from None

    def apply_shake(self) -> PetState:
        try:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                pet = self._pet(db)
                if pet.sleeping or pet.happiness == 100:
                    return pet
                happiness = min(100, pet.happiness + 5)
                db.execute(
                    f"""UPDATE pets
                        SET happiness = ?, updated_at = {CLOCK}
                        WHERE pet_id = ? AND delete_yn = 'N'""",
                    (happiness, pet.pet_id),
                )
                return replace(pet, happiness=happiness)
        except sqlite3.Error:
            raise GameUnavailable("흔들기 후 행복도를 저장할 수 없습니다.") from None

    def record_action(self, event_id: str, command_id: int, args: tuple[int, ...],
                      execution_status: str) -> str | None:
        animation_id, led_id, sound_id = args
        report = f"가상 Jetson 동작 · {ACTIONS[animation_id]}"
        payload = json.dumps({
            "cmd_id": command_id, "animation_id": animation_id, "led_id": led_id, "sound_id": sound_id,
        })
        try:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                pet = self._pet(db)
                result = db.execute(
                    f"""INSERT INTO game_events
                           (event_id, pet_id, event_type, input_json, execution_status, report_text)
                         VALUES (?, ?, 'action', ?, ?, ?)
                         ON CONFLICT(event_id) DO UPDATE SET
                           execution_status = excluded.execution_status, updated_at = {CLOCK}
                         WHERE game_events.execution_status = 'unknown'
                           AND excluded.execution_status IN ('success', 'failed')""",
                    (event_id, pet.pet_id, payload, execution_status, report),
                )
                return report if result.rowcount else None
        except sqlite3.Error:
            raise GameUnavailable("동작 결과를 저장할 수 없습니다. 마지막 명령을 재전송해 주세요.") from None

    def decide_feed(self, food: str | None, environment: tuple[float, float] | None) -> FeedDecision:
        try:
            with closing(self._connect()) as db:
                pet = self._pet(db)
                (traits_json,) = db.execute("SELECT traits_json FROM pets WHERE pet_id = ?", (pet.pet_id,)).fetchone()
            traits = json.loads(traits_json)
            disliked = traits.get("disliked_foods") if isinstance(traits, dict) else None
        except (sqlite3.Error, TypeError, ValueError):
            raise GameUnavailable("개발 DB에서 먹이기 판단 정보를 읽을 수 없습니다.") from None

        reason = None
        if pet.sleeping:
            reason = "펫이 자고 있어요. 깨운 뒤 다시 밥을 주세요."
        elif food is None:
            reason = "음식을 하나로 확정하지 못했어요. 한 종류만 선택하거나 보여 주세요."
        elif environment is None:
            reason = "온습도 정보를 먼저 전송해 주세요."
        elif pet.satiety >= FULL_SATIETY:
            reason = "펫이 이미 배부른 상태예요."
        elif environment[0] >= HOT_TEMPERATURE:
            reason = "너무 더워서 펫이 먹이를 거절했어요."
        elif not isinstance(disliked, list) or any(not isinstance(item, str) for item in disliked):
            reason = "펫의 음식 선호 정보를 확인해 주세요."
        elif food in disliked:
            reason = "펫이 좋아하지 않는 음식이에요."
        return FeedDecision(pet.pet_id, food, environment, reason)

    def record_feed(self, event_id: str, command_id: int, decision: FeedDecision,
                    status: str, animation_id: int) -> tuple[str | None, PetState | None]:
        approved = decision.reason is None
        report = "밥 주기 · 먹기" if approved else "밥 주기 · 거절"
        payload = json.dumps({
            "cmd_id": command_id, "food": decision.food, "environment": decision.environment,
            "reason": decision.reason, "animation_id": animation_id,
        }, ensure_ascii=False)
        try:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                pet = self._pet(db, decision.pet_id)
                result = db.execute(
                    f"""INSERT INTO game_events
                           (event_id, pet_id, event_type, input_json, function_name, function_args_json,
                            validation_status, execution_status, report_text)
                         VALUES (?, ?, 'feed', ?, ?, ?, ?, ?, ?)
                         ON CONFLICT(event_id) DO UPDATE SET
                           execution_status = excluded.execution_status, updated_at = {CLOCK}
                         WHERE game_events.execution_status = 'unknown'
                           AND excluded.execution_status IN ('success', 'failed')""",
                    (event_id, pet.pet_id, payload, "feed" if approved else None,
                     json.dumps({"food": decision.food}) if approved else None,
                     "accepted" if approved else "fallback", status, report),
                )
                if not result.rowcount:
                    return None, None
                if not approved or status != "success":
                    return report, None
                satiety = min(100, pet.satiety + FEED_SATIETY_GAIN)
                db.execute(
                    f"UPDATE pets SET satiety = ?, updated_at = {CLOCK} WHERE pet_id = ?", (satiety, pet.pet_id),
                )
                return report, replace(pet, satiety=satiety)
        except sqlite3.Error:
            raise GameUnavailable("밥 주기 결과를 저장할 수 없습니다. 마지막 명령을 재전송해 주세요.") from None

    def settle_walk(self, summary: WalkSummary) -> tuple[PetState, dict[str, int | str | list[str]], bool]:
        session_id = f"{summary.session_id:016x}"
        place_ids = sorted(self._places[code] for code in summary.places)
        try:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                pet = self._pet(db)
                previous = db.execute(
                    "SELECT pet_id, campus_minutes, hp_gain FROM walk_sessions WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
                if previous is not None:
                    visits = db.execute(
                        "SELECT place_id FROM walk_visits WHERE session_id = ? ORDER BY place_id",
                        (session_id,),
                    )
                    if (previous["pet_id"], previous["campus_minutes"], [row[0] for row in visits]) != (
                        pet.pet_id, summary.minutes, place_ids,
                    ):
                        raise ValueError("이미 정산한 산책과 내용이 다릅니다.")
                    gain = previous["hp_gain"]
                else:
                    for place in place_ids:
                        if db.execute(
                            "SELECT 1 FROM campus_places WHERE place_id = ? AND delete_yn = 'N'", (place,),
                        ).fetchone() is None:
                            raise ValueError("개발 DB에 등록된 활성 방문 지점이 없습니다.")
                    gain = min(40, 100 - pet.energy,
                               summary.minutes + 5 * len(place_ids) + 10 * ("statue" in place_ids))
                    db.execute(
                        f"""INSERT INTO walk_sessions (session_id, pet_id, campus_minutes, hp_gain, settled_at)
                             VALUES (?, ?, ?, ?, {CLOCK})""", (session_id, pet.pet_id, summary.minutes, gain),
                    )
                    db.executemany(
                        "INSERT INTO walk_visits (session_id, place_id) VALUES (?, ?)",
                        [(session_id, place) for place in place_ids],
                    )
                    pet = replace(pet, energy=pet.energy + gain)
                    db.execute(f"UPDATE pets SET energy = ?, updated_at = {CLOCK} WHERE pet_id = ?",
                               (pet.energy, pet.pet_id))
        except sqlite3.Error:
            raise GameUnavailable("개발 DB에 산책을 저장할 수 없습니다. 재전송할 수 있습니다.") from None
        walk: dict[str, int | str | list[str]] = {
            "session_id": session_id,
            "campus_minutes": summary.minutes,
            "place_ids": place_ids,
            "hp_gain": gain,
        }
        return pet, walk, previous is not None
