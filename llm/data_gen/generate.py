"""Function Calling 학습 데이터 생성 — 정답은 rules.decide(), 문장은 phrases.py.

사용법:
    python generate.py --out ../data/dataset.jsonl            # 본 데이터 1500건 (--total로 변경)
    python generate.py --pilot --out ../data/pilot_50.jsonl   # 파일럿 50건 (규칙마다 최소 1건)
    python generate.py --seed 7 ...                           # 다른 조합으로 다시 생성

출력 한 줄 = {"id", "category", "rule", "intent", "pair_id", "group", "messages": [system, user, assistant], "tools"}
- user 내용은 interface.md 3장의 LLM 입력 JSON (문자열)
- assistant는 대사(content) + tool_calls(0~1개). 표준 messages+tools 형식이라 Qwen3·FunctionGemma 템플릿 모두 사용 가능
"""
import argparse
import copy
import json
import random
from pathlib import Path

from phrases import (CHAR_LINES, CHAT, CHAT_NYANGI, FOOD_TEXT, LINES, NO_TAIL, POSITIVE, TAILS, UTTER, josa,
                     sleep_talk)
from rules import (CHARACTERS, FOOD_KO, FOODS, PLACE_KO, decide, walk_hp_gain)

SYSTEM = ("너는 한성대 마스코트 다마고치 '부디버디'의 두뇌다. 사용자 메시지는 게임 상황 JSON이다. "
          "캐릭터의 성격·상태·주변 환경을 보고 필요할 때만 함수 하나를 호출하고, "
          "캐릭터 말투로 왜 그렇게 했는지 한국어 1~2문장으로 말한다.")

TOOLS = [
    {"type": "function", "function": {"name": "feed", "description": "인식된 음식을 먹는다",
     "parameters": {"type": "object", "properties": {"food": {"type": "string", "enum": FOODS}}, "required": ["food"]}}},
    {"type": "function", "function": {"name": "react",
     "description": "도트 애니메이션, LED, 효과음으로 감정을 표현한다 (거절, 투정, 기쁨, 놀기 등)",
     "parameters": {"type": "object", "properties": {
         "emotion": {"type": "string", "enum": ["happy", "refuse", "play", "hungry", "idle"]},
         "led": {"type": "string", "enum": ["red", "green", "blue", "yellow", "cyan", "purple", "white", "off"]},
         "pattern": {"type": "string", "enum": ["on", "slow", "fast"]},
         "sound": {"type": "string", "enum": ["happy", "refuse", "warn", "none"]}},
         "required": ["emotion", "led", "pattern", "sound"]}}},
    {"type": "function", "function": {"name": "set_sleep", "description": "잠들거나 깬다 ('이제 자자', '일어나')",
     "parameters": {"type": "object", "properties": {"on": {"type": "boolean"}}, "required": ["on"]}}},
    {"type": "function", "function": {"name": "get_status",
     "description": "현재 상태를 말한다. '기분 어때?' 같은 질문에만 쓴다",
     "parameters": {"type": "object", "properties": {}}}},
]

# 기획안 4.2 카테고리 × 규칙별 건수 (작업일지 4장)
QUOTAS = {
    "음식 인식 후 먹기": {"F8": 50, "F9": 70},
    "조건부 거절": {"F5": 40, "F6": 40, "F7": 30},
    "자연어 명령": {"U1": 18, "U2": 10, "U3": 18, "U4": 10, "U6": 18, "U7": 12, "U8": 10, "U9": 14, "U10": 10},
    "환경 반응": {"E1": 5, "E2": 10, "E3": 10, "E4": 10, "E5": 10, "E6": 10,
               "T1": 4, "T2": 8, "T3": 6, "T4": 4, "T5": 3},
    "흔들기·산책 복귀": {"S1": 10, "S2": 10, "S3": 8, "S4": 8, "S5": 10, "S6": 8, "W1": 10, "W2": 10, "W3": 6},
    "상태 질문": {"U5": 40},
    "잡담 (호출 없음)": {"U11": 60},
    "비정상 입력": {"F1": 16, "F2": 10, "F3": 10, "F4": 12, "U12": 12},
}

