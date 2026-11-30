import argparse
import os
import time

from edge import config
from edge.app import App
from edge.comm.fake import FakeDetector, FakeLink
from edge.comm.mqtt import LocalBus, MqttBus
from edge.comm.serial_link import SerialLink
from edge.game import state
from edge.llm.client import LlamaClient, RuleClient

HELP = "banana 등 음식 | hot cool dark light shake | walk | key U/D/L/R/OK | 그 밖의 글 = 말 걸기 | q"


def simulate(app):
    """키보드로 입력하는 시뮬레이터. 하드웨어와 LLM 없이 돌아간다."""
    print(HELP)
    walk_id = 0
    app.start()
    while (line := input("> ").strip()) != "q":
        if line in ("banana", "apple", "orange", "broccoli", "carrot"):
            app.decide("food", food=line)
        elif line in ("hot", "cool", "dark", "light", "shake"):
            app.decide(line)
        elif line == "walk":
            walk_id = max([walk_id, *app.game.settled_walks]) + 1
            app.on_walk(walk_id, 600, 1)
        elif line.startswith("key "):
            app.on_serial(["K", line[4:].upper()])
            print("\n".join(app.menu.lines(app.partners)))
        elif line:
            app.on_text(line)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sim", action="store_true", help="하드웨어 없이 키보드로 실행")
    p.add_argument("--rules", action="store_true", help="LLM 대신 규칙으로 판단 (개발용)")
    p.add_argument("--no-fallback", action="store_true", help="LLM 실패 시 규칙으로 대체하지 않음 (평가·시연용)")
    p.add_argument("--save", default="save.json")
    a = p.parse_args()
    config.load_env()
    cfg = config.load()
    brain = RuleClient() if a.rules else LlamaClient(**cfg["llm"])
    game = state.load_or_new(a.save, cfg)
    v = cfg["vision"]
    if a.sim:
        app = App(cfg, game, FakeLink(), LocalBus(), brain, FakeDetector(), a.save, not a.no_fallback)
        return simulate(app)
    from edge.vision.detector import Detector
    detector, bus = Detector(v["model"], v["camera"], v["confidence"]), MqttBus()
    port = os.getenv("SERIAL_PORT", "/dev/ttyACM0")
    while True:  # 산책하러 분리했다가 다시 꽂으면 자동으로 재연결
        try:
            link = SerialLink(port)
        except OSError:
            time.sleep(2)
            continue
        app = App(cfg, game, link, bus, brain, detector, a.save, not a.no_fallback)
        app.start()
        while True:
            if not link.events.empty() and link.events.queue[0][0] == "LOST":
                break
            app.step()
            time.sleep(0.01)
        link.close()


if __name__ == "__main__":
    main()
