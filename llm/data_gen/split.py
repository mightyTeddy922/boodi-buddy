"""Train 70 / Validation 15 / Test 15 분할 (기획안 4.2).

같은 group(성격 쌍, 같은 사용자 문장)은 반드시 같은 쪽에 넣고, 규칙마다 비율을 맞춘다.

사용법:
    python split.py ../data/dataset.jsonl --outdir ../data
    → train.jsonl / val.jsonl / test.jsonl
"""
import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

RATIOS = {"train": 0.70, "val": 0.15, "test": 0.15}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--seed", type=int, default=12)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    recs = [json.loads(l) for l in open(a.path, encoding="utf-8") if l.strip()]

    # 그룹을 카테고리별로 모은다 (그룹의 카테고리는 첫 레코드 기준)
    groups = defaultdict(list)
    for r in recs:
        groups[r["group"]].append(r)
    by_cat = defaultdict(list)
    for g, items in groups.items():
        by_cat[items[0]["rule"]].append(g)  # 규칙별로 비율을 맞춘다

    out = {k: [] for k in RATIOS}
    for cat, gs in by_cat.items():
        rng.shuffle(gs)
        total = sum(len(groups[g]) for g in gs)
        filled = {k: 0 for k in RATIOS}
        for g in gs:
            # 목표 대비 가장 덜 찬 쪽에 넣는다
            k = min(RATIOS, key=lambda s: filled[s] / (RATIOS[s] * total))
            out[k].extend(groups[g])
            filled[k] += len(groups[g])

    Path(a.outdir).mkdir(parents=True, exist_ok=True)
    for k, items in out.items():
        with open(Path(a.outdir) / f"{k}.jsonl", "w", encoding="utf-8") as f:
            for r in items:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"{k}: {len(items)}건")
    # 그룹이 두 쪽에 걸치지 않았는지 확인
    where = {}
    for k, items in out.items():
        for r in items:
            assert where.setdefault(r["group"], k) == k, f"그룹 {r['group']}가 여러 쪽에 걸침"
    print("그룹 겹침 없음 확인")


if __name__ == "__main__":
    main()
