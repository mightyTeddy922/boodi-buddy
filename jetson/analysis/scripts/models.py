"""Retrieve only the six GGUF files listed in the Drive manifest."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import time

import requests

HERE = Path(__file__).resolve().parents[1] / "models"
MANIFEST = json.loads((HERE / "drive.json").read_text())


def digest(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def valid(path, entry):
    return path.is_file() and path.stat().st_size == entry["bytes"] and digest(path) == entry["sha256"]


def fetch(entry, host):
    path = HERE / entry["name"]
    if path.exists() or path.is_symlink():
        if not valid(path, entry):
            raise ValueError(f"{path.name} 파일 해시 불일치. 기존 파일을 유지합니다.")
        return
    local = Path.home() / "boodi-buddy" / "models" / path.name
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        part = Path(tmp) / "model.part"
        if valid(local, entry):
            shutil.copyfile(local, part)
        else:
            params = dict(id=entry["id"], export="download", confirm="t")
            with (
                requests.get(host, params=params, stream=True, timeout=(10, 75)) as reply,
                part.open("wb") as out,
            ):
                reply.raise_for_status()
                for block in reply.iter_content(1024 * 1024):
                    if (not out.tell() and not block.startswith(b"GGUF")) or out.tell() + len(
                        block
                    ) > entry["bytes"]:
                        raise ValueError("GGUF 다운로드 응답을 확인하세요.")
                    out.write(block)
        if not valid(part, entry):
            raise ValueError("Drive에 등록된 크기 또는 SHA-256과 다릅니다.")
        path.hardlink_to(part)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true", help="누락된 GGUF만 다운로드")
    args = p.parse_args()
    missing = 0
    for model in MANIFEST:
        if args.fetch:
            for attempt in range(3):
                try:
                    fetch(model, "https://drive.usercontent.google.com/download")
                    break
                except (OSError, ValueError) as exc:
                    print(model["name"], type(exc).__name__, flush=True)
                    if attempt < 2:
                        time.sleep(2)
        ok = valid(HERE / model["name"], model)
        print(model["name"], "SHA256 OK" if ok else "미확인", flush=True)
        missing += not ok
    raise SystemExit(1 if missing else 0)
