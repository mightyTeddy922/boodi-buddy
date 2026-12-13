"""실물 게임 런타임의 SQLite 트랜잭션과 로컬 실행 상태."""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import uuid4

from simulator.ble_codec import COMMAND_LIMITS, CommandCode, validate_args

from jetson.runtime_status import write_local_file
from jetson.vision_result import VisionResult

CLOCK = "DATETIME('now', '+9 hours')"
CHARACTER_IDS = {"sangsang_bugi": 1, "boogi": 1, "nyangi": 2, "sangjji": 3}


@dataclass(frozen=True)
class Pet:
    pet_id: int
    name: str
    character_code: str
    satiety: int
    happiness: int
    energy: int
    sleeping: int

    def device_state(self) -> tuple[int, ...]:
        return CHARACTER_IDS[self.character_code], self.satiety, self.happiness, self.energy, self.sleeping

    def mqtt_state(self) -> dict[str, str | int]:
        return {"pet_id": self.pet_id, "name": self.name, "satiety": self.satiety,
                "happiness": self.happiness, "energy": self.energy, "sleeping": self.sleeping}


class RuntimeStore:
    def __init__(self, path: Path) -> None:
        self._database: str = path.resolve().as_uri() + "?mode=rw"
        self.directory: Path = path.parent

    def _connect(self) -> sqlite3.Connection:
        db: sqlite3.Connection = sqlite3.connect(self._database, uri=True, timeout=2)
        db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _active(db: sqlite3.Connection) -> Pet:
        row: sqlite3.Row | None = db.execute(
            """SELECT p.pet_id, p.name, p.character_code, p.satiety, p.happiness, p.energy, p.sleeping
               FROM active_pet AS a JOIN pets AS p ON p.pet_id = a.pet_id
               WHERE a.selection_id = 1 AND a.delete_yn = 'N' AND p.delete_yn = 'N'"""
        ).fetchone()
        if row is None or row["character_code"] not in CHARACTER_IDS:
            raise ValueError("동기화할 수 있는 활성 펫이 없습니다.")
        pet: Pet = Pet(**dict(row))
        validate_args(pet.device_state(), COMMAND_LIMITS[CommandCode.STATE])
        return pet

    def state(self) -> Pet:
        with closing(self._connect()) as db:
            return self._active(db)

    def decay_satiety(self, pet_id: int, points: int) -> tuple[Pet, int]:
        """현재 활성 펫에만 경과분을 반영하고 확정 상태와 실제 감소량을 반환한다."""
        if type(points) is not int or points <= 0:
            raise ValueError("포만감 감소량은 양의 정수여야 합니다.")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            pet = self._active(db)
            if pet.pet_id != pet_id:
                raise ValueError("포만감을 계산하던 캐릭터가 변경되었습니다.")
            loss = min(pet.satiety, points)
            if not loss:
                return pet, 0
            updated = replace(pet, satiety=pet.satiety - loss)
            db.execute(f"UPDATE pets SET satiety = ?, updated_at = {CLOCK} WHERE pet_id = ?",
                       (updated.satiety, pet_id))
            return updated, loss

    def select_character(self, character_id: int) -> Pet:
        codes = tuple(code for code, number in CHARACTER_IDS.items() if number == character_id)
        if not codes:
            raise ValueError("정의되지 않은 캐릭터입니다.")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = self._active(db)
            if current.sleeping:
                raise ValueError("수면 중에는 캐릭터를 바꿀 수 없습니다.")
            if CHARACTER_IDS[current.character_code] == character_id:
                return current
            placeholders = ", ".join("?" for _ in codes)
            row = db.execute(
                f"""SELECT pet_id, name, character_code, satiety, happiness, energy, sleeping
                    FROM pets WHERE delete_yn = 'N' AND character_code IN ({placeholders})
                    ORDER BY CASE WHEN character_code = ? THEN 0 ELSE 1 END, pet_id LIMIT 1""",
                (*codes, codes[0]),
            ).fetchone()
            if row is None:
                raise ValueError("선택할 수 있는 캐릭터가 없습니다.")
            pet = Pet(**dict(row))
            validate_args(pet.device_state(), COMMAND_LIMITS[CommandCode.STATE])
            db.execute(f"UPDATE active_pet SET pet_id = ?, updated_at = {CLOCK} WHERE selection_id = 1 AND delete_yn = 'N'",
                       (pet.pet_id,))
            return pet

    def shake(self) -> Pet | None:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            pet: Pet = self._active(db)
            if pet.sleeping:
                return None
            happiness: int = min(100, pet.happiness + 5)
            db.execute(f"UPDATE pets SET happiness = ?, updated_at = {CLOCK} WHERE pet_id = ?",
                       (happiness, pet.pet_id))
            return replace(pet, happiness=happiness)

    def wake(self) -> Pet:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            pet: Pet = self._active(db)
            if not pet.sleeping:
                return pet
            started: sqlite3.Row | None = db.execute(
                """SELECT CAST(strftime('%s', 'now') AS INTEGER) -
                          CAST(strftime('%s', created_at, '-9 hours') AS INTEGER)
                   FROM game_events
                   WHERE pet_id = ? AND event_type = 'sleep_started' AND delete_yn = 'N'
                     AND execution_status = 'success'
                   ORDER BY created_at DESC, event_id DESC LIMIT 1""", (pet.pet_id,)
            ).fetchone()
            seconds: int = max(0, started[0] or 0) if started else 0
            happiness: int = min(100, pet.happiness + seconds // 600)
            db.execute(
                f"UPDATE pets SET sleeping = 0, happiness = ?, updated_at = {CLOCK} WHERE pet_id = ?",
                (happiness, pet.pet_id),
            )
            return replace(pet, sleeping=0, happiness=happiness)

    def sleep(self) -> Pet:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            pet: Pet = self._active(db)
            if pet.sleeping:
                return pet
            db.execute(
                """INSERT INTO game_events (event_id, pet_id, event_type, input_json, execution_status)
                   VALUES (?, ?, 'sleep_started', '{}', 'success')""", (uuid4().hex, pet.pet_id),
            )
            db.execute(f"UPDATE pets SET sleeping = 1, updated_at = {CLOCK} WHERE pet_id = ?", (pet.pet_id,))
            return replace(pet, sleeping=1)

    def start_action(self, pet_id: int, command_id: int, sequence: int, action: str,
                     vision: VisionResult | None = None, *, animation_id: int) -> str:
        event_id: str = uuid4().hex
        details: dict[str, object] = {"cmd_id": command_id, "seq": sequence, "animation_id": animation_id}
        if vision is not None:
            details["vision"] = vision.payload()
        with closing(self._connect()) as db, db:
            db.execute(
                """INSERT INTO game_events (event_id, pet_id, event_type, input_json, validation_status,
                                            execution_status, report_text)
                   VALUES (?, ?, ?, ?, ?, 'unknown', ?)""",
                (event_id, pet_id, action, json.dumps(details),
                 "fallback" if action == "feed" else None, "게임기 실행 결과를 확인하지 못했어요."),
            )
        return event_id

    def finish_action(self, event_id: str, action: str, outcome: str, vision: VisionResult | None = None) -> str:
        success_report: str = {
            "shake": "놀이 동작을 실행했어요.",
            "feed": ("먹이는 찾았지만 먹이기 판단을 할 수 없어요." if vision is not None
                     else "먹이를 인식할 수 없어 거절했어요."),
        }[action]
        report: str = {
            "success": success_report,
            "failed": "게임기가 동작을 수행하지 못했어요.",
            "unknown": "게임기 실행 결과를 확인하지 못했어요.",
        }[outcome]
        with closing(self._connect()) as db, db:
            db.execute(
                f"""UPDATE game_events SET execution_status = ?, report_text = ?, updated_at = {CLOCK}
                    WHERE event_id = ? AND execution_status = 'unknown'""",
                (outcome, report, event_id),
            )
        return report

    def settle_walk(self, session_id: str, minutes: int, places: tuple[str, ...]) -> tuple[Pet | None, int]:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous: sqlite3.Row | None = db.execute(
                "SELECT campus_minutes, hp_gain FROM walk_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            if previous is not None:
                saved_places: tuple[str, ...] = tuple(row[0] for row in db.execute(
                    "SELECT place_id FROM walk_visits WHERE session_id = ? ORDER BY place_id", (session_id,)
                ))
                if (previous["campus_minutes"], saved_places) != (minutes, places):
                    raise ValueError("이미 정산한 산책과 내용이 다릅니다.")
                return None, previous["hp_gain"]
            pet: Pet = self._active(db)
            for place in places:
                if not db.execute(
                    "SELECT 1 FROM campus_places WHERE place_id = ? AND delete_yn = 'N'", (place,)
                ).fetchone():
                    raise ValueError("DB에 등록된 운영 방문 지점이 아닙니다.")
            gain: int = min(100 - pet.energy, 40, minutes + len(places) * 5 + 10 * ("statue" in places))
            db.execute(
                f"""INSERT INTO walk_sessions (session_id, pet_id, campus_minutes, hp_gain, settled_at)
                    VALUES (?, ?, ?, ?, {CLOCK})""", (session_id, pet.pet_id, minutes, gain),
            )
            db.executemany("INSERT INTO walk_visits (session_id, place_id) VALUES (?, ?)",
                           [(session_id, place) for place in places])
            db.execute(f"UPDATE pets SET energy = ?, updated_at = {CLOCK} WHERE pet_id = ?",
                       (pet.energy + gain, pet.pet_id))
            return replace(pet, energy=pet.energy + gain), gain


class CommandIds:
    """명령 범위를 디스크에 먼저 예약하여 프로세스 재시작 후 ID 재사용을 막는다."""

    def __init__(self, path: Path) -> None:
        self._path: Path = path
        try:
            self._limit: int = int(path.read_text(encoding="ascii"))
        except FileNotFoundError:
            self._limit = 0
        if not 0 <= self._limit < 2**32:
            raise ValueError("저장한 BLE 명령 ID 범위가 유효하지 않습니다.")
        self._last: int = self._limit

    def next(self) -> int:
        if self._last == self._limit:
            if self._last == 2**32 - 1:
                raise OverflowError("BLE 명령 ID 범위를 소진했습니다.")
            limit: int = min(self._last + 256, 2**32 - 1)
            write_local_file(self._path, str(limit), durable=True)
            self._limit = limit
        self._last += 1
        return self._last
