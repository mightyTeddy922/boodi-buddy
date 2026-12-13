"""Scoring-only llama.cpp client. No BLE writes, no game DB writes."""

import argparse
from contextlib import contextmanager
import csv
import json
import os
from pathlib import Path
import random
import subprocess
import time

import requests
from protocol import SEED, notebook_cases, notebook_request, schema_ok, dataset
from common import BASE, TEAM, read, write, signature, start, table, telemetry
from models import MANIFEST, digest
from llm.runtime import LLMRuntime, TOOLS, parse_response
from llm.report import build_facts, check_report, report_request


def rows(path):
    return [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s.strip()]


def cases(split, seed=12):
    root = TEAM / "llm/data_hint"
    sets = {s: rows(root / (s + ".jsonl")) for s in ("train", "val", "test")}
    ids = [r["id"] for part in sets.values() for r in part]
    if len(ids) != len(set(ids)):
        raise ValueError("Train/Val/Test ID 중복")
    data = sets["val" if split == "rules41" else split]
    if split == "rules41":
        with (TEAM / "llm/results/qwen3_exp03/server_Q8_0_rules41.csv").open(encoding="utf-8-sig") as f:
            keep = {r["id"] for r in csv.DictReader(f)}
        data = [r for r in data if r["id"] in keep]
        if len(data) != 41:
            raise ValueError("기존 대표 41건과 ID 불일치")
    random.Random(seed).shuffle(data)
    return data


def sample(row):
    situation = json.loads(row["messages"][1]["content"])
    situation.pop("hint", None)
    gold = [c["function"].copy() for c in row["messages"][2].get("tool_calls", [])]
    for call in gold:
        if isinstance(call["arguments"], str):
            call["arguments"] = json.loads(call["arguments"])
    return situation, gold


def make_facts(row, situation, gold, status):
    """Controlled replay. Both models see the same reference action, never a model's prediction."""
    call = gold[0]
    pet = situation["pet"]
    before = {key: pet[key] for key in ("satiety", "sleeping", "happiness", "energy")}
    after = dict(before)
    ok = status == "success"
    wake = ok and pet["sleeping"] and call["name"] == "feed"
    if ok and call["name"] == "feed":
        after.update(satiety=min(100, pet["satiety"] + 20), sleeping=False)
    if ok and call["name"] == "set_sleep":
        after["sleeping"] = call["arguments"]["on"]
    rec = {
        "executed_call": call,
        "predicted_call": gold,
        "expected_rule": row["rule"],
        "execution_results": {"call": "acked" if ok else status, "wake": "acked" if wake else None},
    }
    facts = build_facts(situation, rec, before, after, status)
    if not ok:
        # A negative ACK and an absent ACK are different. An unknown state is never asserted.
        facts["ack_received"] = status == "failed"
        facts["reason"] = "기기 실행 실패" if status == "failed" else "기기 응답 미확인"
        if status == "unknown":
            for key in list(facts):
                if key.endswith("_after") or key == "satiety_gain":
                    facts[key] = None
    return facts


def match(pred, target):
    return json.dumps(pred, sort_keys=True) == json.dumps(target, sort_keys=True)


def score(calls, gold, err):
    valid = (
        not err
        and len(calls) <= 1
        and all(isinstance(x.get("name"), str) and isinstance(x.get("arguments"), dict) for x in calls)
    )
    name = valid and [x["name"] for x in calls] == [x["name"] for x in gold]
    return dict(
        exact=valid and match(calls, gold),
        name_ok=name,
        format_ok=valid,
        needs_call=bool(gold),
        miss=bool(gold and not calls),
        extra=bool(not gold and calls),
        args_ok=bool(gold and name and match(calls, gold)),
    )


def query(session, url, body):
    t0 = time.perf_counter()
    d = {}
    try:
        resp = session.post(url + "/v1/chat/completions", json=body, timeout=(5, 60))
        resp.raise_for_status()
        d = resp.json()
        if not isinstance(d, dict):
            raise ValueError
        calls, text, error = parse_response(d)
        if not calls and not text and body.get("tool_choice") == "none":
            error = error or "empty"
    except (requests.RequestException, ValueError, TypeError, AttributeError, KeyError) as e:
        d = {}
        calls, text, error = [], "", type(e).__name__
    timings = d.get("timings") or {}
    choice = (d.get("choices") or [{}])[0] if isinstance(d.get("choices"), list) else {}
    msg = choice.get("message") if isinstance(choice, dict) else None
    raw = (msg.get("content") or "") if isinstance(msg, dict) else ""
    tag_error = (
        isinstance(msg, dict)
        and not msg.get("tool_calls")
        and any(t in raw for t in ("<tool_call>", "<start_function_call>"))
    )
    return (
        calls,
        text,
        error,
        dict(
            tag_error=tag_error,
            ms=round((time.perf_counter() - t0) * 1000, 3),
            prompt_ms=timings.get("prompt_ms"),
            decode_ms=timings.get("predicted_ms"),
            tokens_s=timings.get("predicted_per_second"),
            tokens=timings.get("predicted_n"),
            prompt_tokens=timings.get("prompt_n"),
            cache_tokens=timings.get("cache_n"),
        ),
    )


