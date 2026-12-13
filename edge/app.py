"""인식 → 판단 → 행동 → 보고 루프."""
import queue
import time

from edge.game import state as gs
from edge.game.menu import Menu
from edge.llm import context, report, rules
from edge.llm.functions import EMOTIONS, LEDS, SOUNDS, validate
from edge.vision.sensors import SensorBins
from edge.vision.voting import FoodVote


class App:
    def __init__(self, cfg, game, link, bus, brain, detector, save_path=None, rule_fallback=True, clock=time.monotonic):
        self.cfg, self.game, self.link, self.bus = cfg, game, link, bus
        self.brain, self.detector, self.save_path = brain, detector, save_path
        self.rule_fallback, self.clock = rule_fallback, clock
        v = cfg["vision"]
        self.vote = FoodVote(v["window"], v["needed"])
        self.bins, self.menu = SensorBins(cfg["thresholds"]), Menu(cfg["shop"])
        self.feed_until = None
        self.last_tick = self.last_ping = clock()

    @property
    def partners(self):
        return [n for n, c in self.game.characters.items() if n != self.game.active and c.generation == 1]

    def start(self):
        for i, p in enumerate(self.cfg["places"]):
            if p["lat"] is not None and p["lon"] is not None:
                self.link.send("PLACE", i, round(p["lat"] * 1e6), round(p["lon"] * 1e6))
        self.link.send("WALK")
        self.show("neutral", "off", "none")
        self.draw_menu()

    def step(self):
        now = self.clock()
        if now - self.last_ping >= 2:
            self.link.send("PING")
            gs.tick(self.game, now - self.last_tick, self.cfg["game"])
            self.last_ping = self.last_tick = now
        for q, handler in ((self.link.events, self.on_serial), (self.bus.inbox, self.on_text)):
            try:
                handler(q.get_nowait())
            except queue.Empty:
                pass
        self.look(now)

    def look(self, now):
        # 밥 주기를 고르지 않았어도 잠금 해제를 위해 프레임은 계속 본다.
        armed = self.feed_until is not None
        if not armed and not self.vote.locked:
            return
        foods, _ = self.detector.read()
        if not armed:
            foods = foods if self.vote.locked else set()
        food = self.vote.update(foods)
        if armed and food:
            self.feed_until = None
            self.decide("food", food=food)
        elif armed and now > self.feed_until:
            self.feed_until = None
            self.decide("unrecognized")

    def on_text(self, text):
        self.decide("text", text=text)

    def on_serial(self, f):
        kind, args = f[0], f[1:]
        try:
            if kind == "S":
                temp, hum, light, shake = (int(a) for a in args)
                for e in self.bins.update(None if temp == -999 else temp / 10, None if hum == -999 else hum / 10,
                                          light, shake, self.clock()):
                    self.decide(e)
                self.publish_state()
            elif kind == "K":
                chosen = self.menu.key(args[0], self.partners)
                if chosen:
                    self.on_menu(*chosen)
                self.draw_menu()
            elif kind == "W":
                self.on_walk(*(int(a) for a in args))
        except (ValueError, IndexError, TypeError):
            self.bus.publish("log", {"error": "잘못된 시리얼 이벤트", "fields": f})

    def on_menu(self, action, value):
        if action == "feed":
            self.feed_until = self.clock() + self.cfg["vision"]["timeout_s"]
        elif action == "status":
            self.say(report.sentence({"name": "get_status", "args": {}}, {}, self.game))
        elif action == "sleep":
            self.act({"name": "set_sleep", "args": {"on": not self.game.sleeping}})
        elif action == "breed":
            self.decide("breed", partner=value)
        elif action == "buy":
            ok, text = gs.buy(self.game, value)
            self.show("happy" if ok else "refuse", "green" if ok else "red", "happy" if ok else "refuse")
            self.say(text)
        self.persist()

    def on_walk(self, walk_id, seconds, mask):
        if seconds == 0 and mask == 0:
            return
        result = gs.settle_walk(self.game, walk_id, seconds, mask, self.cfg)
        # 저장을 마친 뒤에만 Arduino 기록을 지워야 중간에 꺼져도 코인을 잃거나 두 번 받지 않는다.
        self.persist()
        self.link.send("WCLR", walk_id)
        if result:
            self.decide("walk", walk=result)

    def decide(self, event, **extra):
        ctx = context.build(event, self.game, self.bins.values, **extra)
        start, source, say = time.perf_counter(), self.brain.source, ""
        error = ""
        try:
            raw, say = self.brain.decide(ctx)
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
            raw = rules.decide(ctx) if self.rule_fallback else None
            source = "rules" if self.rule_fallback else "error"
        call, why = validate(raw, ctx, self.game)
        if call:
            self.act(call)
        if error and not self.rule_fallback:
            why = why or "LLM 응답 없음"
        text = report.sentence(call, ctx, self.game, say, why if call else "", extra.get("walk"))
        self.bus.publish("log", {"ctx": ctx, "raw": raw, "call": call, "rejected": why, "source": source,
                                 "error": error, "ms": round((time.perf_counter() - start) * 1000, 1)})
        self.say(text)
        self.persist()
        self.publish_state()

    def act(self, call):
        name, a = call["name"], call["args"]
        if name == "feed":
            gs.feed(self.game, self.cfg["game"])
            self.show("eat", "green", "eat")
        elif name == "react":
            self.show(a["emotion"], a["led"], a["sound"])
        elif name == "set_sleep":
            self.game.sleeping = a["on"]
            self.show("sleep" if a["on"] else "happy", "off" if a["on"] else "green", "sleep" if a["on"] else "happy")
        elif name == "get_status":
            hungry = self.game.satiety < 30
            self.show("sad" if hungry else "happy", "red" if hungry else "green", "none")
        elif name == "breed":
            gs.breed(self.game, a["partner"])
            self.show("happy", "green", "happy")

    def show(self, emotion, led, sound):
        self.link.send("FACE", EMOTIONS.index(emotion), self.species())
        self.link.send("LED", LEDS.index(led))
        self.link.send("SND", SOUNDS.index(sound))

    def species(self):
        base = list(self.cfg["characters"])
        body = self.game.me.parts["body"]
        return base.index(body) if body in base else 0

    def draw_menu(self):
        for i, line in enumerate(self.menu.lines(self.partners)):
            self.link.send("TXT", i, line)

    def say(self, text):
        self.bus.publish("report", {"text": text})

    def publish_state(self):
        g = self.game
        self.bus.publish("state", {"name": g.active, "satiety": round(g.satiety), "health": round(g.health),
                                   "sleeping": g.sleeping, "coins": g.coins, "tickets": g.tickets,
                                   "characters": list(g.characters), "sensors": self.bins.values})

    def persist(self):
        if self.save_path:
            gs.save(self.game, self.save_path)
