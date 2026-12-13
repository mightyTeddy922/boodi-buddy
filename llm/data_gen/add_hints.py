"""v3 최종 데이터에 판단 힌트(hint)와 exp03 시스템 프롬프트를 넣어 exp03용 데이터를 만든다.

    python llm/data_gen/add_hints.py llm/data llm/data_hint llm/system_prompt_exp03.txt

- 입력 폴더의 dataset/train/val/test.jsonl을 읽어 같은 이름으로 출력 폴더에 쓴다.
- 바뀌는 것은 system 메시지(시스템 프롬프트 파일 내용)와 user 메시지(상황 JSON) 맨 끝의 "hint" 둘뿐이다.
  id, 카테고리·규칙, 입력값, 사용자 발화, 정답 함수·인자, 대사, 대조 쌍, 분할은 그대로다.
- 힌트 계산은 llm/hints.py (게임 엔진과 같은 파일)를 쓴다.
- 검사: 기준값이 rules.py와 같은지, 정답·대사가 그대로인지, 힌트만으로 규칙 번호를 되찾을 수 있는지.
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)                    # rules.py
sys.path.insert(0, os.path.dirname(HERE))   # llm/hints.py
import rules        # noqa: E402
import hints        # noqa: E402
import thresholds   # noqa: E402

SPLITS = ["dataset", "train", "val", "test"]


def check_thresholds():
    """기준값이 rules.py와 같은지 (thresholds.py 하나로 관리, rules.py는 원본 유지)"""
    thresholds.check_same_as_rules(rules)


def rule_from_hints(x):
    """사람 판단 없이 hint + 이벤트 + 수면 + 음식 값만으로 규칙 번호를 복원 (user_command 제외).
    힌트에 판단에 필요한 정보가 빠짐없이 들어 있는지 확인하는 용도."""
    ev, h, asleep = x["event"], x["hint"], x["pet"]["sleeping"]
    if ev == "food_seen":
        food = x["vision"]["food"]
        if asleep and not h["wake_to_eat"]:
            return "F1"
        if food is None:
            return "F2"
        if food == "multiple":
            return "F3"
        if h["low_conf"]:
            return "F4"
        if h["disliked_food"]:
            return "F5"
        if h["full_for_food"]:
            return "F6"
        if h["hot"] and h["low_appetite_for_heat"]:
            return "F7"
        return "F8" if h["liked_food"] else "F9"
    if ev == "shake":
        if asleep:
            return "S1" if h["high_grumpiness"] else "S2"
        if h["tired"]:
            return "S3"
        if h["hot"]:
            return "S4"
        return "S5" if h["high_activity"] else "S6"
    if ev == "env_change":
        if asleep:
            return "E1"
        if h["hot"] and h["humid"]:
            return "E2"
        if h["hot"]:
            return "E3"
        if h["humid"]:
            return "E4"
        return "E5" if h["cold"] else "E6"
    if ev == "walk_return":
        if not h["valid_walk"]:
            return "W3"
        return "W1" if h["visited_statue"] else "W2"
    if ev == "tick":
        if asleep:
            return "T1"
        if h["hungry"]:
            return "T2"
        if h["tired"]:
            return "T3"
        return "T4" if h["unhappy"] else "T5"
    return None


def convert(row, system_prompt):
    sys_m, user_m, asst = row["messages"]
    x = json.loads(user_m["content"])
    assert json.dumps(x, ensure_ascii=False) == user_m["content"], f"{row['id']}: 원본 JSON 문자열 형식이 다름"
    y, issues = hints.prepare_input(x)
    assert not issues, f"{row['id']}: 정상 데이터에서 입력 문제 보고 {issues}"
    out = dict(row)
    new_sys = {**sys_m, "content": system_prompt} if system_prompt else sys_m
    out["messages"] = [new_sys, {**user_m, "content": json.dumps(y, ensure_ascii=False)}, asst]
    return out, y


def main(src, dst, prompt_file=None):
    check_thresholds()
    system_prompt = open(prompt_file, encoding="utf-8").read().strip() if prompt_file else None
    os.makedirs(dst, exist_ok=True)
    report = {}
    for name in SPLITS:
        rows = [json.loads(l) for l in open(f"{src}/{name}.jsonl", encoding="utf-8") if l.strip()]
        outs, bad_rule, null_hint = [], [], 0
        for r in rows:
            o, y = convert(r, system_prompt)
            # 정답·대사·메타데이터는 그대로 (system은 프롬프트 파일을 줬을 때만 바뀜)
            assert o["messages"][2] == r["messages"][2]
            assert o["messages"][0] == (r["messages"][0] if not system_prompt else {**r["messages"][0], "content": system_prompt})
            assert o["tools"] == r["tools"]
            assert {k: v for k, v in o.items() if k != "messages"} == {k: v for k, v in r.items() if k != "messages"}
            # hint 말고는 입력도 그대로
            assert {k: v for k, v in y.items() if k != "hint"} == json.loads(r["messages"][1]["content"])
            assert list(y)[-1] == "hint"
            got = rule_from_hints(y)
            if got is not None and got != r["rule"]:
                bad_rule.append((r["id"], r["rule"], got))
            null_hint += sum(v is None for v in y["hint"].values())
            outs.append(o)
        assert not bad_rule, f"{name}: 힌트로 복원한 규칙이 다름 {bad_rule[:5]}"
        with open(f"{dst}/{name}.jsonl", "w", encoding="utf-8") as f:
            for o in outs:
                f.write(json.dumps(o, ensure_ascii=False) + "\n")
        sha = hashlib.sha256(open(f"{dst}/{name}.jsonl", "rb").read()).hexdigest()
        report[name] = {"rows": len(outs), "null_hint_values": null_hint, "sha256": sha}
        print(f"{name:8s} {len(outs):5d}건 | 규칙 복원 일치 | null 힌트 값 {null_hint}개 | sha256 {sha[:12]}")
    json.dump(report, open(f"{dst}/hint_report.json", "w"), indent=1)
    return report


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "llm/data", sys.argv[2] if len(sys.argv) > 2 else "llm/data_hint",
         sys.argv[3] if len(sys.argv) > 3 else None)
