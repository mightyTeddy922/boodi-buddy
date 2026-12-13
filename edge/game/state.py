"""캐릭터와 게임 상태. 코인·확률은 LLM이 아니라 여기서 계산한다."""
import json
import os
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path

TRAITS = ("식탐", "활발함", "까칠함")
PARTS = ("brow", "eye", "mouth", "ear", "body")


@dataclass
class Character:
    name: str
    traits: dict
    likes: list
    dislikes: list
    tier: int
    parts: dict
    generation: int = 1


@dataclass
class Game:
    characters: dict
    active: str
    satiety: float = 60
    health: float = 100
    sleeping: bool = False
    coins: int = 0
    tickets: int = 0
    inventory: list = field(default_factory=list)
    settled_walks: list = field(default_factory=list)

    @property
    def me(self):
        return self.characters[self.active]


def clamp(v, lo=0, hi=100):
    return max(lo, min(hi, v))


def new_game(cfg):
    chars = {n: Character(n, {t: c[t] for t in TRAITS}, list(c["likes"]), list(c["dislikes"]),
                          c["tier"], {p: n for p in PARTS})
             for n, c in cfg["characters"].items()}
    g = cfg["game"]
    return Game(chars, next(iter(chars)), coins=g["start_coins"], tickets=g["start_tickets"])


def load_or_new(path, cfg):
    if not Path(path).exists():
        return new_game(cfg)
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    raw["characters"] = {k: Character(**v) for k, v in raw["characters"].items()}
    return Game(**raw)


def save(game, path):
    """쓰는 도중 전원이 꺼져도 이전 저장이 남도록 교체 방식으로 저장한다."""
    tmp = Path(str(path) + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(asdict(game), f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def tick(game, seconds, rules):
    hours = seconds / 3600
    game.satiety = clamp(game.satiety - rules["satiety_loss_per_hour"] * hours)
    if game.satiety == 0:
        game.health = clamp(game.health - rules["health_loss_per_hour"] * hours)


def feed(game, rules):
    game.satiety = clamp(game.satiety + rules["feed_gain"])


def buy(game, item):
    if game.coins < item["price"]:
        return False, "코인이 부족해"
    if item["kind"] != "potion" and item["id"] in game.inventory:
        return False, "이미 가지고 있어"
    game.coins -= item["price"]
    if item["kind"] == "potion":
        game.health = clamp(game.health + item["heal"])
    else:
        game.inventory.append(item["id"])
    return True, "샀어!"


def settle_walk(game, walk_id, seconds, mask, cfg):
    """산책 기록을 코인으로 바꾼다. 같은 기록은 한 번만 정산하고 중복이면 None."""
    if walk_id in game.settled_walks:
        return None
    g = cfg["game"]
    visited = [p for i, p in enumerate(cfg["places"]) if mask >> i & 1]
    coins = seconds // 60 * g["coins_per_minute"] + len(visited) * g["coins_per_place"]
    coins += sum(g["special_bonus"] for p in visited if p["special"])
    game.coins += coins
    game.settled_walks = (game.settled_walks + [walk_id])[-50:]
    return {"coins": coins, "minutes": seconds // 60, "places": [p["name"] for p in visited]}


def can_breed(game, partner):
    if partner not in game.characters or partner == game.active:
        return False, "교배할 상대가 없어"
    if game.tickets < 1:
        return False, "교배 티켓이 없어"
    if game.me.generation != 1 or game.characters[partner].generation != 1:
        return False, "1세대끼리만 교배할 수 있어"
    return True, ""


def breed(game, partner, rng=random):
    ok, why = can_breed(game, partner)
    if not ok:
        raise ValueError(why)
    a, b = game.me, game.characters[partner]
    traits = {t: int(clamp(round((a.traits[t] + b.traits[t]) / 2 + rng.randint(-15, 15)))) for t in TRAITS}
    low, high = sorted((a.tier, b.tier))
    # 0.5 올림: Python round는 짝수 쪽으로 반올림하므로 쓰지 않는다.
    tier = int(clamp(int(0.7 * low + 0.3 * high + rng.uniform(-1, 1) + 0.5), 1, 4))
    parts = {p: rng.choice((a, b)).parts[p] for p in PARTS}
    n = 1
    while f"아기{n}" in game.characters:
        n += 1
    likes = list(dict.fromkeys(a.likes + b.likes))
    dislikes = [f for f in dict.fromkeys(a.dislikes + b.dislikes) if f not in likes]
    child = Character(f"아기{n}", traits, likes, dislikes, tier, parts, 2)
    game.characters[child.name] = child
    game.tickets -= 1
    return child
