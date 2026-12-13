"""Recompute original train-stage metrics and verify matched validation/test identities."""

import csv
import json
from common import TEAM, OUT, pct, table, write, signature
from models import MANIFEST

ROOT = TEAM / "llm"
SOURCES = ["functiongemma", "qwen3", "qwen3_exp03"]


def read_scores(path):
    with path.open(encoding="utf-8-sig") as f:
        data = list(csv.DictReader(f))
    if not data or len(data) != len({s["id"] for s in data}):
        raise ValueError(f"빈 자료 또는 중복 ID {path}")
    return data


def calculation(values):
    def bit(x):
        if x not in ("True", "False"):
            raise ValueError("기존 채점표 형식 확인 필요")
        return x == "True"

    def n(rs, col):
        return sum(bit(r[col]) for r in rs)

    needs = [r for r in values if bit(r["has_gold"])]
    none = [r for r in values if not bit(r["has_gold"])]
    matched = [r for r in needs if bit(r["name_ok"])]
    return dict(
        n=len(values),
        exact_n=n(values, "exact_ok"),
        exact_pct=pct(n(values, "exact_ok"), len(values)),
        name_pct=pct(n(values, "name_ok"), len(values)),
        format_pct=pct(n(values, "format_ok"), len(values)),
        needed_n=len(needs),
        miss_pct=pct(len(needs) - n(needs, "has_pred"), len(needs)),
        none_n=len(none),
        extra_pct=pct(n(none, "has_pred"), len(none)),
        matched_name_n=len(matched),
        args_given_name_pct=pct(n(matched, "args_ok"), len(matched)),
    )


def main():
    OUT.mkdir(exist_ok=True)
    ids = {}
    for split in ["train", "val", "test"]:
        lines = (ROOT / f"data_hint/{split}.jsonl").read_text().splitlines()
        ids[split] = {json.loads(l)["id"] for l in lines}
        if len(lines) != len(ids[split]) or len(set.union(*ids.values())) != sum(map(len, ids.values())):
            raise ValueError("분할 ID 중복")
    result, detail, cohorts = [], [], {}
    for source in SOURCES:
        for f in sorted((ROOT / "results" / source).glob("*.csv")):
            prefix, stage, split = (
                f.stem.split("_", 2) if f.stem.startswith("pred") else ("server", f.stem[7:-8], "rules41")
            )
            data = read_scores(f)
            gold = {r["id"]: r["gold_call"] for r in data}
            if gold != cohorts.setdefault(split, gold):
                raise ValueError(f"ID 또는 정답 불일치 {f}")
            if split != "rules41" and ids[split] != set(gold):
                raise ValueError(f"평가 대상 누락 {f}")
            info = dict(source=source, stage=stage, split=split)
            result.append(dict(**info, **calculation(data)))
            for group in sorted({row["group"] for row in data}):
                detail.append(
                    dict(**info, group=group, **calculation([r for r in data if r["group"] == group]))
                )
    if not all(cohorts["val"].get(k) == v for k, v in cohorts["rules41"].items()):
        raise ValueError("대표 검증 샘플과 val이 일치하지 않습니다.")
    table(OUT / "archive.csv", result)
    table(OUT / "archive-by-group.csv", detail)
    write(OUT / "splits.json", {k: {"n": len(v), "id_hash": signature(sorted(v))} for k, v in ids.items()})
    print("원본 CSV", len(result), "개, 동일 문항·정답 및 Train/Val/Test ID 분리 확인")


if __name__ == "__main__":
    main()
