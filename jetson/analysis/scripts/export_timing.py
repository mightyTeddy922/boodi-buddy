"""공개 시험 문항의 해시와 시간을 대조하고 수치 자료만 내보낸다."""
import argparse
import csv
import json
from pathlib import Path

from common import BASE, read, table


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("test", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    with (BASE / "exp04-test.csv").open(encoding="utf-8-sig") as f:
        expected, = csv.DictReader(f)
    meta = read(args.test / "model.json")
    if any(str(meta[k]) != expected[k] for k in ("sha256", "split", "seed", "label")):
        raise ValueError("different experiment")
    with (BASE / "exp04-test-cases.csv").open(encoding="utf-8-sig") as f:
        cases = list(csv.DictReader(f))
    by_id = {c["id"]: c for c in cases}
    if len(by_id) != len(cases):
        raise ValueError("duplicate case ID")
    data = []
    fields = ("ms", "tokens", "prompt_tokens", "cache_tokens", "prompt_ms", "decode_ms", "tokens_s")
    with (args.test / "rows.jsonl").open() as f:
        for record in map(json.loads, f):
            case = by_id.pop(record["id"])
            if any(record[k] != case[k] for k in ("id", "outcome", "input_hash")) or record["ms"] != float(case["ms"]):
                raise ValueError("test case mismatch")
            data.append(dict(id=case["id"], outcome=case["outcome"], **{k: float(record[k]) for k in fields}))
    if by_id:
        raise ValueError("missing test cases")
    table(args.output, data)


if __name__ == "__main__":
    main()
