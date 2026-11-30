import queue
import shutil
import subprocess
from pathlib import Path

import pytest

from edge import config
from edge.app import App
from edge.comm.fake import FakeDetector, FakeLink
from edge.comm.mqtt import LocalBus
from edge.comm.protocol import MAX_LINE, decode, encode
from edge.comm.serial_link import SerialLink
from edge.game import state as gs
from edge.llm.client import RuleClient
from edge.vision.sensors import SensorBins
from edge.vision.voting import FoodVote

CFG = config.load()


def test_protocol():
    assert decode(encode("C", 1, "PING")) == ["C", "1", "PING"]
    assert decode(b"C,1,PING*00") is None
    assert decode(b"\xff\xfe*00") is None
    with pytest.raises(ValueError):
        encode("C", "x" * MAX_LINE)


def test_vote_three_of_five_and_no_repeat():
    v = FoodVote()
    assert [v.update(f) for f in ({"banana"}, set(), {"banana"}, set(), {"banana"})] == [None] * 4 + ["banana"]
    assert all(v.update({"banana"}) is None for _ in range(50))
    for _ in range(5):
        v.update(set())
    assert [v.update({"banana"}) for _ in range(3)][-1] == "banana"


def test_sensor_events_only_on_change():
    b = SensorBins(CFG["thresholds"])
    assert b.update(24, 50, 600, 0, 0) == []
    assert b.update(31, 76, 600, 0, 2) == ["humid", "hot"]
    assert b.update(27, 69, 600, 0, 4) == []  # 여유 구간
    assert b.update(25, 60, 100, 1, 6) == ["cool", "dark", "shake"]
    assert b.update(None, None, 100, 1, 8) == []  # 흔들림 대기, 센서 실패


class PtyLikeSerial:
    """Arduino 흉내: ACK를 drop번 잃어버린다."""

    def __init__(self, drop=0):
        self.out, self.drop, self.writes = queue.Queue(), drop, []

    def write(self, data):
        self.writes.append(data)
        if self.drop:
            self.drop -= 1
            return
        self.out.put(encode("A", decode(data)[1], "OK"))

    def read(self, _n):
        try:
            return self.out.get(timeout=0.02)
        except queue.Empty:
            return b""

    def close(self):
        pass


@pytest.mark.parametrize("drop,ok,tries", [(0, True, 1), (2, True, 3), (9, False, 3)])
def test_serial_retry(drop, ok, tries):
    s = PtyLikeSerial(drop)
    link = SerialLink("", timeout=0.1, serial_obj=s)
    assert link.send("PING") is ok and len(s.writes) == tries and len(set(s.writes)) == 1
    link.close()


def make(**kw):
    t = [0.0]
    app = App(CFG, gs.new_game(CFG), FakeLink(), LocalBus(False), kw.pop("brain", RuleClient()), FakeDetector(),
              clock=lambda: t[0], **kw)
    return app, t


def test_demo_banana_twice():
    app, _ = make()
    app.game.satiety = 40
    app.on_serial(["K", "OK"])
    app.detector.foods = {"banana"}
    for _ in range(30):
        app.step()
    logs = lambda: [d for t, d in app.bus.sent if t == "log"]
    assert [d["call"]["name"] for d in logs()] == ["feed"]
    app.on_serial(["K", "OK"])
    for _ in range(30):
        app.step()  # 계속 들고 있으면 다시 판단하지 않음
    assert len(logs()) == 1
    app.detector.foods = set()
    for _ in range(6):
        app.step()
    app.detector.foods = {"banana"}
    for _ in range(6):
        app.step()
    assert logs()[-1]["call"]["name"] == "react"


def test_feed_timeout():
    app, t = make()
    app.on_serial(["K", "OK"])
    t[0] = 20
    app.step()
    assert app.bus.sent[-3][1]["ctx"]["event"] == "unrecognized"


class Down:
    source = "llm"

    def decide(self, ctx):
        raise OSError("down")


def test_llm_down():
    app, _ = make(brain=Down())
    app.decide("text", text="이제 자자")
    assert app.game.sleeping
    app, _ = make(brain=Down(), rule_fallback=False)
    app.decide("text", text="이제 자자")
    assert not app.game.sleeping


def test_walk_saved_before_clear(tmp_path):
    path = tmp_path / "s.json"
    app, _ = make(save_path=path)
    original = app.link.send

    def send(cmd, *args):
        if cmd == "WCLR":
            assert 9 in gs.load_or_new(path, CFG).settled_walks
        return original(cmd, *args)
    app.link.send = send
    app.on_serial(["W", "9", "600", "1"])
    app.on_serial(["W", "9", "600", "1"])
    assert app.game.coins == 70 and app.link.sent.count(("WCLR", 9)) == 2


def test_garbage_serial_is_logged():
    app, _ = make()
    for f in (["S", "x"], ["K"], ["W", "1"], ["??"]):
        app.on_serial(f)


CPP = r'''
#include <assert.h>
#include <stdio.h>
#include "proto.h"
int main() {
  char a[] = "C,1,PING*%s"; assert(checkLine(a)); assert(!strcmp(a, "C,1,PING"));
  char b[] = "C,1,PING*00"; assert(!checkLine(b));
  char c[] = "nostar"; assert(!checkLine(c));
  char d[] = "a,,b"; char *p = d; assert(!strcmp(nextField(&p), "a")); assert(!*nextField(&p));
  assert(!strcmp(nextField(&p), "b")); assert(!nextField(&p));
  int32_t v = nmeaToMicro("3735.1234", 'N'); assert(v >= 37585389 && v <= 37585391);
  v = nmeaToMicro("12700.5000", 'E'); assert(v >= 127008332 && v <= 127008334);
  assert(nmeaToMicro("", 'N') == 0); assert(nmeaToMicro("3735.1234", 'S') < 0);
  char r[100]; const char *body = "GPRMC,081836,A,3735.1234,N,12700.5000,E,002.5,360.0,301126,,";
  Fix f; snprintf(r, sizeof r, "$%%s*%%02X", body, lineXor(body, strlen(body)));
  assert(parseRmc(r, f) && f.knots > 2.4f);
  const char *bad = "GPRMC,081836,V,,,,,,,301126,,";
  snprintf(r, sizeof r, "$%%s*%%02X", bad, lineXor(bad, strlen(bad))); assert(!parseRmc(r, f));
  char e[] = "$"; assert(!parseRmc(e, f)); char g[] = ""; assert(!parseRmc(g, f));
  assert(near(37585390, 127008333, 37585500, 127008333, 20));
  assert(!near(37585390, 127008333, 37585690, 127008333, 20));
}
'''


@pytest.mark.skipif(not shutil.which("c++"), reason="C++ 컴파일러 없음")
def test_firmware_logic_on_host(tmp_path):
    root = Path(__file__).parent.parent / "firmware" / "boodi"
    src = tmp_path / "t.cpp"
    src.write_text(CPP % encode("C", 1, "PING").decode().strip().split("*")[1])
    exe = tmp_path / "t"
    subprocess.run(["c++", "-std=c++11", "-fsanitize=address,undefined", f"-I{root}", str(src), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
