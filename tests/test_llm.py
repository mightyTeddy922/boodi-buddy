import json

import pytest

from edge import config
from edge.game import state as gs
from edge.llm import context, rules
from edge.llm.client import parse
from edge.llm.functions import DEFAULT, validate
from evaluation.llm_eval import score
from training.make_dataset import COUNTS, build

CFG = config.load()


def ctx(event, game=None, **kw):
    return context.build(event, game or gs.new_game(CFG), {}, **kw)


FEED = {"name": "feed", "args": {"food": "banana"}}


def test_feed_must_match_recognition():
    g = gs.new_game(CFG)
    assert validate(FEED, ctx("food", food="banana"), g) == (FEED, "")
    assert validate(FEED, ctx("food", food="apple"), g)[0] == DEFAULT
    assert validate(FEED, ctx("text", text="바나나 줘"), g)[0] == DEFAULT
    g.sleeping = True
    assert validate(FEED, ctx("food", food="banana"), g)[0] == DEFAULT


@pytest.mark.parametrize("bad", [
    {"name": "rm", "args": {}}, {"name": None, "args": {}}, {"name": ["feed"], "args": {}}, {"name": "feed", "args": None},
    {"name": "feed", "args": {"food": "pizza"}}, {"name": "feed", "args": {"food": ["banana"]}},
    {"name": "set_sleep", "args": {"on": "true"}}, {"name": "set_sleep", "args": {"on": 1}},
    {"name": "get_status", "args": {"x": 1}}, {"name": "react", "args": {"emotion": "happy"}}])
def test_bad_calls_become_default(bad):
    call, why = validate(bad, ctx("food", food="banana"), gs.new_game(CFG))
    assert call == DEFAULT and why


def test_no_call_only_for_chat():
    g = gs.new_game(CFG)
    assert validate(None, ctx("text", text="안녕"), g) == (None, "")
    assert validate(None, ctx("hot"), g)[0] == DEFAULT


def test_breed_without_ticket():
    call, why = validate({"name": "breed", "args": {"partner": "상찌"}}, ctx("text", text="교배"), gs.new_game(CFG))
    assert call["args"]["emotion"] == "refuse" and "티켓" in why


def test_parse():
    tc = lambda a: {"function": {"name": "feed", "arguments": a}}
    assert parse({"content": None, "tool_calls": [tc('{"food":"banana"}')]})[0] == FEED
    assert parse({"content": "안녕"}) == (None, "안녕")
    assert parse({"tool_calls": [tc("{깨짐")]})[0]["args"] is None
    two = parse({"tool_calls": [tc("{}"), tc("{}")]})[0]
    assert validate(two, ctx("food", food="banana"), gs.new_game(CFG))[0] == DEFAULT


def test_same_banana_eaten_then_refused():
    g = gs.new_game(CFG)
    g.satiety = 30
    assert rules.decide(ctx("food", g, food="banana"))["name"] == "feed"
    gs.feed(g, CFG["game"])
    g.satiety = 90
    assert rules.decide(ctx("food", g, food="banana"))["name"] == "react"


def test_personality_changes_decision():
    g = gs.new_game(CFG)
    g.satiety = 70
    c = ctx("food", g, food="apple")
    assert rules.decide(c)["name"] == "feed"
    assert rules.decide({**c, "식탐": 10})["name"] == "react"


def test_dataset():
    rows = build(CFG)
    assert len(rows) == 720
    assert {c: sum(r["category"] == c for r in rows) for c in COUNTS} == COUNTS
    assert len({json.dumps(r["input"], sort_keys=True) for r in rows}) == 720
    where = {}
    for r in rows:
        assert where.setdefault(r["group"], r["split"]) == r["split"]
        if r["category"] == "자연어 명령":
            assert r["target"]["name"] == "set_sleep", r["input"]["text"]
        if r["category"] == "상태 질문":
            assert r["target"]["name"] == "get_status", r["input"]["text"]
        if r["category"] == "잡담":
            assert r["target"] is None, r["input"]["text"]
        if r["category"] == "교배":
            assert r["target"]["name"] == ("breed" if r["input"]["tickets"] else "react")
    assert {r["split"] for r in rows} == {"train", "validation", "test"}


def test_contrast_pairs_differ_only_in_personality():
    rows, groups = build(CFG), {}
    for r in rows:
        if "contrast" in r["group"]:
            groups.setdefault(r["group"], []).append(r)
    assert len(groups) == 50
    for a, b in groups.values():
        assert {a["target"]["name"], b["target"]["name"]} == {"feed", "react"} and a["split"] == b["split"]
        assert all(a["input"][k] == b["input"][k] for k in a["input"] if k not in gs.TRAITS)


def test_dataset_draft_passes_validator():
    for r in build(CFG):
        g = gs.new_game(CFG)
        g.active, g.sleeping, g.tickets = next(n for n in g.characters if n not in r["input"]["partners"]), r["input"]["sleeping"], r["input"]["tickets"]
        assert validate(r["target"], r["input"], g)[1] == "", r


def test_score():
    s = score([(FEED, FEED), (FEED, {"name": "feed", "args": {}}), (None, FEED), (None, None)])
    assert (s["함수명 정확도"], s["함수명+인자 정확도"], s["불필요 호출률"]) == (1, 0.5, 0.5)
