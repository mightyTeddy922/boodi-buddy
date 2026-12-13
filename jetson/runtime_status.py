"""읽기 서비스와 런타임이 공유하는 호스트 로컬 상태."""

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic_ns, time

from jetson.vision_result import VisionResult

STATUS_FILE = "runtime-status.json"
STATUS_INTERVAL = 5
STATUS_EXPIRY = 3 * STATUS_INTERVAL
ACTION_MS = 4 * 160
PLAY_WAIT_MS = 5000
FAILED_PHOTO_TTL = 300
PHOTO_REASONS = ("unconfirmed", "multiple", "low_confidence")
WALK_ZONES = ("no_data", "campus", "outside", "no_fix")  # BLE zone 코드 순서


@dataclass(frozen=True)
class FailedFoodPhoto:
    photo_id: str
    jpeg: bytes = field(repr=False)
    reason: str
    captured_at: int = field(default_factory=lambda: int(time()))

    def active(self) -> bool:
        return 0 <= time() - self.captured_at < FAILED_PHOTO_TTL

    def metadata(self) -> dict[str, str | int]:
        return {"id": self.photo_id, "reason": self.reason, "captured_at": self.captured_at}


def write_local_file(path: Path, data: str, *, durable: bool = False) -> None:
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temporary:
        staged: Path = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.flush()
            if durable:
                os.fsync(temporary.fileno())
            staged.replace(path)
            if durable:
                directory: int = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        finally:
            staged.unlink(missing_ok=True)


def write_runtime_status(path: Path, online: bool, connected: bool, env: dict[str, float] | None,
                         vision: VisionResult | None = None, *, walking: bool = False,
                         action: dict[str, int | str] | None = None,
                         failed_photo: FailedFoodPhoto | None = None,
                         progress: dict[str, int | str] | None = None) -> None:
    write_local_file(path, json.dumps({
        "recorded_at": time(), "online": online, "arduino_connected": connected, "env": env,
        "vision": vision.payload() if vision is not None else None,
        "food_photo_id": vision.photo_id if vision is not None else None,
        "failed_food_photo": failed_photo.metadata() if failed_photo and failed_photo.active() else None,
        "walking": walking, "action": action, "walk_progress": progress if walking else None,
    }))


def active_action(value: object) -> dict[str, int | str] | None:
    """같은 Jetson의 단조 시계로 화면에 남아 있는 동작만 반환한다."""
    if not isinstance(value, dict) or type(value.get("started_ns")) is not int:
        return None
    elapsed = (monotonic_ns() - value["started_ns"]) // 1_000_000
    inviting = value.get("play_wait") is True and value.get("animation_id") == 6
    duration = PLAY_WAIT_MS if inviting else ACTION_MS
    if not 0 <= elapsed < duration:
        return None
    event = value.get("event_id")
    if not isinstance(event, str) or not 1 <= len(event) <= 160:
        return None
    for key, low, high in (("pet_id", 1, 2**53-1), ("cmd_id", 0, 2**32-1), ("animation_id", 0, 7)):
        if type(value.get(key)) is not int or not low <= value[key] <= high:
            return None
    return {"event_id": event, "pet_id": value["pet_id"], "cmd_id": value["cmd_id"],
            "animation_id": value["animation_id"], "elapsed_ms": elapsed, "duration_ms": duration,
            **({"play_wait": True} if inviting else {})}


def read_runtime_status(path: Path) -> tuple[dict[str, object], dict[str, float] | None, VisionResult | None]:
    offline: dict[str, bool] = {"online": False, "arduino_connected": False}
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return offline, None, None
    if not isinstance(record, dict):
        return offline, None, None
    recorded_at = record.get("recorded_at")
    if type(recorded_at) not in (int, float) or not 0 <= time() - recorded_at < STATUS_EXPIRY:
        return offline, None, None
    if record.get("online") is not True:
        return offline, None, None
    connected: bool = record.get("arduino_connected") is True
    environment = record.get("env")
    env: dict[str, float] | None = None
    if connected and isinstance(environment, dict):
        temp, humidity = environment.get("temp"), environment.get("humidity")
        if (type(temp) in (int, float) and -3276.8 <= temp <= 3276.7
                and type(humidity) in (int, float) and 0 <= humidity <= 100):
            env = {"temp": temp, "humidity": humidity}
    vision: VisionResult | None = VisionResult.parse(record.get("vision")) if connected else None
    system: dict[str, object] = {"online": True, "arduino_connected": connected,
                                 "walking": connected and record.get("walking") is True}
    progress = record.get("walk_progress")
    if system["walking"] and isinstance(progress, dict):
        seconds, zone = progress.get("walk_seconds"), progress.get("walk_zone")
        if type(seconds) is int and 0 <= seconds <= 65535 * 60 + 59 and zone in WALK_ZONES:
            system.update(walk_seconds=seconds, walk_zone=zone)
    action = active_action(record.get("action")) if connected else None
    photo_id = record.get("food_photo_id")
    if vision and vision.confirmed and isinstance(photo_id, str) and re.fullmatch("[0-9a-f]{32}", photo_id):
        system["food_photo_id"] = photo_id
    failed = record.get("failed_food_photo")
    if (connected and isinstance(failed, dict) and isinstance(failed.get("id"), str)
            and re.fullmatch("[0-9a-f]{32}", failed["id"]) and failed.get("reason") in PHOTO_REASONS
            and type(failed.get("captured_at")) is int and 0 <= time() - failed["captured_at"] < FAILED_PHOTO_TTL):
        system["failed_food_photo"] = {key: failed[key] for key in ("id", "reason", "captured_at")}
    if action is not None:
        system["action"] = action
    return system, env, vision
