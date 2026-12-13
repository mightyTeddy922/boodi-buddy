"""저장된 예측 CSV로 '모델 자체 성능'과 '모델 + guard 시스템 성능'을 같은 val로 비교한다. GPU 불필요.

    python3 llm/eval/evaluate_system.py --pred exp01=path/to/exp01/pred_after_val.csv \\
                                        --pred exp03=path/to/exp03/pred_after_val.csv \\
                                        --out llm/results/system_eval

- 예측 CSV: Colab 노트북 9번 셀이 드라이브에 저장한 pred_after_val.csv (raw 열 = 모델 원문 출력, Qwen 형식)
- 정답·입력: llm/data/val.jsonl (exp01) / llm/data_hint/val.jsonl (exp03). id로 맞춘다. 정답·대사는 두 파일이 같다.
- 결과: <out>/summary.json, <out>/summary.md, <out>/<모델>_rows.csv

두 가지를 나눠서 본다.
- 모델 자체(model): 모델 원문 출력 그대로. 보고서의 '모델 정확도'는 이것만 쓴다.
- 규칙 준수(system): guard.py를 거친 실제 실행 결과. LLM 성능이 아니라 '시스템의 규칙 준수 성능'이다.
  guard와 정답이 같은 rules.py를 쓰므로 규칙 이벤트에서 시스템 정확도가 높게 나오는 것은 당연하다.
  웹 명령(user_command)은 guard가 의도를 고치지 않으므로 시스템 정확도도 LLM 판단에 달려 있다.
"""
import argparse
import csv
import json
import os
import re
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
LLM = os.path.dirname(HERE)
sys.path.insert(0, LLM)
from guard import Guard, status_numbers  # noqa: E402
from runtime import parse_response  # noqa: E402

FOOD_KO = {"banana": "바나나", "apple": "사과", "orange": "오렌지", "broccoli": "브로콜리", "carrot": "당근"}


def load_jsonl(p):
    return {r["id"]: r for r in (json.loads(l) for l in open(p, encoding="utf-8") if l.strip())}


def gold_of(r):
    a = r["messages"][2]
    calls = [{"name": c["function"]["name"], "arguments": c["function"]["arguments"]} for c in (a.get("tool_calls") or [])]
    return (calls[0] if calls else None), (a.get("content") or "").strip()


def parse_raw(raw):
    """노트북 9번 셀의 raw(모델 원문) → (calls, text, error). 서버 응답 형식으로 바꿔 runtime의 파서를 재사용."""
    truncated = "<|im_end|>" not in raw and "<|endoftext|>" not in raw
    body = raw.split("<|im_end|>")[0].replace("<|endoftext|>", "")
    calls, text, err = parse_response({"choices": [{"message": {"content": body}, "finish_reason": "length" if truncated else "stop"}]})
    return calls, text, err


def conditions(x):
    """해당 이벤트의 판단 조건 중 참인 것 (우선순위 판단이 필요한 '여러 조건 동시 만족' 사례 찾기용)."""
    h = x.get("hint") or {}
    asleep = x["pet"]["sleeping"]
    ev = x["event"]
    c = []
    if ev == "food_seen":
        food = x["vision"]["food"]
        c = [asleep and not h.get("wake_to_eat"), food is None, food == "multiple", h.get("low_conf"),
             h.get("disliked_food"), h.get("full_for_food"), h.get("hot") and h.get("low_appetite_for_heat")]
    elif ev == "shake":
        c = [asleep, h.get("tired"), h.get("hot"), h.get("high_activity")]
    elif ev == "env_change":
        c = [asleep, h.get("hot"), h.get("humid"), h.get("cold")]
    elif ev == "tick":
        c = [asleep, h.get("hungry"), h.get("tired"), h.get("unhappy")]
    return sum(bool(v) for v in c)


def rate(xs):
    xs = [v for v in xs if v is not None]
    return round(sum(xs) / len(xs), 3) if xs else None


def check_ids(name, preds, data, allow_partial=False):
    """예측 CSV의 id가 val 247건과 정확히 맞는지 (누락·중복·모르는 id)."""
    ids = [p.get("id") for p in preds]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    unknown = sorted({i for i in ids if i not in data})
    missing = sorted(set(data) - set(ids))
    print(f"[{name}] 예측 {len(ids)}행 | val {len(data)}건 | 중복 {len(dup)} | 모르는 id {len(unknown)} | 누락 {len(missing)}")
    if dup or unknown or missing:
        msg = f"id 문제: 중복 {dup[:5]} 모르는 {unknown[:5]} 누락 {missing[:5]}"
        if not allow_partial:
            raise SystemExit(f"❌ {name}: {msg} (일부만 평가하려면 --allow-partial)")
        print("⚠️", msg)
    seen, out = set(), []
    for p in preds:
        if p.get("id") in data and p["id"] not in seen:
            seen.add(p["id"]); out.append(p)
    return out


