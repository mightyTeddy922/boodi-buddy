"""실제 모델과 로컬 인식 서버를 쓰고 카메라와 BLE 응답만 교체한 격리 시험."""
import argparse
import asyncio
import csv
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
from contextlib import closing

from common import TEAM, read, start, table, telemetry
from instrument import install
from models import digest
from profile_vision import REFERENCE
from yolo import SOURCE, configure_tf32, tf32_mode

sys.path.insert(1, str(TEAM / "simulator"))
from jetson.ai_bridge import AIEventBridge
from jetson.runtime_session import GameSession
from jetson.runtime_store import CommandIds, RuntimeStore
from jetson.vision_result import VisionClient
from jetson.yolo.vision_server import Detector, VisionHTTPServer
from llm.runtime import LLMRuntime
from simulator.arduino.device import VirtualArduino


class Still:
    """한 요청 안에서는 같은 공개 사진을 반복해 프레임 투표를 거친다."""

    def read(self):
        self.reads += 1
        return True, self.image

    def show(self, path):
        import cv2
        self.image, self.reads = cv2.imread(str(path)), 0
        if self.image is None:
            raise ValueError("JPEG decode failed")


def cases(rows):
    # 인식률을 추정하지 않는다. 두 처리 경로의 비용을 보려는 의도적 층화다.
    source = [r for r in rows if r["trial"] == "1" and r["gold"] == "banana"]
    hit = [int(r["frame"]) for r in source if r["label"] == "banana" and float(r["conf"]) >= .5]
    miss = [int(r["frame"]) for r in source if r["label"] == "none"]
    if min(len(set(hit)), len(set(miss))) < 10:
        raise ValueError("need 10 distinct hits and misses each")
    return [(kind, frame) for pair in zip(hit[:10], miss[:10]) for kind, frame in zip(("hit", "miss"), pair)]


async def run(path, rt, addr, still, samples, files):
    with closing(sqlite3.connect(path)) as db, db:
        for name in ("ddl.sql", "seed-prod.sql"):
            db.executescript((TEAM / "docs/specifications" / name).read_text(encoding="utf-8"))
    dev = VirtualArduino(frozenset({1}))
    dev.connected = True
    client = VisionClient(6, *addr)
    traces = []
    install(traces.append)

    async def detect():
        return await asyncio.to_thread(client.detect)

    async def send(packet):
        result = dev.receive(packet)
        if result.packet:
            session.receive_event(result.packet)

    store = RuntimeStore(path)
    session = GameSession(store, CommandIds(path.with_name("ids")), {1: "statue"}, 4, lambda *a: None,
                          lambda *a, **k: None, detect, AIEventBridge(path, rt, report=True), True)
    session.connected = True
    session.environment = {"temp": 24, "humidity": 55}
    dest = start("profile", "replay")
    with telemetry(dest):
        for i, (kind, frame) in enumerate(samples, 1):
            still.show(files[frame])
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("UPDATE pets SET satiety=30, happiness=50, energy=50, sleeping=0 WHERE pet_id=1")
            pet = store.state()
            if pet.pet_id != 1 or not await session._sync(send, pet):
                raise RuntimeError("cannot initialize virtual pet")
            await session._feed(send, pet, i)
            row = traces[-1]
            row.update(origin="replay", case=kind, frame=frame, reads=still.reads, end_satiety=store.state().satiety)
            table(dest / "events.csv", traces)
    session.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path)
    parser.add_argument("--url", required=True)
    args = parser.parse_args()
    rt = LLMRuntime("exp04", url=args.url.rstrip("/"), guard_mode="validate")
    rt.ensure_server()
    engine = SOURCE / "yolo26n_selected.engine"
    files = sorted((SOURCE / "food/eval/images").glob("*.jpg"))
    if sorted(map(digest, files)) != read(REFERENCE / "config.json")["inputs"]["evaluation"]:
        raise ValueError("different evaluation set")
    if digest(engine) != read(REFERENCE / "FP16/summary.json")["sha256"]:
        raise ValueError("different engine")
    with args.frames.open(encoding="utf-8-sig") as f:
        samples = cases(csv.DictReader(f))
    configure_tf32(tf32_mode(engine))
    os.environ.update(YOLO_CONFIG_DIR=str(SOURCE / "config"), YOLO_OFFLINE="true")
    import cv2
    from jetson.yolo.vision import FoodVision
    cv2.setNumThreads(1)
    model = FoodVision(str(engine))
    for path in files[:100]:
        model.detect(cv2.imread(str(path)))
    source = Still()
    detector = Detector(model, None, 3, lambda _: source)
    with VisionHTTPServer(("127.0.0.1", 0), detector) as server, tempfile.TemporaryDirectory() as tmp:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            asyncio.run(run(Path(tmp) / "test.db", rt, server.server_address, source, samples, files))
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
