import json
import os
from pathlib import Path

PATH = Path(__file__).with_name("config.json")


def load(path=PATH):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_env(path=Path(__file__).parent.parent / ".env"):
    """.env를 환경변수로 읽는다. 이미 있는 값은 덮어쓰지 않는다."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip())
