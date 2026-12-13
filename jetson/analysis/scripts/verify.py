"""Check the frozen split against training configs, executed notebooks and generated files."""

import argparse
import csv
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from common import BASE, OUT, table, write, read, signature
from models import digest
from protocol import SEED, LLM, dataset, notebook_cases

FILES = {
    "functiongemma": ("functiongemma", "1fHXCHaqZ7PKZ8gK5mxpJzSjRYmhkH1WA"),
    "qwen3": ("qwen3", "1BbbE0UyG_hB4PhZQ3BahGTWGFtyJB7XL"),
    "qwen3_exp03": ("qwen3_hint", "1122NiotqJGNOQHUCkfFfulnoHaPyLkNW"),
}


def require(test, label):
    if not test:
        raise ValueError(label)


def snapshot():
    result = {}
    for name, (suffix, drive_id) in FILES.items():
        path = BASE / "reference" / f"boodi_finetune_{suffix}.ipynb"
        cells = [c for c in read(path)["cells"] if c["cell_type"] == "code"]
        code = "\n".join("".join(c["source"]) for c in cells)
        cfg = read(LLM / "results" / name / "config.json")
        for line in (
            "SEED = 12",
            "set_seed(SEED)",
            "seed=SEED, data_seed=SEED",
            "MAX_NEW_TOKENS = 128",
            "SERVER_CTX = 4096",
            "_rng = random.Random(SEED)",
            'RULE_SAMPLE = [_rng.choice(sorted(_by_rule[k], key=lambda r: r["id"])) for k in sorted(_by_rule)]',
            "do_sample=False",
            '"temperature": 0',
        ):
            require(line in code, f"노트북 설정 변경 {name} {line}")
        require(all(h in code for h in cfg["data"].values()), "노트북 분할 해시 불일치")
        test = next(c for c in cells if "RUN_TEST =" in "".join(c["source"]))
        output = "\n".join(
            "".join(o.get("text", [])) for o in test.get("outputs", []) if o["output_type"] == "stream"
        )
        metrics = {}
        for line in output.splitlines():
            m = re.fullmatch(r"(.+?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)", line.strip())
            if m and (m[1] == "n" or "가" <= m[1][0] <= "힣") and not re.search(r"\d", m[1]):
                metrics[m[1]] = [float(m[2]), float(m[3])]
        result[name] = dict(
            url="https://drive.google.com/file/d/" + drive_id + "/view",
            notebook_sha256=digest(path),
            seed=SEED,
            data=cfg["data"],
            test_cell=test.get("execution_count"),
            test=metrics,
        )
    write(BASE / "notebooks.json", result)


def main():
    OUT.mkdir(exist_ok=True)
    sources = read(BASE / "notebooks.json")
    checks = []
    tests = []
    for name in FILES:
        cfg = read(LLM / "results" / name / "config.json")
        require(sources[name]["seed"] == cfg["seed"] == SEED and sources[name]["data"] == cfg["data"], name)
        raw = sources[name]["test"]
        if not raw:
            continue
        for i, stage in enumerate(["before", "after"]):
            n = int(raw["n"][i])
            score = raw["함수 호출 완전 일치율"][i]
            require(n == 240 and abs(round(n * score) - score * n) < 0.001, "테스트 건수 확인 필요")
            tests.append(
                dict(
                    source=name,
                    stage=stage,
                    n=n,
                    exact_n_inferred=round(n * score),
                    **{k: round(v[i] * 100, 3) for k, v in raw.items() if k != "n"},
                )
            )
    table(OUT / "colab-test.csv", tests)
    where = {}
    all_ids = set()
    with TemporaryDirectory() as tmp:
        t = Path(tmp)
        subprocess.run(
            [
                sys.executable,
                "-B",
                str(LLM / "data_gen/split.py"),
                str(LLM / "data/dataset.jsonl"),
                "--seed",
                str(SEED),
                "--outdir",
                str(t),
            ],
            check=True,
        )
        for split in ("train", "val", "test"):
            a, b = (dataset(x, split) for x in ("exp01", "exp03"))
            require(
                digest(t / (split + ".jsonl")) == digest(LLM / f"data/{split}.jsonl"),
                "분할 재현 실패 " + split,
            )
            for x, y in zip(a, b, strict=True):
                require(
                    x["id"] not in all_ids and where.setdefault(x["group"], split) == split, "그룹/ID 누수"
                )
                all_ids.add(x["id"])
                xx = json.loads(x["messages"][1]["content"])
                yy = json.loads(y["messages"][1]["content"])
                yy.pop("hint")
                require(
                    xx == yy
                    and x["messages"][2] == y["messages"][2]
                    and all(x[k] == y[k] for k in ["id", "rule", "group", "tools"]),
                    "힌트 외 데이터 변경",
                )
            checks.append(
                dict(
                    split=split,
                    n=len(a),
                    groups=len({x["group"] for x in a}),
                    rules=len({x["rule"] for x in a}),
                    seed=SEED,
                    base_sha=digest(t / (split + ".jsonl")),
                    hint_sha=digest(LLM / f"data_hint/{split}.jsonl"),
                    order=signature([r["id"] for r in a]),
                )
            )
    for folder, s in [("functiongemma", "exp01"), ("qwen3", "exp01"), ("qwen3_exp03", "exp03")]:
        expected = notebook_cases(s, "rules41")
        for q in ["Q4_K_M", "Q8_0"]:
            with (LLM / f"results/{folder}/server_{q}_rules41.csv").open(encoding="utf-8-sig") as f:
                require(
                    [r["id"] for r in csv.DictReader(f)] == [r["id"] for r in expected], "표본 순서 오류"
                )
    table(
        OUT / "rules41.csv", [dict(order=i, id=r["id"], rule=r["rule"]) for i, r in enumerate(expected, 1)]
    )
    table(OUT / "split-check.csv", checks)
    print("원본 재분할, 힌트 전후 정답, 학습 해시, 6개 CSV의 41문항 순서 일치")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--extract", action="store_true", help="로컬 원본 ipynb 출력에서 요약 갱신")
    if p.parse_args().extract:
        snapshot()
    main()