def evaluate(name, pred_csv, data, hinted, allow_partial=False):
    g = Guard(name)
    rows_out = []
    preds = check_ids(name, list(csv.DictReader(open(pred_csv, encoding="utf-8-sig"))), data, allow_partial)
    for p in preds:
        r = data[p["id"]]
        x = json.loads(hinted[p["id"]]["messages"][1]["content"])   # hint 포함 입력 (조건 계산용)
        gcall, gtext = gold_of(r)
        calls, text, err = parse_raw(p["raw"])
        mcall = calls[0] if calls else None
        model_exact = (len(calls) <= 1) and mcall == gcall and not err
        rec = g.check(x, calls, text, llm_error=err)          # 잘림·JSON 오류 등 파싱 오류는 모두 guard에 전달
        single = calls[0] if len(calls) == 1 else ("multiple" if calls else None)
        func_changed = rec["executed_call"] != single
        text_changed = rec["executed_text"] != text
        sys_exact = rec["executed_call"] == gcall
        rule_for_text = r["rule"] if x["event"] != "user_command" else None
        model_text_probs = g.text_problems(x, mcall, text, rule_for_text)
        # 의도를 몰라 일부러 대사를 내지 않은 경우(웹 명령 호출 제거·대체 처리, 입력·출력 오류)는 '무응답'으로 따로 센다
        silent = rec["executed_text"] == "" and r["rule"] not in ("T1", "T5") and (
            rec["validation_status"] == "fallback" or (x["event"] == "user_command" and rec["executed_call"] is None))
        if silent:
            sys_text_probs = []
        elif rec["executed_text"] or r["rule"] in ("T1", "T5"):
            sys_text_probs = g.text_problems(x, rec["executed_call"], rec["executed_text"], rule_for_text)
        else:
            sys_text_probs = ["text_missing"]
        nums = {}
        if r["rule"] == "U5":                                   # 항목별 숫자 비교 (guard와 같은 함수)
            found = status_numbers(text)
            for k in ("satiety", "happiness", "energy"):
                nums[k] = found.get(k) == x["pet"][k]
        if r["rule"] in ("W1", "W2") and x["walk"]["hp_gain"]:
            nums["hp_gain"] = str(x["walk"]["hp_gain"]) in re.findall(r"\d+", text)
        rows_out.append({
            "id": r["id"], "rule": r["rule"], "event": x["event"], "pair_id": r.get("pair_id") or "", "boundary": bool(r.get("boundary")),
            "multi_condition": conditions(x) >= 2,
            "gold_call": json.dumps(gcall, ensure_ascii=False), "model_call": json.dumps(calls, ensure_ascii=False),
            "executed_call": json.dumps(rec["executed_call"], ensure_ascii=False),
            "model_exact": model_exact, "system_exact": sys_exact,
            "status": rec["validation_status"], "reasons": "|".join(rec["correction_reason"]),
            "func_changed": func_changed, "text_changed": text_changed,
            "output_error_fallback": rec["validation_status"] == "fallback" and bool(err),
            "model_text_mismatch": bool(model_text_probs), "model_text_problems": "|".join(model_text_probs),
            "system_text_mismatch": bool(sys_text_probs), "system_silent": silent,
            "truncated": err == "truncated", "parse_error": err == "bad_tool_json",
            **{f"num_{k}": v for k, v in nums.items()},
            "gold_text": gtext, "model_text": text, "executed_text": rec["executed_text"],
        })
    return rows_out


