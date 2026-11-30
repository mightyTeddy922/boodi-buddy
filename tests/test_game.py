import random

import pytest

from edge import config
from edge.game import state as gs
from edge.game.menu import MAIN, Menu

CFG = config.load()


@pytest.fixture
def game():
    return gs.new_game(CFG)


def test_walk_settles_once(game):
    assert gs.settle_walk(game, 7, 600, 0b1, CFG)["coins"] == 70
    assert gs.settle_walk(game, 7, 600, 0b1, CFG) is None
    assert game.coins == 70


def test_save_roundtrip(game, tmp_path):
    game.tickets = 1
    gs.breed(game, "상찌")
    gs.save(game, tmp_path / "s.json")
    assert gs.load_or_new(tmp_path / "s.json", CFG) == game


def test_breed_ranges(game):
    for seed in range(300):
        g = gs.new_game(CFG)
        g.tickets = 1
        a, b = g.me, g.characters["한성냥이"]
        a.tier, b.tier = 1, 4
        c = gs.breed(g, "한성냥이", random.Random(seed))
        for t in gs.TRAITS:
            assert 0 <= c.traits[t] <= 100 and abs(c.traits[t] - (a.traits[t] + b.traits[t]) / 2) <= 15.5
        assert 1 <= c.tier <= 3 and c.generation == 2 and g.tickets == 0
        assert set(c.parts.values()) <= {a.name, b.name}


def test_breed_refused(game):
    assert not gs.can_breed(game, "상찌")[0]
    game.tickets = 2
    assert not gs.can_breed(game, game.active)[0]
    child = gs.breed(game, "상찌")
    assert not gs.can_breed(game, child.name)[0]


def test_buy(game):
    potion, room = CFG["shop"][0], CFG["shop"][2]
    assert not gs.buy(game, potion)[0]
    game.coins, game.health = 500, 50
    assert gs.buy(game, potion)[0] and game.health == 70
    assert gs.buy(game, room)[0] and not gs.buy(game, room)[0]
    assert game.coins == 500 - potion["price"] - room["price"]


def test_tick(game):
    gs.tick(game, 3600 * 100, CFG["game"])
    assert game.satiety == 0 and game.health < 100


def test_menu():
    m = Menu(CFG["shop"])
    m.key("U")
    assert m.index == len(MAIN) - 1 and m.lines()[-1].startswith("> ")
    m.key("L")
    assert m.key("OK") == ("feed", None)
    for _ in range(3):
        m.key("D")
    m.key("OK")
    assert m.page == "shop" and m.key("OK") == ("buy", CFG["shop"][0])
    m.page, m.index = "breed", 0
    assert m.key("OK", []) is None