EVENT_OF = {"F": "food_seen", "U": "user_command", "S": "shake", "E": "env_change", "W": "walk_return", "T": "tick"}
INTENT_OF = {"U1": "sleep", "U2": "sleep", "U3": "wake", "U4": "wake", "U5": "status", "U6": "play", "U7": "play",
             "U9": "praise", "U10": "food_text", "U11": "chat", "U12": "nonsense"}

# 성격만 바꿔 정답이 갈리는 쌍을 만들 규칙
PAIRABLE = {"F1", "F6", "F7", "F8", "F9", "S1", "S2", "S5", "S6"}


def pet_state(rng, char):
    c = CHARACTERS[char]
    return {"pet_id": 1, "name": c["name"], "character": char, "adult": True,
            "traits": dict(c["traits"]), "likes": list(c["likes"]), "dislikes": list(c["dislikes"]),
            "satiety": rng.randint(0, 100), "happiness": rng.randint(0, 100), "energy": rng.randint(0, 100),
            "intimacy": rng.randint(0, 100), "sleeping": rng.random() < 0.3}


def env_state(rng):
    band = rng.choice(["comfort", "comfort", "hot", "humid", "hot_humid", "cold"])
    t = {"comfort": (18, 27), "hot": (30, 34), "humid": (20, 27), "hot_humid": (30, 34), "cold": (8, 15)}[band]
    h = {"comfort": (35, 69), "hot": (35, 69), "humid": (70, 92), "hot_humid": (70, 92), "cold": (30, 60)}[band]
    return {"temp": rng.randint(*t), "humidity": rng.randint(*h)}


