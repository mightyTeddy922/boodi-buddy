"""Reproduce selection from the team's Colab training notebooks; no execution of notebook cells."""

from collections import defaultdict
import csv
import json
import random
from common import TEAM, read
from models import digest

LLM = TEAM / "llm"
SEED = 12


def dataset(profile, split):
    folder = "data_hint" if profile == "exp03" else "data"
    p = LLM / folder / (split + ".jsonl")
    source = "qwen3_exp03" if profile == "exp03" else "qwen3"
    cfg = read(LLM / "results" / source / "config.json")
    if cfg["seed"] != SEED or digest(p) != cfg["data"][p.name]:
        raise ValueError(f"학습 당시 seed 또는 데이터와 다릅니다. {p}")
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def select(rows):
    by_rule = defaultdict(list)
    for r in rows:
        by_rule[r["rule"]].append(r)
    rng = random.Random(SEED)
    return [rng.choice(sorted(by_rule[k], key=lambda r: r["id"])) for k in sorted(by_rule)]


def notebook_cases(profile, split):
    if split != "rules41":
        return dataset(profile, split)
    sample = select(dataset(profile, "val"))
    with (LLM / "results/qwen3_exp03/server_Q8_0_rules41.csv").open(encoding="utf-8-sig") as src:
        if len(sample) != 41 or [r["id"] for r in sample] != [r["id"] for r in csv.DictReader(src)]:
            raise ValueError("Colab 41건 순서 또는 ID가 다릅니다.")
    return sample


def notebook_request(row):
    return dict(
        messages=[dict(role=r["role"], content=r["content"]) for r in row["messages"][:2]],
        tools=row["tools"],
        temperature=0,
        max_tokens=128,
    )


def schema_ok(call, tools):
    spec = {t["function"]["name"]: t["function"]["parameters"] for t in tools}.get(call["name"])
    args = call["arguments"]
    if not spec or not isinstance(args, dict):
        return False
    props = spec.get("properties", {})
    if set(args) - set(props) or set(spec.get("required", [])) - set(args):
        return False
    return all(
        ("enum" not in props[k] or v in props[k]["enum"])
        and (props[k].get("type") != "boolean" or type(v) is bool)
        for k, v in args.items()
    )