def experiments(data, rt, args):
    for row in data:
        situation, gold = sample(row)
        if getattr(args, "protocol", "runtime") == "notebook":
            yield "function", row, notebook_request(row), json.loads(
                row["messages"][1]["content"]
            ), gold, None
            continue
        first, sent, issues = rt.build_request(situation)
        if issues:
            raise ValueError(f"입력 규격 오류 {row['id']} {issues}")
        if args.task in ("both", "function"):
            yield "function", row, first, sent, gold, None
        if args.task == "function" or not gold or gold[0]["name"] == "get_status":
            continue
        for outcome in ("success", "failed", "unknown") if args.stress else ("success",):
            facts = make_facts(row, situation, gold, outcome)
            body = report_request(facts, gold[0], first["messages"], TOOLS, 96)
            if outcome != "success":
                fact_payload = dict(
                    facts,
                    report_rule="성공했다고 말하지 마라. 실패와 응답 미확인을 구분해 캐릭터 말투로 보고하라.",
                )
                body["messages"][-1]["content"] = json.dumps(fact_payload, ensure_ascii=False)
            yield "report", row, body, sent, gold, facts


def one(job, session, rt, protocol="runtime"):
    task, row, body, sent, gold, facts = job
    calls, text, err, timing = query(session, rt.url, body)
    rec = dict(
        id=row["id"],
        rule=row["rule"],
        event=sent["event"],
        task=task,
        character=sent["pet"]["character"],
        input_hash=signature(body),
        gold=gold,
        pred=calls,
        text=text,
        error=err,
        **timing,
    )
    if task == "function":
        rec["text_presence_ok"] = not err and bool(text) == bool(row["messages"][2].get("content"))
        checked = rt.guard.check(sent, calls, text, llm_error=err, latency_ms=round(timing["ms"]))
        rec.update(score(calls, gold, err))
        if protocol == "notebook":
            valid = (
                err in (None, "truncated")
                and not timing["tag_error"]
                and len(calls) <= 1
                and all(schema_ok(c, row["tools"]) for c in calls)
            )
            rec.update(notebook_exact=bool(valid and calls == gold), notebook_format=bool(valid))
            if not valid:
                rec.update(exact=False, format_ok=False)
        executed = checked.get("executed_call")
        rec.update(
            guard_ok=match([executed] if executed else [], gold) and not checked.get("llm_failed"),
            changed=not match([executed] if executed else [], calls),
            validation=checked["validation_status"],
        )
    else:
        problems = ([err] if err else []) + (["tool_call_in_report"] if calls else [])
        if facts["execution_status"] == "success":
            problems += check_report(text, facts)
        rec.update(
            outcome=facts["execution_status"],
            facts=facts,
            problems=problems,
            pass_auto=not problems if facts["execution_status"] == "success" else None,
            re_call=bool(calls) or "<tool_call>" in text,
        )
    return rec