def make_input(rng, rule, char):
    ev = EVENT_OF[rule[0]]
    x = {"event_id": "", "event": ev, "vision": {"food": None, "conf": 0.0, "person": rng.random() < 0.9},
         "env": env_state(rng), "shake": ev == "shake", "walk": None, "pet": pet_state(rng, char), "user": None}
    if ev == "food_seen":
        r = rng.random()
        if rule == "F2" or (rule == "F1" and r < 0.1):
            food, conf = None, 0.0
        elif rule == "F3":
            food, conf = "multiple", round(rng.uniform(0.5, 0.95), 2)
        else:
            food = rng.choice(FOODS)
            conf = round(rng.uniform(0.25, 0.49), 2) if rule == "F4" else round(rng.uniform(0.55, 0.98), 2)
        x["vision"] = {"food": food, "conf": conf, "person": True}
    elif ev == "user_command":
        intent = INTENT_OF.get(rule) or rng.choice(["play", "praise"])  # U8
        x["_intent"] = intent
        if intent == "food_text":
            text, mentioned = rng.choice(FOOD_TEXT)
            x["_mentioned"] = mentioned
        elif intent == "chat":
            text, replies = rng.choice(CHAT)
            x["_replies"] = replies
        else:
            text = rng.choice(UTTER[intent])
        x["user"] = text
    elif ev == "walk_return":
        if rule == "W3":
            minutes, places = 0, []
        else:
            minutes = rng.randint(3, 35)
            pool = ["statue", "spot2", "spot3"]
            places = rng.sample(pool, rng.randint(0, 3))
        x["pet"]["sleeping"] = False
        # pet.energy는 정산 '전' 체력. 가끔 100(이미 가득)으로 둬서 정상 산책인데 회복 0인 경우도 넣는다
        x["pet"]["energy"] = 100 if (rule != "W3" and rng.random() < 0.3) else rng.randint(0, 85)
        x["walk"] = {"session_id": f"{rng.randrange(0x10000):04x}", "campus_minutes": minutes, "places": places,
                     "hp_gain": walk_hp_gain(minutes, places, x["pet"]["energy"])}
    # 규칙 맞추기 쉽게 상태 치우치기
    if rule in ("F1", "U2", "U3", "U8", "S1", "S2", "E1", "T1"):
        x["pet"]["sleeping"] = True
    elif rule in ("F5", "F6", "F7", "F8", "F9"):
        # 식탐 50 이상은 자다가도 깨서 판단 (규칙표 F1). 약 20%는 자는 중에 음식을 본 경우로
        x["pet"]["sleeping"] = x["pet"]["traits"]["appetite"] >= 50 and rng.random() < 0.2
    elif rule in ("U1", "U4", "U6", "U7", "U9", "S3", "S4", "S5", "S6", "E2", "E3", "E4", "E5", "E6", "T2", "T3", "T4", "T5"):
        x["pet"]["sleeping"] = False
    if rule in ("U7", "S3", "T3"):
        x["pet"]["energy"] = rng.randint(0, 19)
    if rule == "T2":
        x["pet"]["satiety"] = rng.randint(0, 29)
    if rule in ("F6",):
        x["pet"]["satiety"] = rng.randint(75, 100)
    if rule in ("F8", "F9", "F7"):
        x["pet"]["satiety"] = rng.randint(0, 75)
    if rule in ("E2", "E3", "F7", "S4"):
        x["env"] = {"temp": rng.randint(30, 34), "humidity": rng.randint(70, 92) if rule == "E2" else rng.randint(35, 69)}
    if rule == "E4":
        x["env"] = {"temp": rng.randint(20, 28), "humidity": rng.randint(70, 92)}
    if rule == "E5":
        x["env"] = {"temp": rng.randint(8, 15), "humidity": rng.randint(30, 60)}
    if rule == "E6":
        x["env"] = {"temp": rng.randint(18, 27), "humidity": rng.randint(35, 69)}
    # 조건 충돌: 우선순위가 높은 규칙이 이기는 예시를 일부러 섞는다 (검수 문서 7장)
    if rng.random() < 0.3:
        if rule == "T2":
            x["pet"]["energy"] = rng.randint(0, 19)            # 배고픔 + 지침 → 배고픔 우선
        elif rule == "F5":
            x["pet"]["satiety"] = rng.randint(85, 100)         # 배부름 + 싫어하는 음식 → 싫어하는 음식 우선
        elif rule == "F6":
            x["env"] = {"temp": rng.randint(30, 34), "humidity": rng.randint(35, 69)}  # 배부름 + 더위 → 배부름 우선
        elif rule == "S3":
            x["env"] = {"temp": rng.randint(30, 34), "humidity": rng.randint(35, 69)}  # 지침 + 더위 → 지침 우선
        elif rule == "E4":
            x["env"] = {"temp": rng.randint(8, 15), "humidity": rng.randint(70, 92)}   # 추움 + 습함 → 습함 우선
        elif rule == "E1":
            x["env"] = {"temp": rng.randint(30, 34), "humidity": rng.randint(70, 92)}  # 자는 중 + 덥고 습함 → 수면 우선
        elif rule == "F1":
            x["vision"] = rng.choice([{"food": None, "conf": 0.0, "person": True},
                                      {"food": rng.choice(FOODS), "conf": round(rng.uniform(0.25, 0.45), 2), "person": True}])
    return x


BOUNDARY_RATE = 0.33  # 전체의 약 20~25%를 기준값 근처 예시로


