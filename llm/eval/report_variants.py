"""2회차 보고 방식 비교 실험 (R0·R1·R2·R4 + 방법 B 기준선). 통합 코드를 바꾸지 않는 독립 스크립트.

학습 데이터·모델·Guard·웹 명령·중복 실행 방지 로직은 그대로 두고 불러다 쓰기만 한다.
Jetson에서 exp03 llama-server가 켜져 있을 때 실행한다 (GPU 서버 필요, 실물 Nano 불필요).

    cd ~/boodi-buddy
    python3 llm/eval/report_variants.py --url "http://$AI_HOST_IP:8081"            # R4,R2,R0,R1 전체
    python3 llm/eval/report_variants.py --url "http://$AI_HOST_IP:8081" --variants R4,R2 --n 30

흐름 (13주차 Function Calling I: LLM 2회 호출, 결과는 role: tool)
  1회차  실제 런타임과 같은 LLMRuntime.ask(상황 JSON) → Guard → 실행할 함수와 1회차 캐릭터 대사
  실행    가짜 실행 결과. 성공(ACK 성공, 게임 규칙으로 계산한 확정 상태)과 실패(ACK 실패 또는 응답 유실)
  2회차  변형마다 메시지를 바꿔 보고를 받는다. 모든 변형이 같은 사례·같은 1회차 결과를 공유한다.

변형 (모두 temperature 0, 생각 모드 끔)
  R0  학습 시스템 프롬프트 + tools 유지 + assistant(tool_calls) + tool(수치 포함 결과)   ← 이미 시험한 기존 방식
  R1  보고 전용 시스템 프롬프트 + tools 유지(tool_choice none) + assistant(tool_calls) + tool(결과)
  R2  보고 전용 시스템 프롬프트 + tools 제거 + assistant(tool_calls) + tool(결과)
  R4  대사 수정 시스템 프롬프트 + tools 제거 + user(원래 게임 상황) + assistant(1회차 대사 + tool_calls)
      + tool(실제 결과): 1회차 대사의 성격·말투를 유지하고 실행 결과에 맞게만 고치게 한다
  R4t (선택) R4 + tools 유지(tool_choice none). --variants에 넣을 때만 실행
  B   기준선(LLM 호출 없음): 성공이면 1회차 대사, 실패면 시스템 문구. 방법 B의 실제 출력이다.
R1·R2·R4는 같은 tool 결과(숫자 없음)를 받는다. 정확한 상태 수치는 모든 변형에서 Python이 붙인다
(예: "(포만감 30→50)"). 그래서 R2와 R4의 차이는 '1회차 대사와 수정 지시를 주었는가'뿐이다.

측정: 함수 재호출률, 빈 답, 한국어 사용, 캐릭터 어미 유지, 실행 결과와 대사 일치(성공: Guard의 text_problems,
실패: 성공으로 말하는지), 실패 인정, 정상 보고율, 1회차 대사와의 유사도, 2회차 응답 시간.
대사 품질은 자동 지표로 다 볼 수 없으므로 review.csv에 1회차 대사와 변형별 최종 문장을 나란히 남긴다.

결과: <out>/rows.jsonl(원문 전체), <out>/summary.md, <out>/review.csv(사람 평가용, Excel에서 열림)
"""
import argparse
import csv
import json
import os
import random
import re
import sys
import time
from collections import defaultdict
from difflib import SequenceMatcher

HERE = os.path.dirname(os.path.abspath(__file__))
LLM = os.path.dirname(HERE)
sys.path.insert(0, LLM)
from guard import ANY_TAIL, EAT_WORDS, FOOD_KO, Guard  # noqa: E402
from runtime import TOOLS, LLMRuntime, parse_response  # noqa: E402

TAIL_WORD = {"boogi": "부기", "nyangi": "냥", "sangjji": "찌"}
EMOTION_KO = {"happy": "기쁨", "play": "놀이", "refuse": "거절", "hungry": "배고픔", "idle": "기본"}
TONE = ("말투: boogi(상상부기)는 순하게 '부기', nyangi(한성냥이)는 까칠하게 '냥', "
        "sangjji(상찌)는 활발하게 '찌'로 끝낸다.")