def summarize(rows):
    s = {"n": len(rows)}
    s["모델 완전 일치율 (LLM 자체 성능)"] = rate([r["model_exact"] for r in rows])
    s["규칙 준수 완전 일치율 (guard 후 시스템, LLM 성능 아님)"] = rate([r["system_exact"] for r in rows])
    for ev in sorted({r["event"] for r in rows}):
        sub = [r for r in rows if r["event"] == ev]
        s[f"이벤트 {ev} (모델 / guard 후 규칙 준수, n={len(sub)})"] = [rate([r["model_exact"] for r in sub]), rate([r["system_exact"] for r in sub])]
    by_rule = defaultdict(list)
    for r in rows:
        by_rule[r["rule"]].append(r)
    s["규칙별 모델 완전 일치율"] = {k: rate([r["model_exact"] for r in v]) for k, v in sorted(by_rule.items(), key=lambda kv: (kv[0][0], int(kv[0][1:])))}
    s["경계값 행 정확도 (모델)"] = rate([r["model_exact"] for r in rows if r["boundary"]])
    for prefix, label in (("c", "경계값 대조 쌍"), ("p", "성격 대조 쌍")):
        pairs = defaultdict(list)
        for r in rows:
            if r["pair_id"].startswith(prefix):
                pairs[r["pair_id"]].append(r["model_exact"])
        full = [all(v) for v in pairs.values() if len(v) >= 2]
        s[f"{label} 정확도 (모델, 쌍 모두 맞음, 쌍 {len(full)}개)"] = rate(full)
    s["여러 조건 동시 만족 사례 정확도 (모델)"] = rate([r["model_exact"] for r in rows if r["multi_condition"]])
    s["여러 조건 사례 수"] = sum(r["multi_condition"] for r in rows)
    st = Counter(r["status"] for r in rows)
    s["guard 상태"] = dict(st)
    s["보정률 (corrected+fallback)"] = round((st["corrected"] + st["fallback"]) / len(rows), 3)
    s["함수 보정률 (실행 함수 ≠ 모델 함수)"] = rate([r["func_changed"] for r in rows])
    s["대사 보정률 (실행 대사 ≠ 모델 대사)"] = rate([r["text_changed"] for r in rows])
    s["출력 오류에 의한 대체 처리율 (잘림·파싱 오류)"] = rate([r["output_error_fallback"] for r in rows])
    reasons = Counter(x for r in rows for x in r["reasons"].split("|") if x)
    s["보정 사유별 건수"] = dict(reasons.most_common())
    wrong = [r for r in rows if not r["model_exact"]]
    right = [r for r in rows if r["model_exact"]]
    s["보정으로 오답→정답 (모델 오답 중)"] = rate([r["system_exact"] for r in wrong])
    s["보정으로 정답→오답 (모델 정답 중)"] = rate([not r["system_exact"] for r in right])
    s["함수-대사 불일치율 (모델)"] = rate([r["model_text_mismatch"] for r in rows])
    s["함수-대사 불일치율 (guard 후)"] = rate([r["system_text_mismatch"] for r in rows])
    s["무응답 처리율 (guard 후, 의도 불명·오류로 대사 없음)"] = rate([r["system_silent"] for r in rows])
    s["대사 문제 종류 (모델)"] = dict(Counter(x for r in rows for x in r["model_text_problems"].split("|") if x).most_common())
    for k in ("satiety", "happiness", "energy", "hp_gain"):
        s[f"수치 정확도 {k} (모델)"] = rate([r.get(f"num_{k}") for r in rows])
    s["출력 잘림"] = sum(r["truncated"] for r in rows)
    s["함수 JSON 오류"] = sum(r["parse_error"] for r in rows)
    return s


def main(a):
    data = load_jsonl(os.path.join(LLM, "data", "val.jsonl"))
    hinted = load_jsonl(os.path.join(LLM, "data_hint", "val.jsonl"))
    os.makedirs(a.out, exist_ok=True)
    out = {}
    for spec in a.pred:
        name, path = spec.split("=", 1)
        rows = evaluate(name, path, data, hinted, a.allow_partial)
        out[name] = summarize(rows)
        with open(os.path.join(a.out, f"{name}_rows.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=sorted({k for r in rows for k in r}))
            w.writeheader(); w.writerows(rows)
    json.dump(out, open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    keys = [k for k in next(iter(out.values())) if not isinstance(next(iter(out.values()))[k], dict)]
    md = ["| 지표 | " + " | ".join(out) + " |", "|---|" + "---|" * len(out)]
    for k in keys:
        md.append(f"| {k} | " + " | ".join(str(out[m].get(k)) for m in out) + " |")
    open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("\n".join(md))
    for m in out:
        print(f"\n[{m}] 보정 사유: {out[m]['보정 사유별 건수']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", action="append", required=True, help="이름=예측CSV 경로 (여러 번 가능)")
    ap.add_argument("--out", default=os.path.join(LLM, "results", "system_eval"))
    ap.add_argument("--allow-partial", action="store_true", help="id 누락·중복이 있어도 있는 것만 평가 (기본은 중단)")
    main(ap.parse_args())
