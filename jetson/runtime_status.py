"""읽기 서비스와 런타임이 공유하는 호스트 로컬 상태."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import time

from jetson.vision_result import VisionResult

STATUS_FILE = "runtime-status.json"
STATUS_INTERVAL = 5
STATUS_EXPIRY = 3 * STATUS_INTERVAL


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
                         vision: VisionResult | None = None) -> None:
    write_local_file(path, json.dumps({
        "recorded_at": time(), "online": online, "arduino_connected": connected, "env": env,
        "vision": vision.payload() if vision is not None else None,
    }))


def read_runtime_status(path: Path) -> tuple[dict[str, bool], dict[str, float] | None, VisionResult | None]:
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
    return {"online": True, "arduino_connected": connected}, env, vision