def nudge_boundary(rng, x, rule):
    """판단 기준값(배부름 기준, 30°C, 습도 70%, 체력·포만·행복 30/20, 신뢰도 0.5) 근처로 값을 옮긴다.
    정답은 sample()이 rules.decide()로 다시 확인하므로 경계 양쪽 예시가 모두 생긴다."""
    from rules import full_threshold
    pet, env = x["pet"], x["env"]
    opts = []
    if rule[0] == "F" and x["vision"]["food"] in FOODS:
        food = x["vision"]["food"]
        thr = full_threshold(pet["traits"]["appetite"], food in pet["likes"])
        opts.append(lambda: pet.update(satiety=max(0, min(100, int(thr) + rng.randint(-4, 3)))))
        opts.append(lambda: env.update(temp=rng.randint(28, 31)))
        opts.append(lambda: x["vision"].update(conf=round(rng.uniform(0.45, 0.58), 2)))
    if rule in ("U6", "U7", "S3", "S4", "S5", "S6", "T3"):
        opts.append(lambda: pet.update(energy=rng.randint(17, 22)))
    if rule in ("S3", "S4", "S5", "S6", "E2", "E3", "E4", "E6"):
        opts.append(lambda: env.update(temp=rng.randint(28, 31)))
    if rule in ("E2", "E3", "E4", "E6"):
        opts.append(lambda: env.update(humidity=rng.randint(67, 72)))
    if rule in ("E5", "E6"):
        opts.append(lambda: env.update(temp=rng.randint(14, 17)))
    if rule in ("T2", "T3", "T4", "T5"):
        opts.append(lambda: pet.update(satiety=rng.randint(27, 32)))
        opts.append(lambda: pet.update(happiness=rng.randint(27, 32)))
        opts.append(lambda: pet.update(energy=rng.randint(17, 22)))
    if opts:
        rng.choice(opts)()
        return True
    return False


def summary(pet):
    if pet["satiety"] < 30:
        return "배가 좀 고파."
    if pet["energy"] < 20:
        return "좀 피곤해."
    if pet["happiness"] < 30:
        return "조금 심심해."
    return "컨디션 좋아!"


def dialog(rng, rule, x):
    pet, char = x["pet"], x["pet"]["character"]
    grumpy = pet["traits"]["grumpy"] >= 60
    key = rule
    asleep = pet["sleeping"]
    satiety = pet["satiety"]
    if x["event"] == "food_seen" and asleep and rule in ("F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9"):
        key = rule + "_woke"                     # 식탐 50 이상: 자다가 깨서 반응
    elif rule in ("F8", "F9") and satiety >= 70:
        key = rule + "_full"                     # 배는 부르지만 먹는 경우: 출출하다는 말 금지
    elif rule in ("W1", "W2") and x["walk"]["hp_gain"] == 0:
        key = rule + "_full"                     # 체력이 이미 가득
    elif rule == "U10" and asleep:
        key = "U10_sleep"
    elif rule == "U12" and asleep:
        key = "U12_sleep"
    elif rule == "U3" and grumpy:
        key = "U3_grumpy"
    elif rule == "U9" and grumpy:
        key = "U9_grumpy"
    elif rule == "U5" and pet["sleeping"]:
        key = "U5_sleep"
    elif rule == "U10" and x.get("_mentioned") is None:
        key = "U10_none"
    elif rule == "W2" and not x["walk"]["places"]:
        key = "W2_noplace"

    if rule == "U11":
        pool = x["_replies"]
        if char == "nyangi" and x["user"] in CHAT_NYANGI and rng.random() < 0.6:
            pool = CHAT_NYANGI[x["user"]]
        text, word = rng.choice(pool), pet["name"]
        if asleep:
            text = sleep_talk(josa(text.replace("{name}", pet["name"]), pet["name"]))
            key = "U11_sleep"                    # 자는 중 잡담은 잠꼬대로
    else:
        pool = LINES[key]
        own = CHAR_LINES.get(char, {}).get(key)
        if own and rng.random() < 0.6:
            pool = own
        text = rng.choice(pool)
        food = x["vision"]["food"] if x["event"] == "food_seen" else x.get("_mentioned")
        word = FOOD_KO.get(food, "")
    if x.get("walk"):
        w = x["walk"]
        text = text.replace("{minutes}", str(w["campus_minutes"])).replace("{hp}", str(w["hp_gain"]))
        text = text.replace("{places}", ", ".join(PLACE_KO[p] for p in w["places"]))
    text = (text.replace("{food}", word).replace("{name}", pet["name"])
                .replace("{satiety}", str(pet["satiety"])).replace("{happiness}", str(pet["happiness"]))
                .replace("{energy}", str(pet["energy"])).replace("{summary}", summary(pet)))
    text = josa(text, word or pet["name"]).strip()
    if text and key not in NO_TAIL:
        good, bad = TAILS[char]
        text = text.rstrip(".!") + " " + rng.choice(good if rule in POSITIVE else bad)
    return text


