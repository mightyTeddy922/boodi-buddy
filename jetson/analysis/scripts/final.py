"""Run only after the second training pass. Compare the selected first model and its successor."""

import argparse
from pathlib import Path
from types import SimpleNamespace
from common import BASE, read
from models import digest, MANIFEST, valid
from evaluate import run, rows
from protocol import dataset
from verify import main as verify
from compare import main as compare, paired


def check_training(path):
    items = rows(path)
    ids = {r.get("source_id") or r.get("id") for r in items}
    train = {r["id"] for r in dataset("exp03", "train")}
    if not items or not ids.issubset(train):
        raise ValueError("추가 학습용 원본 ID를 train에서 찾을 수 없습니다. source_id를 확인하세요.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--ft2", type=Path, required=True, help="exp03 기반 추가 학습 이후 병합·변환한 Q8_0 GGUF"
    )
    p.add_argument("--train2", type=Path, required=True, help="추가 학습 원본 ID가 있는 JSONL")
    p.add_argument("--split", choices=["rules41", "val", "test"], default="rules41")
    p.add_argument("--base", type=Path, help="선택 사항. 같은 Qwen3-0.6B 원본 Q8_0")
    p.add_argument("--repeat", type=int, default=1)
    args = p.parse_args()
    verify()
    check_training(args.train2)
    info = next(m for m in MANIFEST if m["name"] == "qwen3_0.6b_exp03-Q8_0.gguf")
    first = BASE / "models" / info["name"]
    if not valid(first, info) or args.repeat < 1:
        p.error("exp03 Q8 원본 또는 반복 수 확인 필요")
    sources = {"ft1": first, "ft2": args.ft2}
    if args.base:
        sources["base"] = args.base
    hashes = {e["sha256"] for e in MANIFEST}
    for stage, path in sources.items():
        if stage == "ft1":
            continue
        with path.open("rb") as f:
            if f.read(4) != b"GGUF":
                p.error("GGUF가 필요합니다.")
        sha = digest(path)
        if sha in hashes:
            p.error("단계별로 서로 다른 모델이 필요합니다.")
        hashes.add(sha)
    for task in ("function", "report"):
        runs = {}
        for stage, path in sources.items():
            if task == "report" and stage == "base":
                continue
            settings = SimpleNamespace(
                file=path,
                profile="exp03",
                label=f"{stage}-{task}",
                split=args.split,
                task=task,
                stage=stage,
                protocol="notebook" if task == "function" else "runtime",
                train2=args.train2 if stage == "ft2" else None,
                repeat=args.repeat,
                stress=task == "report",
                live=False,
                warmup=2,
                prompt=None,
                limit=None,
            )
            runs[stage] = run(settings)
        compare()
        paired(runs["ft1"], runs["ft2"])
        if "base" in runs:
            paired(runs["base"], runs["ft1"])
            paired(runs["base"], runs["ft2"])


if __name__ == "__main__":
    main()