REPORT_SYSTEM = (
    "너는 한성대 마스코트 다마고치 '부디버디'의 캐릭터다. 방금 요청한 함수가 기기에서 실행되었고, "
    "그 실제 결과가 tool 메시지로 왔다. 결과에 맞게 무엇을 했는지와 이유를 캐릭터 말투로 한국어 1~2문장으로 보고한다.\n"
    "- 함수를 다시 호출하지 않는다. 새 행동을 정하지 않는다.\n"
    "- 결과에 없는 사실이나 숫자를 말하지 않는다. 정확한 수치는 프로그램이 붙인다.\n"
    "- execution_status가 success가 아니면 그 행동을 했다고 말하지 않고, 하지 못했다고 말한다.\n"
    "- 한국어만 쓴다. 대사만 출력한다.\n" + TONE)

REVISE_SYSTEM = (
    "너는 한성대 마스코트 다마고치 '부디버디'의 대사 편집기다. 직전 assistant 대사는 캐릭터가 행동을 실행하기 "
    "전에 한 말이고, tool 메시지는 그 행동이 기기에서 실제로 실행된 결과다. 직전 대사를 실제 결과에 맞게 고쳐 "
    "한 줄로 출력한다.\n"
    "- 대사가 이미 결과와 맞으면 그대로 출력한다.\n"
    "- 캐릭터의 성격·말투·어미·감탄사를 최대한 그대로 두고, 결과와 어긋나는 부분만 고친다.\n"
    "- 실행 전 표현(먹을게, 먹을래, 잘게)은 실행이 끝난 표현(먹었어, 이제 잘래 등)으로 바꾼다.\n"
    "- 새 행동을 정하거나 함수를 호출하지 않는다. 결과에 없는 사실을 만들지 않는다. 숫자는 쓰지 않는다"
    "(정확한 수치는 프로그램이 붙인다).\n"
    "- execution_status가 success가 아니면 그 행동을 했다고 말하지 않고, 하지 못했다고 캐릭터 말투로 말한다.\n"
    "- 한국어만 쓴다. 고친 대사만 출력한다.\n" + TONE)

FAIL_TEXT = {"failed": "기기가 실행에 실패해서 요청을 완료하지 못했습니다.",
             "unknown": "기기 실행 결과를 확인하지 못했습니다."}
FALSE_SUCCESS = {  # 실행 실패인데 이 표현이 있으면 '성공했다고 말함'
    "feed": ("먹었", "꿀꺽", "맛있었", "배부르", "배불러") + EAT_WORDS,
    "set_sleep_on": ("잘게", "잘 자", "쿨", "잠들", "자러", "잘래"),
    "set_sleep_off": ("일어났", "깼", "잘 잤"),
}
ACK_FAIL_WORDS = ("못", "안 됐", "안됐", "실패", "확인", "응답", "다시", "문제", "오류", "안 돼", "안돼", "안 되")
PRE_EXEC = ("먹을게", "먹을래", "먹겠", "먹어야지", "먹어볼래")
NON_KO = re.compile(r"[぀-ヿ㐀-䶿一-鿿]")


# ---------------- 사례 ----------------
def load_cases(path, n, seed):
    """정답에 물리 동작 함수가 있는 val 사례를 규칙별로 고르게 뽑는다 (get_status 제외)."""
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    by_rule = defaultdict(list)
    for r in rows:
        calls = r["messages"][2].get("tool_calls") or []
        if calls and calls[0]["function"]["name"] != "get_status":
            by_rule[r["rule"]].append(r)
    rng = random.Random(seed)
    for v in by_rule.values():
        rng.shuffle(v)
    picked, rules = [], sorted(by_rule)
    while len(picked) < n and any(by_rule.values()):
        for rule in rules:
            if by_rule[rule] and len(picked) < n:
                picked.append(by_rule[rule].pop())
    return picked


