"""guard.py가 함수를 보정할 때 쓸 대체 대사 풀을 만든다.

    python llm/data_gen/build_fallback_lines.py llm/data/train.jsonl llm/fallback_lines.json

- phrases.py가 아니라 Dataset v3 Final(검수 완료 대사)에서 가져온다. 검수 때 고치거나 뺀 문장이 다시 나오지 않는다.
- train 분할만 쓴다. val·test 대사가 섞이면 'guard 적용 후' 평가가 정답 대사를 베끼는 셈이 되기 때문이다.
- 상황마다 달라지는 값은 그대로 복사하지 않는다.
  * 음식: 음식 규칙(F)은 (규칙, 캐릭터, 자는지, 음식)별로 모아 그 음식일 때만 쓴다. 다른 음식 이름이 들어간 문장은 그 음식 칸에만 들어간다.
  * 숫자: 상태 질문(U5)·산책(W)의 포만감·행복도·체력·회복량·교내 시간은 {satiety} 같은 자리표시로 바꾼다.
    자리표시로 바꿀 수 없는 숫자가 남은 문장은 버린다.
- 자는 중 여부, 산책 회복량 0 여부를 칸으로 나눠, 자는 캐릭터가 깬 것처럼 말하지 않게 한다.
"""
import collections
import json
import re
import sys

FOOD_KO = {"banana": "바나나", "apple": "사과", "orange": "오렌지", "broccoli": "브로콜리", "carrot": "당근"}


def key_of(rule, x):
    pet = x["pet"]
    char, asleep = pet["character"], bool(pet["sleeping"])
    if rule.startswith("F"):
        return f"{rule}|{char}|{int(asleep)}|{x['vision']['food']}"
    if rule.startswith("W"):
        return f"{rule}|{char}|0|hp0" if (x["walk"]["hp_gain"] or 0) == 0 else f"{rule}|{char}|0|hp"
    return f"{rule}|{char}|{int(asleep)}"


LABELS = {  # 숫자 앞 몇 글자 안에 나오는 말로 어떤 값인지 구분
    "satiety": ("포만", "배는", "배가", "배 "),
    "happiness": ("행복", "기분"),
    "energy": ("체력", "힘은", "힘이"),
    "hp_gain": ("회복", "체력"),
    "campus_minutes": (),
}


def templatize(rule, x, text):
    """숫자를 자리표시로. 어떤 값인지 확실히 정할 수 없는 숫자가 남으면 None."""
    if not re.search(r"\d", text):
        return text
    nums = {}
    if rule == "U5":
        p = x["pet"]
        nums = {"satiety": p["satiety"], "happiness": p["happiness"], "energy": p["energy"]}
    elif rule.startswith("W"):
        w = x["walk"]
        nums = {"hp_gain": w["hp_gain"], "campus_minutes": w["campus_minutes"]}
    out, pos = [], 0
    for m in re.finditer(r"\d+", text):
        v = int(m.group())
        cands = [k for k, val in nums.items() if val == v]
        after = text[m.end():m.end() + 1]
        before = text[max(0, m.start() - 8):m.start()]
        if len(cands) > 1:   # 같은 값이 둘 이상: 단위·앞말로 구분
            if "campus_minutes" in cands and after == "분":
                cands = ["campus_minutes"]
            else:
                cands = [k for k in cands if k != "campus_minutes" and any(l in before for l in LABELS[k])] or cands
                if len(cands) > 1 and rule.startswith("W"):
                    cands = ["hp_gain"] if after == "점" else cands
        if len(cands) != 1:
            return None
        out.append(text[pos:m.start()] + "{" + cands[0] + "}")
        pos = m.end()
    return "".join(out) + text[pos:]


def main(src, dst):
    rows = [json.loads(l) for l in open(src, encoding="utf-8") if l.strip()]
    pool = collections.defaultdict(list)
    dropped = 0
    for r in rows:
        text = (r["messages"][2].get("content") or "").strip()
        if not text:
            continue
        x = json.loads(r["messages"][1]["content"])
        t = templatize(r["rule"], x, text)
        if t is None:
            dropped += 1
            continue
        k = key_of(r["rule"], x)
        if t not in pool[k]:
            pool[k].append(t)
    out = {"source": src, "note": "Dataset v3 Final train 분할의 검수 대사", "lines": dict(sorted(pool.items()))}
    json.dump(out, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    rules = collections.Counter(k.split("|")[0] for k in pool)
    print(f"칸 {len(pool)}개, 문장 {sum(len(v) for v in pool.values())}개, 숫자 때문에 뺀 문장 {dropped}개")
    print("규칙별 칸 수:", dict(sorted(rules.items(), key=lambda kv: (kv[0][0], int(kv[0][1:])))))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "llm/data/train.jsonl",
         sys.argv[2] if len(sys.argv) > 2 else "llm/fallback_lines.json")