def to_record(x, rule, call, category, rng, idx, pair_id):
    x = copy.deepcopy(x)
    x["event_id"] = f"e{idx:04d}"
    text = dialog(rng, rule, x)
    meta_intent = x.pop("_intent", None)
    boundary = x.pop("_boundary", False)
    x.pop("_mentioned", None)
    x.pop("_replies", None)
    assistant = {"role": "assistant", "content": text}
    if call:
        assistant["tool_calls"] = [{"type": "function", "function": {"name": call["name"], "arguments": call["arguments"]}}]
    # 같은 사용자 문장은 한쪽에만 (쌍둥이는 같은 문장을 쓰므로 함께 묶임), 나머지는 쌍 단위로
    group = f"u:{x['user']}" if x["event"] == "user_command" else (pair_id or f"d{idx:04d}")
    return {"id": f"d{idx:04d}", "category": category, "rule": rule, "intent": meta_intent, "pair_id": pair_id,
            "group": group, "boundary": boundary,
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": json.dumps(x, ensure_ascii=False)},
                         assistant],
            "tools": TOOLS}


def sample(rng, rule, char=None, tries=5000):
    want_boundary = rng.random() < BOUNDARY_RATE
    for _ in range(tries):
        c = char or rng.choice(list(CHARACTERS))
        x = make_input(rng, rule, c)
        x["_boundary"] = nudge_boundary(rng, x, rule) if want_boundary else False
        got, call = decide(x)
        if got == rule:
            return x, call
    raise RuntimeError(f"{rule} 조건을 만족하는 입력을 못 만듦")


MIN_PER_RULE = 26  # 분할 후 학습용으로 규칙당 15건 이상 남도록


def scaled_quotas(total):
    """기획안 카테고리 비율을 유지하면서 total건으로 늘리고, 규칙마다 최소 MIN_PER_RULE건 보장"""
    base = sum(q for rules in QUOTAS.values() for q in rules.values())
    out = {cat: {r: max(MIN_PER_RULE, round(q * total / base)) for r, q in rules.items()} for cat, rules in QUOTAS.items()}
    flat = lambda: [(cat, r) for cat in out for r in out[cat]]
    diff = total - sum(out[c][r] for c, r in flat())
    while diff != 0:
        step = 1 if diff > 0 else -1
        cands = [(c, r) for c, r in flat() if step > 0 or out[c][r] > MIN_PER_RULE]
        c, r = max(cands, key=lambda t: out[t[0]][t[1]])
        out[c][r] += step
        diff -= step
    return out


def pilot_quotas(n=50):
    flat = [(cat, r, q) for cat, rules in QUOTAS.items() for r, q in rules.items()]
    total = sum(q for _, _, q in flat)
    out = {cat: {} for cat in QUOTAS}
    for cat, r, q in flat:
        out[cat][r] = 1
    extra = n - len(flat)
    for cat, r, q in sorted(flat, key=lambda t: -t[2])[:max(0, extra)]:
        out[cat][r] += 1
    return out


CONTRAST_RATE = 0.15  # 기준값 바로 양쪽(29/30°C 등)만 다른 대조 쌍을 만들 확률