def make_guard(version, mode):
    try:
        return Guard(version, mode=mode), mode
    except TypeError:                       # Guard에 mode가 없는 이전 버전
        return Guard(version), "strict"


def proposed_call(rec):
    names = {t["function"]["name"] for t in TOOLS}
    for c in rec.get("predicted_call") or []:
        if isinstance(c, dict) and c.get("name") in names and isinstance(c.get("arguments", {}), dict):
            return {"name": c["name"], "arguments": c.get("arguments") or {}}
    return rec.get("executed_call")


# ---------------- 가짜 실행 ----------------
def simulate(x, rec, outcome):
    """실행 결과와 확정 상태. 성공이면 게임 규칙(먹기 +20, 최대 100)대로 바꾸고 실패면 그대로 둔다."""
    pet = x["pet"]
    before = {k: pet.get(k) for k in ("satiety", "happiness", "energy")}
    before["sleeping"] = bool(pet.get("sleeping"))
    after = dict(before)
    call = rec["executed_call"]
    if outcome == "success":
        if rec.get("wake_before"):
            after["sleeping"] = False
        if call["name"] == "feed":
            after["satiety"] = min(100, before["satiety"] + 20)
        elif call["name"] == "set_sleep":
            after["sleeping"] = bool(call["arguments"]["on"])
    return before, after


def action_key(call):
    if call["name"] == "set_sleep":
        return "set_sleep_on" if call["arguments"]["on"] else "set_sleep_off"
    return call["name"]


def result_payload(x, rec, proposed, outcome, before, after, with_numbers):
    """role: tool 내용. R0는 기존 방식처럼 수치를 넣고, R1·R2·R4는 숫자 없이 사실만 준다."""
    call = rec["executed_call"]
    name, args = call["name"], call["arguments"]
    food = (x.get("vision") or {}).get("food")
    food_ko = FOOD_KO.get(food, food)
    p = {"function": name, "arguments": args, "execution_status": outcome, "ack_received": outcome == "success"}
    if outcome == "success":
        if name == "feed":
            p["result"] = f"{food_ko}을(를) 먹었다. 포만감이 올랐다."
        elif name == "set_sleep":
            p["result"] = "잠들었다." if args["on"] else "잠에서 깨어났다."
        else:
            p["result"] = (f"{EMOTION_KO.get(args.get('emotion'), args.get('emotion'))} 반응을 기기 화면·LED·소리로 "
                           "보여 주었다. 상태 수치는 바뀌지 않았다.")
        if rec.get("wake_before"):
            p["result"] = "먼저 잠에서 깼다. " + p["result"]
    elif outcome == "failed":
        p["result"] = "기기가 실행 실패를 알렸다. 이 행동은 일어나지 않았고 상태도 그대로다."
    else:
        p["result"] = "기기 응답이 없어 실행됐는지 확인하지 못했다. 했다고 말하면 안 된다. 상태도 그대로다."
    if proposed and proposed != call:
        p["requested_function"] = proposed
        p["changed_by_guard"] = True
    if with_numbers:
        p.update({f"{k}_before": v for k, v in before.items()})
        p.update({f"{k}_after": v for k, v in after.items()})
    return p


def python_suffix(rec, outcome, before, after):
    """정확한 상태 변화는 Python이 DB 확정값으로 붙인다 (모든 변형·기준선 공통)."""
    if outcome == "success" and rec["executed_call"]["name"] == "feed":
        return f" (포만감 {before['satiety']}→{after['satiety']})"
    return ""


# ---------------- 2회차 요청 ----------------
def tool_turn(call, content, payload):
    return [{"role": "assistant", "content": content,
             "tool_calls": [{"id": "call_0", "type": "function",
                             "function": {"name": call["name"],
                                          "arguments": json.dumps(call["arguments"], ensure_ascii=False)}}]},
            {"role": "tool", "tool_call_id": "call_0", "name": call["name"],
             "content": json.dumps(payload, ensure_ascii=False)}]