@contextmanager
def server(args, directory):
    """Own only a process we launch on a dedicated port. Never stop the game server."""
    if args.live:
        yield "http://127.0.0.1:8081"
        return
    binary = Path(os.getenv("LLAMA_SERVER", Path.home() / "llama.cpp-b13209/build/bin/llama-server"))
    url = "http://127.0.0.1:18081"
    import socket

    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 18081)) == 0:
            raise RuntimeError("분석 전용 포트 18081이 사용 중입니다.")
    command = [
        str(binary),
        "-m",
        str(args.file.resolve()),
        "--alias",
        args.label,
        "--host",
        "127.0.0.1",
        "--port",
        "18081",
        "--jinja",
        "-c",
        "4096",
        "-ngl",
        "99",
        "--parallel",
        "1",
        "--chat-template-kwargs",
        '{"enable_thinking":false}',
    ]
    if args.protocol == "notebook":
        command.extend(["-t", "2"])
        if "functiongemma" in args.file.name.lower():
            idx = command.index("--chat-template-kwargs")
            del command[idx : idx + 2]
    with (directory / "server.log").open("w") as f:
        proc = subprocess.Popen(command, stdout=f, stderr=f)
        try:
            for _ in range(180):
                if proc.poll() is not None:
                    raise RuntimeError("모델 로드 실패. server.log 확인")
                try:
                    if requests.get(url + "/health", timeout=1).ok:
                        break
                except requests.RequestException:
                    pass
                time.sleep(1)
            else:
                raise TimeoutError("모델 서버 기동 시간 초과")
            yield url
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def run(a):
    if a.protocol == "notebook" and (a.task != "function" or a.prompt or a.live or a.stress):
        raise ValueError("원본 노트북 방식은 --file 과 --task function 만 지원합니다.")
    data = notebook_cases(a.profile, a.split) if a.protocol == "notebook" else cases(a.split)
    if a.train2:
        source = rows(a.train2)
        ids = {r.get("source_id") or r.get("id") for r in source}
        if (
            not source
            or None in ids
            or not ids <= {r["id"] for r in rows(TEAM / "llm/data_hint/train.jsonl")}
        ):
            raise ValueError("추가 학습 사례의 원본 ID가 기존 train에 속하는지 확인하세요.")
    if a.limit:
        data = data[: a.limit]
    d = start("llm", a.label)
    with server(a, d) as url, requests.Session() as session:
        props = session.get(url + "/props", timeout=6).json()
        path = Path(props["model_path"]).resolve()
        if not path.is_file() or (a.file and path != a.file.resolve()):
            raise ValueError("실제 서버 모델 경로 불일치")
        sha = digest(path)
        model = next((m for m in MANIFEST if m["sha256"] == sha), None)
        if model and (a.stage != "ft1" or a.profile != model["profile"]):
            raise ValueError("Drive 1차 모델은 ft1 단계와 원래 프롬프트로 평가하세요.")
        if a.live and a.stage != "ft1":
            raise ValueError("게임 서버 점검은 ft1 모드만 지원합니다.")
        rt = LLMRuntime(version=a.profile, url=url, model_id=props["model_alias"], guard_mode="validate")
        rt.ensure_server()
        if a.prompt:
            rt.system_prompt = a.prompt.read_text().strip()
        jobs = list(experiments(data, rt, a))
        if not jobs:
            raise ValueError("평가 항목이 없습니다. limit을 늘리세요.")
        meta = {
            "label": a.label,
            "protocol": a.protocol,
            "seed": SEED,
            "stage": a.stage,
            "profile": a.profile,
            "split": a.split,
            "task": a.task,
            "source": "shared" if a.live else "dedicated",
            "stress": a.stress,
            "model": path.name,
            "sha256": sha,
            "drive_match": bool(model),
            "size_mib": path.stat().st_size / 2**20,
            "server": props.get("build_info"),
            "warmup": a.warmup,
            "repeats": a.repeat,
            "case_count": len(data),
            "full": len(data) == len(cases(a.split)),
            "prompt_hash": signature(jobs[0][2]["messages"][0]["content"]),
            "train2_id_check": bool(a.train2),
            "train2_sha256": digest(a.train2) if a.train2 else None,
        }
        write(d / "config.json", meta)
        for i in range(a.warmup):
            # Warm up on train, keeping the evaluation samples out of the warm-up set.
            if i == 0:
                warm = dataset(a.profile, "train")
            row = warm[i % len(warm)]
            query(
                session,
                url,
                notebook_request(row) if a.protocol == "notebook" else rt.build_request(sample(row)[0])[0],
            )
        review = []
        with (d / "rows.jsonl").open("w") as f, telemetry(d):
            for rep in range(a.repeat):
                for i, job in enumerate(jobs, 1):
                    result = one(job, session, rt, a.protocol)
                    result["repeat"] = rep + 1
                    f.write(json.dumps(result, ensure_ascii=False) + "\n")
                    f.flush()
                    if result["task"] == "report":
                        review.append(
                            dict(
                                id=result["id"],
                                repeat=rep + 1,
                                outcome=result["outcome"],
                                facts=json.dumps(result["facts"], ensure_ascii=False),
                                text=result["text"],
                                action_ok="",
                                reason_ok="",
                                tone_ok="",
                                false_success="",
                                notes="",
                            )
                        )
                    if i % 20 == 0 or i == len(jobs):
                        print(f"{a.label} {rep+1}/{a.repeat} {i}/{len(jobs)}", flush=True)
        if review:
            write(d / "review.json", review)
        write(d / "complete.json", {"requests": len(jobs) * a.repeat})
    return d


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--label", required=True)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--live", action="store_true")
    source.add_argument("--file", type=Path)
    p.add_argument("--stage", choices=["base", "ft1", "ft2"], default="ft1")
    p.add_argument("--profile", choices=["exp01", "exp03"], default="exp03")
    p.add_argument("--protocol", choices=["runtime", "notebook"], default="runtime")
    p.add_argument("--prompt", type=Path)
    p.add_argument("--split", choices=["rules41", "val", "test"], default="rules41")
    p.add_argument("--task", choices=["function", "report", "both"], default="both")
    p.add_argument("--limit", type=int)
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--warmup", type=int, default=2)
    p.add_argument("--train2", type=Path)
    p.add_argument("--stress", action="store_true")
    a = p.parse_args()
    if a.repeat < 1 or a.warmup < 0 or (a.limit is not None and a.limit < 1):
        p.error("반복, 제한, 워밍업 수를 확인하세요.")
    run(a)