def contrast_twin(rng, x, rule):
    """한 가지 값만 기준선 반대편으로 옮긴 쌍둥이 입력을 만든다 (검수 문서 7장 경계값 쌍).
    x도 기준선 바로 옆 값으로 맞춘 뒤 (x, y)를 돌려준다. 해당 규칙에 쓸 기준이 없으면 None."""
    from rules import full_threshold
    pet, env = x["pet"], x["env"]
    cands = []
    if rule[0] == "F" and x["vision"]["food"] in FOODS:
        thr = int(full_threshold(pet["traits"]["appetite"], x["vision"]["food"] in pet["likes"]))
        if thr <= 100:
            cands.append(("pet", "satiety", thr - 1, thr))
        cands.append(("env", "temp", 29, 30))
        cands.append(("vision", "conf", 0.49, 0.5))
    if rule in ("U6", "U7", "S3", "S4", "S5", "S6", "T3"):
        cands.append(("pet", "energy", 19, 20))
    if rule in ("S3", "S4", "S5", "S6", "E3", "E6", "E2"):
        cands.append(("env", "temp", 29, 30))
    if rule in ("E2", "E4", "E6", "E3"):
        cands.append(("env", "humidity", 69, 70))
    if rule in ("E5", "E6"):
        cands.append(("env", "temp", 16, 15))
    if rule in ("T2", "T5", "T3", "T4"):
        cands += [("pet", "satiety", 29, 30), ("pet", "happiness", 29, 30), ("pet", "energy", 19, 20)]
    if not cands:
        return None
    where, key, a, b = rng.choice(cands)
    if rng.random() < 0.5:
        a, b = b, a
    y = copy.deepcopy(x)
    x[where][key] = a
    y[where][key] = b
    return x, y


def generate(quotas, seed):
    rng = random.Random(seed)
    rule_cat = {r: cat for cat, rules in quotas.items() for r in rules}
    remaining = {r: q for rules in quotas.values() for r, q in rules.items()}  # 전체 규칙 남은 건수
    records, idx, pair_n = [], 1, 0

    def add(x, rule, call, pid):
        nonlocal idx
        records.append(to_record(x, rule, call, rule_cat[rule], rng, idx, pid))
        idx += 1
        remaining[rule] -= 1

    for category, rules in quotas.items():
        for rule in list(rules):
            while remaining[rule] > 0:
                x, call = sample(rng, rule)
                pair = None
                # 1) 경계값 대조 쌍: 값 하나만 기준선 반대편으로 옮겨 정답이 바뀌면 둘 다 넣는다
                if rng.random() < CONTRAST_RATE:
                    tw = contrast_twin(rng, copy.deepcopy(x), rule)
                    if tw:
                        x2, y = tw
                        r1, c1 = decide(x2)
                        r2, c2 = decide(y)
                        if r1 == rule and r2 != rule and remaining.get(r2, 0) > 0:
                            x, call = x2, c1
                            x["_boundary"] = True
                            y["_boundary"] = True
                            pair = (y, r2, c2, "c")
                # 2) 성격 쌍: 같은 상태에서 캐릭터만 바꿔 정답이 다른 규칙으로 바뀌면 함께 넣는다
                if pair is None and rule in PAIRABLE and rng.random() < 0.3:
                    for other in CHARACTERS:
                        if other == x["pet"]["character"]:
                            continue
                        y = copy.deepcopy(x)
                        y["pet"].update({k: copy.deepcopy(v) for k, v in pet_state(rng, other).items()
                                         if k in ("name", "character", "traits", "likes", "dislikes")})
                        r2, c2 = decide(y)
                        if r2 != rule and remaining.get(r2, 0) > 0:
                            pair = (y, r2, c2, "p")
                            break
                pid = None
                if pair:
                    pair_n += 1
                    pid = f"{pair[3]}{pair_n:03d}"
                add(x, rule, call, pid)
                if pair:
                    add(pair[0], pair[1], pair[2], pid)
    return records


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--pilot", action="store_true")
    ap.add_argument("--seed", type=int, default=12)
    ap.add_argument("--total", type=int, default=1500, help="본 데이터 건수 (기본 1500)")
    a = ap.parse_args()
    quotas = pilot_quotas() if a.pilot else scaled_quotas(a.total)
    recs = generate(quotas, a.seed + (1000 if a.pilot else 0))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    pairs = {r["pair_id"] for r in recs if r["pair_id"]}
    print(f"{len(recs)}건 저장: {a.out} (성격 쌍 {sum(p.startswith('p') for p in pairs)}개, "
          f"경계값 대조 쌍 {sum(p.startswith('c') for p in pairs)}개)")


if __name__ == "__main__":
    main()
