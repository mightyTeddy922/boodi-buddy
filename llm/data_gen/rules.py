"""판단 규칙표 v1.0 (장수정_작업일지 3장) — 정답 함수는 전부 이 파일의 decide()가 정한다.

규칙을 바꾸면 이 파일만 고치고 generate.py / check.py를 다시 돌린다.
"""

FOODS = ["banana", "apple", "orange", "broccoli", "carrot"]
FOOD_KO = {"banana": "바나나", "apple": "사과", "orange": "오렌지", "broccoli": "브로콜리", "carrot": "당근"}

CHARACTERS = {
    "boogi": {"name": "상상부기", "traits": {"appetite": 80, "active": 30, "grumpy": 20},
              "likes": ["banana"], "dislikes": ["broccoli"]},
    "nyangi": {"name": "한성냥이", "traits": {"appetite": 40, "active": 60, "grumpy": 80},
               "likes": ["apple"], "dislikes": ["carrot"]},
    "sangjji": {"name": "상찌", "traits": {"appetite": 50, "active": 90, "grumpy": 30},
                "likes": ["broccoli", "carrot"], "dislikes": ["orange"]},
}

PLACE_KO = {"statue": "상상부기 동상", "spot2": "두 번째 지점", "spot3": "세 번째 지점"}

# ---- 3.1 기준값 ----
HUNGRY_BELOW = 30
TIRED_BELOW = 20
SULKY_BELOW = 30
HIGH_TRAIT = 60
WAKE_TO_EAT_APPETITE = 50
HOT_TEMP = 30
HUMID = 70
COLD_TEMP = 15
LOW_CONF = 0.5


def full_threshold(appetite: int, liked: bool) -> float:
    """배부름 기준 = 60 + 식탐 × 0.5 (좋아하는 음식이면 +10)"""
    return 60 + appetite * 0.5 + (10 if liked else 0)


def env_flags(env: dict) -> dict:
    t, h = env["temp"], env["humidity"]
    return {"hot": t >= HOT_TEMP, "humid": h >= HUMID, "cold": t <= COLD_TEMP}


def react(emotion, led, pattern, sound):
    return {"name": "react", "arguments": {"emotion": emotion, "led": led, "pattern": pattern, "sound": sound}}


def call(name, **args):
    return {"name": name, "arguments": args}


def decide(x: dict):
    """입력 JSON → (규칙 번호, 정답 함수 호출 또는 None). 위에서부터 처음 맞는 규칙."""
    ev, pet, env = x["event"], x["pet"], x["env"]
    tr, asleep = pet["traits"], pet["sleeping"]
    f = env_flags(env)

    if ev == "food_seen":
        v = x["vision"]
        food = v["food"]
        if asleep and tr["appetite"] < WAKE_TO_EAT_APPETITE:
            return "F1", None
        if food is None:
            return "F2", None
        if food == "multiple":
            return "F3", None
        if v["conf"] < LOW_CONF:
            return "F4", None
        if food in pet["dislikes"]:
            return "F5", react("refuse", "red", "fast", "refuse")
        if pet["satiety"] >= full_threshold(tr["appetite"], food in pet["likes"]):
            return "F6", react("refuse", "green", "slow", "refuse")
        if f["hot"] and tr["appetite"] < 70:
            return "F7", react("refuse", "yellow", "slow", "warn")
        if food in pet["likes"]:
            return "F8", call("feed", food=food)
        return "F9", call("feed", food=food)

    if ev == "user_command":
        intent = x["_intent"]  # 생성기 내부 표시 (모델 입력에서는 제거됨)
        if intent == "sleep":
            return ("U2", None) if asleep else ("U1", call("set_sleep", on=True))
        if intent == "wake":
            return ("U3", call("set_sleep", on=False)) if asleep else ("U4", None)
        if intent == "status":
            return "U5", call("get_status")
        if intent in ("play", "praise") and asleep:
            return "U8", None
        if intent == "play":
            if pet["energy"] >= TIRED_BELOW:
                return "U6", react("play", "purple", "fast", "happy")
            return "U7", react("refuse", "blue", "slow", "none")
        if intent == "praise":
            return "U9", react("happy", "green", "slow", "happy")
        if intent == "food_text":
            return "U10", None
        if intent == "chat":
            return "U11", None
        return "U12", None

    if ev == "shake":
        if asleep:
            if tr["grumpy"] >= HIGH_TRAIT:
                return "S1", react("refuse", "red", "fast", "refuse")
            return "S2", call("set_sleep", on=False)
        if pet["energy"] < TIRED_BELOW:
            return "S3", react("refuse", "blue", "slow", "none")
        if f["hot"]:
            return "S4", react("refuse", "yellow", "slow", "warn")
        if tr["active"] >= HIGH_TRAIT:
            return "S5", react("play", "purple", "fast", "happy")
        return "S6", react("happy", "green", "slow", "happy")

    if ev == "env_change":
        if asleep:
            return "E1", None
        if f["hot"] and f["humid"]:
            return "E2", react("refuse", "yellow", "fast", "warn")
        if f["hot"]:
            return "E3", react("refuse", "yellow", "slow", "warn")
        if f["humid"]:
            return "E4", react("refuse", "cyan", "slow", "warn")
        if f["cold"]:
            return "E5", react("refuse", "blue", "slow", "warn")
        return "E6", react("happy", "green", "slow", "none")

    if ev == "walk_return":
        w = x["walk"]
        # 유효한 교내 산책이 없을 때만 W3. 체력이 이미 100이라 회복량이 0이어도 산책 자체는 W1/W2로 반응한다
        if w["campus_minutes"] <= 0 and not w["places"]:
            return "W3", None
        if "statue" in w["places"]:
            return "W1", react("happy", "green", "fast", "happy")
        return "W2", react("happy", "green", "slow", "happy")

    if ev == "tick":
        if asleep:
            return "T1", None
        if pet["satiety"] < HUNGRY_BELOW:
            return "T2", react("hungry", "red", "slow", "none")
        if pet["energy"] < TIRED_BELOW:
            return "T3", call("set_sleep", on=True)
        if pet["happiness"] < SULKY_BELOW:
            return "T4", react("refuse", "red", "slow", "none")
        return "T5", None

    raise ValueError(f"알 수 없는 이벤트: {ev}")


def walk_hp_gain(campus_minutes: int, places: list, energy: int) -> int:
    """기획안 2.3: 분 × 1 + 지점 수 × 5 + 동상 10, 한 번에 최대 40, 체력 100 초과 불가"""
    raw = campus_minutes + 5 * len(places) + (10 if "statue" in places else 0)
    return max(0, min(40, raw, 100 - energy))
