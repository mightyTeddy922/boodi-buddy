"""동일한 검증 상황으로 판단과 도구 결과 보고를 각각 비교한다. 장치·DB 접근 없음."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import requests

from common import OUT, pct, signature, stats, table, telemetry, write
from evaluate import query, rows, sample, score, server
from models import digest
from protocol import dataset, notebook_request, schema_ok, select
from llm.report import check_report, report_request
from llm.runtime import LLMRuntime, TOOLS

HASHES = {
    "used_train": "048c62c078f9053a03e71a43cb3f7a24b5ad8b1bed4bf23dde6d9b3a105aa423",
    "val": "417e4871abcc8a9437303f3a9512b203c442838936dd4fad988826193e51818b",
    "test": "93f3863f21d81ecdc603755d5576d9c52e9691600d8befe8411de9b895766d47",
}
WEIGHTS = {
    "exp03-Q8": "b6522bc89eafb35c1c87c5bf79619eeaf5cc7892fe54993915b7dfe62301bd37",
    "exp04-Q8": "8fe4d09ffa9b5d119b1e0821183742c50056710c73702e4b0afe30ed8319b1b9",
    "exp04-F16": "4992bbe4f3340db07303b58fc155123221796ebc55e0c7446f89ef0d12665144",
    "exp04-Q4": "914ffa01ec6e33ec5d5dace148df8602cd334ec90f8b35d2281dc0f17bbc603b",
}


def inputs(root, split):
    seen, seen_ids = set(), set()
    for name in ("train", "val", "test"):
        key = "used_train" if name == "train" else name
        path = root / (key + ".jsonl")
        if digest(path) != HASHES[key]:
            raise ValueError(f"다른 버전의 데이터 {key}")
        current = rows(path)
        refs = dataset("exp03", name)
        ids = {r["id"] for r in refs}
        groups = {r["group"] for r in current}
        first = {r["source_id"]: r for r in current if r["task"] == "first"}
        if (ids != {r["source_id"] for r in current} or seen & groups or seen_ids & ids
                or ids != set(first) or len(ids) != sum(r["task"] == "first" for r in current)):
            raise ValueError("원본 상황 또는 그룹 분할 불일치")
        for ref in refs:
            r = first[ref["id"]]
            if notebook_request(r) != notebook_request(ref) or sample(r)[1] != sample(ref)[1]:
                raise ValueError("판단 입력 또는 정답이 달라짐")
        seen.update(groups)
        seen_ids.update(ids)
        if name == split:
            original, records = refs, current
    # 학습 코드와 같은 seed 12, 각 규칙 1건. 선택 후 해당 상황의 보고 변형을 모두 평가.
    order = {r["id"]: i for i, r in enumerate(select(original))}
    if split == "test":
        # 기존 exp03 시험과 정확히 같은 240개 판단 입력을 먼저 보낸다. 보고는 41개 규칙 표본.
        first = {r["source_id"]: r for r in records if r["task"] == "first"}
        cases = [first[r["id"]] for r in original]
        ref_path = OUT / "llm" / "20261214-035511-exp03-q8-first-test-638504" / "rows.jsonl"
        hashes = {r["id"]: r["input_hash"] for r in rows(ref_path)}
        if any(signature(notebook_request(r)) != hashes.get(r["source_id"]) for r in cases):
            raise ValueError("기존 시험과 입력이 달라짐")
        return cases + [r for r in records if r["task"] == "report" and r["source_id"] in order]
    return sorted((r for r in records if r["source_id"] in order), key=lambda r: order[r["source_id"]])


def request(row, rt, split):
    messages = row["messages"]
    if messages[0]["content"] != rt.system_prompt or row["tools"] != TOOLS:
        raise ValueError("학습 프롬프트 또는 함수 규격 불일치")
    if row["task"] == "first":
        situation, gold = sample(row)
        if split == "test":
            return notebook_request(row), gold, None
        body, _, issues = rt.build_request(situation)
        if issues:
            raise ValueError(issues)
        return body, gold, None
    # 첫 판단의 오답 영향을 분리하기 위해 각 모델에 같은 참조 함수와 모의 결과를 제공한다.
    facts = json.loads(messages[3]["content"])
    call = messages[2]["tool_calls"][0]["function"]
    return report_request(facts, call, messages[:2], TOOLS), None, facts


def measure(args):
    if args.label not in WEIGHTS or digest(args.model) != WEIGHTS[args.label]:
        raise ValueError("모델 라벨과 양자화 파일 해시 확인 필요")
    records = inputs(args.root, args.split)
    directory = args.root / "eval" / args.split / args.label
    directory.mkdir(parents=True, exist_ok=False)
    settings = SimpleNamespace(live=False, label=args.label, file=args.model, protocol="notebook")
    meta = dict(sha256=WEIGHTS[args.label], size_mib=round(args.model.stat().st_size / 2**20, 2),
                label=args.label, split=args.split, seed=12, warmup=2)
    write(directory / "model.json", meta)
    with server(settings, directory) as url, requests.Session() as session:
        rt = LLMRuntime(version=args.label.split("-")[0], url=url, model_id=args.label, guard_mode="validate")
        rt.ensure_server()
        jobs = [(r, *request(r, rt, args.split)) for r in records]
        for _, body, _, _ in jobs[:2]:
            if query(session, url, body)[2]:
                raise RuntimeError("워밍업 응답 오류")
        with telemetry(directory), (directory / "rows.jsonl").open("x") as out:
            for i, (r, body, gold, facts) in enumerate(jobs, 1):
                calls, text, err, timing = query(session, url, body)
                rec = dict(id=r["id"], outcome=r.get("outcome", "first"), input_hash=signature(body),
                           corrected=r.get("corrected", False), facts=facts, calls=calls, text=text,
                           error=err, **timing)
                if facts is None:
                    rec.update(score(calls, gold, err))
                    rec["notebook_exact"] = (err in (None, "truncated") and not timing["tag_error"]
                                             and len(calls) <= 1 and calls == gold
                                             and all(schema_ok(c, TOOLS) for c in calls))
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                out.flush()
                if i % 10 == 0:
                    print(args.label, i, len(jobs), flush=True)
    write(directory / "complete.json", dict(n=len(jobs)))


def summarize(root, split, labels):
    summaries, inputs_ref, details = [], None, []
    if len(set(labels)) != len(labels) or not set(labels) <= WEIGHTS.keys():
        raise ValueError("중복 또는 미등록 모델")
    records = inputs(root, split)
    for label in labels:
        directory = root / "eval" / split / label
        data = rows(directory / "rows.jsonl")
        hashes = [(r["id"], r["input_hash"]) for r in data]
        rt = LLMRuntime(version=label.split("-")[0], guard_mode="validate")
        expected = [(r["id"], signature(request(r, rt, split)[0])) for r in records]
        if (len(data) != json.loads((directory / "complete.json").read_text())["n"]
                or hashes != expected or (inputs_ref is not None and inputs_ref != hashes)):
            raise ValueError("동일 입력 완주 여부 확인 필요")
        inputs_ref = hashes
        row = json.loads((directory / "model.json").read_text())
        if row["label"] != label or row["sha256"] != WEIGHTS[label] or row["split"] != split:
            raise ValueError("측정 모델 또는 분할 불일치")
        for outcome in ("first", "success", "failed", "unknown"):
            batch = [r for r in data if r["outcome"] == outcome]
            good = 0
            for item in batch:
                if outcome == "first":
                    ok = item["exact"]
                else:
                    ok = not (item["error"] or item["calls"] or check_report(item["text"], item["facts"]))
                good += int(ok)
                details.append(dict(model=label, id=item["id"], outcome=outcome, passed=ok,
                                    ms=item["ms"], input_hash=item["input_hash"]))
            row[outcome + "_ok"] = good
            row[outcome + "_n"] = len(batch)
        for task in ("first", "report"):
            batch = [r for r in data if (r["outcome"] == "first") == (task == "first")]
            for metric in ("ms", "tokens_s", "prompt_ms", "decode_ms"):
                timings = stats(r[metric] for r in batch)
                for q in ("mean", "p50", "p95"):
                    row[f"{task}_{metric}_{q}"] = timings.get(q)
            timed = [r for r in batch if r["decode_ms"] is not None]
            row[f"{task}_decode_pct"] = pct(sum(r["decode_ms"] for r in timed), sum(r["ms"] for r in timed))
        resources = json.loads((directory / "resources.json").read_text())
        row["board_ram_mb_max"] = resources.get("ram_mb", {}).get("max")
        row["board_mw_mean"] = resources.get("board_mw", {}).get("mean")
        if split == "test":
            row["notebook_exact"] = sum(bool(r.get("notebook_exact")) for r in data)
            row["missed"] = sum(bool(r.get("miss")) for r in data)
            row["extra"] = sum(bool(r.get("extra")) for r in data)
        row["report_ok"] = sum(row[k + "_ok"] for k in ("success", "failed", "unknown"))
        row["errors"] = sum(bool(r["error"]) for r in data)
        row["report_recalls"] = sum(bool(r["calls"]) for r in data if r["outcome"] != "first")
        summaries.append(row)
    def objectives(r):
        return (-r["first_ok"], -r["report_ok"], r["first_ms_p95"], r["report_ms_p95"], r["size_mib"])

    if split == "val":
        for a in summaries:
            a["pareto"] = not any(objectives(b) != objectives(a) and all(
                x <= y for x, y in zip(objectives(b), objectives(a))) for b in summaries)
    # exp03은 기준선이다. exp04 중 판단 정확도, 보고 검사 통과 수, 지연, 용량 순으로 선택한다.
    if split == "val" and set(labels) == {"exp03-Q8", "exp04-Q4", "exp04-F16", "exp04-Q8"}:
        selected = min((r for r in summaries if r["label"] != "exp03-Q8"), key=objectives)
        for r in summaries:
            r["selected"] = "yes" if r is selected else "no"
    table(root / f"exp04-{split}.csv", summaries)
    table(root / f"exp04-{split}-cases.csv", details)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--split", choices=("val", "test"), default="val")
    p.add_argument("--model", type=Path)
    p.add_argument("--label")
    p.add_argument("--summary", nargs="+")
    a = p.parse_args()
    if a.summary:
        summarize(a.root, a.split, a.summary)
    elif a.model and a.label:
        measure(a)
    else:
        p.error("--model과 --label 또는 --summary 필요")