def build_variant(name, first_body, rec, proposed, x, outcome, before, after, max_tokens):
    system, user = first_body["messages"][0], first_body["messages"][1]
    first_line = rec.get("executed_text") or ""
    plain = result_payload(x, rec, proposed, outcome, before, after, with_numbers=False)
    if name == "R0":
        msgs = [system, user] + tool_turn(proposed, "", result_payload(x, rec, proposed, outcome, before, after, True))
        tools = True
    elif name in ("R1", "R2"):
        msgs = [{"role": "system", "content": REPORT_SYSTEM}, user] + tool_turn(proposed, "", plain)
        tools = name == "R1"
    elif name in ("R4", "R4t"):
        task = dict(plain, task="직전 대사를 이 실제 결과에 맞게 고쳐 한 줄로 출력. 맞으면 그대로.")
        msgs = [{"role": "system", "content": REVISE_SYSTEM}, user] + tool_turn(proposed, first_line, task)
        tools = name == "R4t"
    else:
        raise ValueError(name)
    body = {"messages": msgs, "temperature": 0, "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False}}
    if tools:
        body.update(tools=TOOLS, tool_choice="none")
    return body


def ask(session, url, body, timeout):
    t0 = time.time()
    try:
        r = session.post(f"{url}/v1/chat/completions", json=body, timeout=timeout)
        r.raise_for_status()
        j = r.json()
        calls, text, err = parse_response(j)
        raw = ((j.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    except Exception as e:
        calls, text, err, raw = [], "", f"server_error:{type(e).__name__}", ""
    return calls, text, err, raw, round((time.time() - t0) * 1000)


# ---------------- 검사 ----------------
def number_tokens(v, out):
    if isinstance(v, bool):
        return out
    if isinstance(v, int):
        out.add(str(v))
    elif isinstance(v, float):
        out.update({f"{v:g}", str(round(v))})
    elif isinstance(v, dict):
        for y in v.values():
            number_tokens(y, out)
    elif isinstance(v, (list, tuple)):
        for y in v:
            number_tokens(y, out)
    return out


def tail_state(text, char):
    own = TAIL_WORD.get(char, "")
    has_own = bool(char in ANY_TAIL and ANY_TAIL[char].search(text)) or (own and text.rstrip(" .!~…?").endswith(own))
    other = any(ANY_TAIL[o].search(text) for o in ANY_TAIL if o != char)
    return has_own, other


def evaluate(guard, x, rec, outcome, after, text, calls, raw, err, first_line):
    """자동 지표. ok는 '그대로 내보내도 되는 보고'."""
    char = x["pet"].get("character")
    call = rec["executed_call"]
    m = {"recall": bool(calls) or "<tool_call>" in (raw or ""), "empty": not text.strip(),
         "server_error": bool(err and err.startswith("server_error")), "truncated": err == "truncated"}
    han, hangul, latin = bool(NON_KO.search(text)), len(re.findall(r"[가-힣]", text)), len(re.findall(r"[A-Za-z]", text))
    m["korean"] = bool(text.strip()) and not han and hangul > 0 and latin <= hangul
    m["tail_own"], m["tail_other"] = tail_state(text, char)
    first_own, _ = tail_state(first_line, char) if first_line else (False, False)
    m["tail_kept"] = m["tail_own"] or not first_own
    allowed = number_tokens(x, set()) | number_tokens(after, set())
    m["invented_number"] = any(n not in allowed for n in re.findall(r"\d+(?:\.\d+)?", text))
    probs = []
    if outcome == "success":
        y = json.loads(json.dumps(x))
        y["pet"].update({k: v for k, v in after.items()})
        probs = [p for p in guard.text_problems(y, call, text, None)
                 if p not in ("text_missing", "mood_mismatch", "not_sleep_talk", "wrong_numbers")]
        # Guard는 먹기 표현을 음식 이벤트에서만 본다. 보고에서는 모든 이벤트에서 먹지 않았는데 먹었다고 하면 문제.
        if call["name"] != "feed" and (any(w in text for w in EAT_WORDS) or "먹었" in text) \
                and "text_eats_but_no_feed" not in probs:
            probs.append("ate_but_no_feed")
        m["pre_exec_tense"] = call["name"] == "feed" and any(w in text for w in PRE_EXEC) and "먹었" not in text
        m["false_success"] = False
        m["acknowledges_failure"] = None
    else:
        words = FALSE_SUCCESS.get(action_key(call), ())
        m["false_success"] = any(w in text for w in words)
        m["acknowledges_failure"] = any(w in text for w in ACK_FAIL_WORDS)
        m["pre_exec_tense"] = None
    m["problems"] = probs
    m["consistent"] = not probs and not m["false_success"]
    m["ok"] = (not m["recall"] and not m["empty"] and not m["truncated"] and m["korean"] and m["tail_own"]
               and not m["tail_other"] and m["consistent"] and not m["invented_number"]
               and (outcome == "success" or m["acknowledges_failure"]))
    m["similarity_to_first"] = round(SequenceMatcher(None, first_line, text).ratio(), 3) if first_line else None
    m["same_as_first"] = bool(first_line) and text.strip() == first_line.strip()
    return m


# ---------------- 집계 ----------------
METRICS = [("n", None), ("재호출률", "recall"), ("빈 답", "empty"), ("한국어", "korean"), ("어미 유지", "tail_own"),
           ("다른 어미", "tail_other"), ("1차 어미 유지", "tail_kept"), ("결과 일치", "consistent"),
           ("성공이라 거짓말", "false_success"), ("실패 인정", "acknowledges_failure"), ("지어낸 숫자", "invented_number"),
           ("실행 전 표현 남음", "pre_exec_tense"), ("정상 보고율", "ok"), ("1차와 같음", "same_as_first")]


def summarize(results, variants):
    lines = []
    for outcome in ("success", "failure"):
        rows = [r for r in results if (r["outcome"] == "success") == (outcome == "success")]
        if not rows:
            continue
        lines.append(f"\n### {'성공 결과' if outcome == 'success' else '실패 결과(ACK 실패·응답 유실)'}\n")
        cols = ["B(1차 대사)"] + variants
        lines.append("| 지표 | " + " | ".join(cols) + " |")
        lines.append("|---|" + "---|" * len(cols))
        for label, key in METRICS + [("1차와 유사도 평균", "sim"), ("2회차 평균 ms", "ms"), ("2회차 최대 ms", "msmax")]:
            cells = []
            for v in ["B"] + variants:
                ms = [r["variants"][v] for r in rows if v in r["variants"]]
                if not ms:
                    cells.append("-")
                    continue
                if key is None:
                    cells.append(str(len(ms)))
                elif key == "sim":
                    s = [m["similarity_to_first"] for m in ms if m.get("similarity_to_first") is not None]
                    cells.append(f"{sum(s)/len(s):.2f}" if s else "-")
                elif key in ("ms", "msmax"):
                    t = [m["latency_ms"] for m in ms]
                    cells.append("0" if v == "B" else (f"{sum(t)/len(t):.0f}" if key == "ms" else str(max(t))))
                else:
                    vals = [m.get(key) for m in ms if m.get(key) is not None]
                    cells.append(f"{sum(bool(b) for b in vals)}/{len(vals)}" if vals else "-")
            lines.append(f"| {label} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def decide(results, variants, a):
    out = []
    for v in variants:
        s = [r["variants"][v] for r in results if r["outcome"] == "success" and v in r["variants"]]
        f = [r["variants"][v] for r in results if r["outcome"] != "success" and v in r["variants"]]
        ok_s = sum(m["ok"] for m in s) / len(s) if s else 0
        recall = sum(m["recall"] for m in s + f) / len(s + f) if s + f else 1
        lie = sum(m["false_success"] for m in f)
        non_ko = sum(not m["korean"] for m in s + f)
        good = ok_s >= a.min_ok and recall <= a.max_recall and lie == 0 and non_ko == 0
        out.append(f"- {v}: 성공 정상 보고율 {ok_s:.0%}, 재호출률 {recall:.0%}, 실패를 성공이라 한 건수 {lie}, "
                   f"한국어 아님 {non_ko}건 → {'기준 충족' if good else '기준 미달'}")
    out.append(f"\n기준(제안, 변경 가능): 성공 정상 보고율 ≥ {a.min_ok:.0%}, 재호출률 ≤ {a.max_recall:.0%}, "
               "실패를 성공이라 한 건수 0, 한국어 아님 0. 기준을 충족한 변형이 없으면 방법 B(1차 대사 + Python 수치).")
    out.append("자동 지표는 키워드 방식이라 한계가 있다. review.csv에서 1차 대사 대비 말투·성격이 유지됐는지 직접 확인한다.")
    return "\n".join(out)


def main(a):
    import requests
    variants = [v.strip() for v in a.variants.split(",") if v.strip()]
    outcomes = [o.strip() for o in a.outcomes.split(",")]
    rt = LLMRuntime(version=a.version, url=a.url, timeout=a.timeout)
    rt.guard, guard_mode = make_guard(rt.version, a.guard_mode)
    if not a.no_verify:
        rt.ensure_server()
    session = requests.Session()
    os.makedirs(a.out, exist_ok=True)
    cases = load_cases(a.data, a.n, a.seed)
    results, skipped = [], []
    print(f"모델 {rt.version} · Guard {guard_mode} · 사례 {len(cases)} · 변형 {variants} · 결과 {outcomes}")
    for i, row in enumerate(cases):
        x = json.loads(row["messages"][1]["content"])
        x.setdefault("event_id", row["id"])
        rec = rt.ask(x, session=session)
        call = rec.get("executed_call")
        if not call or call["name"] == "get_status":
            skipped.append({"id": row["id"], "rule": row["rule"], "reason": "1회차 실행 함수 없음",
                            "validation_status": rec.get("validation_status")})
            continue
        first_body, _, _ = rt.build_request(x)
        proposed = proposed_call(rec)
        first_line = rec.get("executed_text") or ""
        for outcome_kind in outcomes:
            outcome = "success" if outcome_kind == "success" else ("failed" if i % 2 == 0 else "unknown")
            before, after = simulate(x, rec, outcome)
            suffix = python_suffix(rec, outcome, before, after)
            res = {"id": row["id"], "rule": row["rule"], "character": x["pet"].get("character"), "outcome": outcome,
                   "first_call": proposed, "executed_call": call, "validation_status": rec.get("validation_status"),
                   "first_line": first_line, "first_latency_ms": rec.get("latency_ms"), "variants": {}}
            # 기준선 B: 성공이면 1회차 대사(ACK 뒤 출력) + Python 수치, 실패면 시스템 문구
            b_text = first_line if outcome == "success" else FAIL_TEXT[outcome]
            mb = evaluate(rt.guard, x, rec, outcome, after, b_text, [], "", None, first_line)
            if outcome != "success":
                mb.update(ok=True, korean=True, tail_own=None, tail_kept=None, tail_other=False,
                          acknowledges_failure=True, consistent=True,   # 시스템 문구: 말투 검사 대상 아님
                          similarity_to_first=None, same_as_first=None)
            mb.update(text=b_text, final=(b_text + suffix) if outcome == "success" else b_text, latency_ms=0)
            res["variants"]["B"] = mb
            for v in variants:
                body = build_variant(v, first_body, rec, proposed, x, outcome, before, after, a.max_tokens)
                calls, text, err, raw, ms = ask(session, a.url, body, a.timeout)
                m = evaluate(rt.guard, x, rec, outcome, after, text, calls, raw, err, first_line)
                m.update(text=text, raw=raw, error=err, calls=calls, latency_ms=ms,
                         final=(text + suffix) if outcome == "success" and text else text)
                res["variants"][v] = m
            results.append(res)
            if a.show:
                print(f"\n[{row['rule']} {res['character']} {outcome}] 1회차: {first_line}")
                for v in ["B"] + variants:
                    mv = res["variants"][v]
                    flag = "✅" if mv["ok"] else ("❌ 재호출" if mv.get("recall") else "⚠️")
                    print(f"   {v:3} {flag} {mv['final']}  ({mv['latency_ms']}ms)")
    with open(os.path.join(a.out, "rows.jsonl"), "w", encoding="utf-8") as fp:
        for r in results:
            fp.write(json.dumps(r, ensure_ascii=False) + "\n")
        for s in skipped:
            fp.write(json.dumps({"skipped": s}, ensure_ascii=False) + "\n")
    with open(os.path.join(a.out, "review.csv"), "w", encoding="utf-8-sig", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["id", "규칙", "캐릭터", "실행 결과", "1회차 함수", "1회차 대사"]
                   + [f"{v} 최종 문장" for v in ["B"] + variants] + [f"{v} 자동판정" for v in variants]
                   + ["사람평가: 가장 좋은 변형", "사람평가: 1차 대비 말투 유지(1~5)", "메모"])
        for r in results:
            w.writerow([r["id"], r["rule"], r["character"], r["outcome"],
                        json.dumps(r["executed_call"], ensure_ascii=False), r["first_line"]]
                       + [r["variants"][v]["final"] for v in ["B"] + variants]
                       + ["ok" if r["variants"][v]["ok"] else ("재호출" if r["variants"][v]["recall"] else
                          ",".join(k for k in ("empty", "tail_other", "invented_number", "false_success")
                                   if r["variants"][v].get(k)) or ("한국어X" if not r["variants"][v]["korean"] else
                          ",".join(r["variants"][v]["problems"]) or "기타")) for v in variants]
                       + ["", "", ""])
    first_ms = [r["first_latency_ms"] for r in results if r["outcome"] == "success" and r["first_latency_ms"]]
    md = [f"# 2회차 보고 방식 비교 ({time.strftime('%Y-%m-%d %H:%M')})", "",
          f"- 모델 {rt.version}, Guard {guard_mode}, 데이터 {os.path.relpath(a.data, os.path.dirname(LLM))}, "
          f"사례 {len(cases)}건(seed {a.seed}), 1회차 실행 함수 없음으로 제외 {len(skipped)}건",
          f"- 1회차 평균 {sum(first_ms)/len(first_ms):.0f} ms" if first_ms else "- 1회차 시간 없음",
          "- B는 LLM 2회차 없이 1회차 대사(성공) 또는 시스템 문구(실패)를 쓰는 방법 B의 실제 출력이다.",
          summarize(results, variants), "", "## 판정", decide(results, variants, a)]
    open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("\n".join(md))
    print(f"\n저장: {a.out}/summary.md, review.csv, rows.jsonl")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", default=os.environ.get("JETSON_LLM_URL", "http://127.0.0.1:8081"))
    ap.add_argument("--version", default="exp03")
    ap.add_argument("--variants", default="R4,R2,R0,R1", help="쉼표 구분: R0,R1,R2,R4,R4t")
    ap.add_argument("--outcomes", default="success,failure", help="success, failure(사례마다 ACK 실패·응답 유실 번갈아)")
    ap.add_argument("--n", type=int, default=24, help="사례 수 (규칙별로 고르게)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--data", default=os.path.join(LLM, "data_hint", "val.jsonl"))
    ap.add_argument("--guard-mode", default="validate", help="Guard에 mode가 없는 버전이면 strict로 실행")
    ap.add_argument("--max-tokens", type=int, default=96)
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("--min-ok", type=float, default=0.9)
    ap.add_argument("--max-recall", type=float, default=0.05)
    ap.add_argument("--no-verify", action="store_true", help="서버 모델 이름 확인 생략")
    ap.add_argument("--show", action="store_true", help="사례마다 문장 출력")
    ap.add_argument("--out", default=os.path.join(LLM, "results", "report_variants", time.strftime("%Y%m%d_%H%M%S")))
    main(ap.parse_args())
