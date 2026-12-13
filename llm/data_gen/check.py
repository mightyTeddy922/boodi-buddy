"""데이터 자동 검사 + 검수용 표 만들기.

사용법:
    python check.py ../data/dataset.jsonl                     # 검사만
    python check.py ../data/dataset.jsonl --review review.csv # 검수용 표(엑셀·구글 시트에서 열기)도 저장

검사 항목 (하나라도 걸리면 그 줄 번호와 이유를 출력):
  1. 함수 이름이 feed / react / set_sleep / get_status 중 하나인가
  2. 인자 값이 허용 목록 안에 있는가
  3. feed의 음식이 이번 입력의 vision.food와 같고 conf ≥ 0.5인가
  4. 규칙표(rules.decide)로 다시 계산한 규칙·정답과 데이터가 같은가
  5. 대사: 대사 없음 규칙(T1, T5) 외에는 비어 있지 않고, 3문장 이하인가
  6. id가 중복되지 않는가
  7. 대사 내용: 상태 수치·회복량·음식 이름이 입력과 맞는지, 배부른데 '출출', 털(한성냥이만), 다른 캐릭터 어미,
     자는 중 잡담·U10·U12의 잠꼬대, 모호한 명령('이제 그만 자')
"""
import argparse
import csv
import json
import re
import sys

from rules import FOOD_KO, decide

ENUMS = {
    "feed": {"food": {"banana", "apple", "orange", "broccoli", "carrot"}},
    "react": {"emotion": {"happy", "refuse", "play", "hungry", "idle"},
              "led": {"red", "green", "blue", "yellow", "cyan", "purple", "white", "off"},
              "pattern": {"on", "slow", "fast"}, "sound": {"happy", "refuse", "warn", "none"}},
    "set_sleep": {"on": {True, False}},
    "get_status": {},
}
EMPTY_OK = {"T1", "T5"}


def load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def get_call(rec):
    a = rec["messages"][2]
    tc = a.get("tool_calls") or []
    if len(tc) > 1:
        raise ValueError("함수 호출이 2개 이상")
    return (tc[0]["function"]["name"], tc[0]["function"]["arguments"]) if tc else (None, None)


def check(recs):
    errors, seen = [], set()
    for i, r in enumerate(recs, 1):
        def err(msg):
            errors.append(f"{i}행 {r.get('id')} [{r.get('rule')}] {msg}")
        if r["id"] in seen:
            err("id 중복")
        seen.add(r["id"])
        x = json.loads(r["messages"][1]["content"])
        try:
            name, args = get_call(r)
        except ValueError as e:
            err(str(e)); continue
        if name is not None:
            if name not in ENUMS:
                err(f"알 수 없는 함수 {name}"); continue
            for k, allowed in ENUMS[name].items():
                if args.get(k) not in allowed:
                    err(f"{name}.{k} 값 오류: {args.get(k)}")
            extra = set(args) - set(ENUMS[name])
            if extra:
                err(f"{name}에 없는 인자 {extra}")
        if name == "feed":
            v = x["vision"]
            if args.get("food") != v["food"] or v["conf"] < 0.5:
                err(f"feed 음식 불일치: {args.get('food')} vs vision {v}")
        # 규칙 재계산
        if r.get("intent"):
            x["_intent"] = r["intent"]
        rule, call = decide(x)
        if rule != r["rule"]:
            err(f"규칙 불일치: 데이터 {r['rule']} / 재계산 {rule}")
        exp = (call["name"], call["arguments"]) if call else (None, None)
        if exp != (name, args):
            err(f"정답 불일치: 데이터 {name}{args} / 규칙표 {exp}")
        text = r["messages"][2].get("content", "")
        pet = x["pet"]
        # 7. 대사 내용 검사 (검수 문서 8장)
        if r["rule"] == "U5" and not all(str(pet[k]) in text for k in ("satiety", "happiness", "energy")):
            err("상태 조회 대사의 수치가 입력과 다름")
        if x.get("walk") and r["rule"] in ("W1", "W2") and str(x["walk"]["hp_gain"]) not in text and "가득" not in text and "꽉" not in text:
            err("산책 대사에 회복량이 없음")
        food = x["vision"]["food"] if x["event"] == "food_seen" else None
        for f_en, f_ko in FOOD_KO.items():
            if f_ko in text and x["event"] == "food_seen" and food != f_en and r["rule"] not in ("F1", "U2"):
                err(f"대사의 음식({f_ko})이 인식 결과({food})와 다름")
        if "출출" in text and pet["satiety"] >= 70:
            err("배부른데 출출하다는 대사")
        if "털" in text and pet["character"] != "nyangi":
            err("털 대사는 한성냥이만")
        if x["user"] == "이제 그만 자":
            err("모호한 수면 명령")
        tails = {"boogi": "부기", "nyangi": "냥", "sangjji": "찌"}
        for c, t in tails.items():
            if c != pet["character"] and text.rstrip(".!~… ").endswith(t):
                err(f"다른 캐릭터 어미({t})")
        if pet["sleeping"] and r["rule"] in ("U11", "U10", "U12") and not text.startswith(("음냐", "쿨")):
            err("자는 중 대사가 잠꼬대가 아님")
        if not text and r["rule"] not in EMPTY_OK:
            err("대사 비어 있음")
        if len([s for s in re.split(r"[.!?]+", text) if s.strip()]) > 3:
            err(f"대사가 너무 김: {text}")
    return errors


def write_review(recs, path):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "카테고리", "규칙", "캐릭터", "자는 중", "포만", "행복", "체력", "온도", "습도",
                    "이벤트", "인식(음식/신뢰도)", "사용자 말", "산책(분/지점/회복)", "정답 함수", "인자", "대사",
                    "검수(OK/수정)", "수정 내용"])
        for r in recs:
            x = json.loads(r["messages"][1]["content"])
            p, e, v, wk = x["pet"], x["env"], x["vision"], x.get("walk")
            name, args = get_call(r)
            w.writerow([r["id"], r["category"], r["rule"], p["name"], "예" if p["sleeping"] else "",
                        p["satiety"], p["happiness"], p["energy"], e["temp"], e["humidity"], x["event"],
                        f"{v['food']}/{v['conf']}" if x["event"] == "food_seen" else "",
                        x["user"] if x["user"] is not None else "",
                        f"{wk['campus_minutes']}분/{','.join(wk['places'])}/+{wk['hp_gain']}" if wk else "",
                        name or "(호출 없음)", json.dumps(args, ensure_ascii=False) if args else "",
                        r["messages"][2]["content"], "", ""])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--review")
    a = ap.parse_args()
    recs = load(a.path)
    errors = check(recs)
    from collections import Counter
    print(f"{len(recs)}건 검사 → 오류 {len(errors)}건")
    for e in errors[:50]:
        print("  " + e)
    print("카테고리별:", dict(Counter(r["category"] for r in recs)))
    if a.review:
        write_review(recs, a.review)
        print(f"검수용 표 저장: {a.review}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
