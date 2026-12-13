"""부디버디 LLM 응답 검증·보정 (guard). exp01·exp03 모두에서 쓴다.

LLM이 함수를 고르는 구조는 그대로 두고, 고른 결과가 게임 규칙에 어긋날 때만 고친다.
- 판단 규칙은 새로 쓰지 않고 llm/data_gen/rules.py의 decide()를 그대로 쓴다 (학습 정답과 같은 코드).
- user_command는 사용자 의도를 코드가 알 수 없으므로 decide()를 쓰지 않는다. 형식·허용 함수·명백한 상태 위반만 막는다.
- 함수를 고치면 대사도 그 규칙에 맞는 검수 대사(fallback_lines.json)로 바꾼다. LLM을 다시 부르지 않는다.
- 모델의 원래 출력(predicted_*)은 따로 남긴다. 보정 결과로 모델 정확도를 계산하지 않는다.

사용:
    from llm.guard import Guard
    guard = Guard(model_version="exp03")
    rec = guard.check(situation, calls, text, input_issues=issues, latency_ms=812)
    rec["executed_call"]   # 실행 '예정' 함수 {"name", "arguments"} 또는 None (guard의 결정, 실행 성공 여부 아님)
    rec["executed_text"]   # 실행이 모두 성공했을 때 보여 줄 대사 ("" 이면 표시 안 함)
    rec["wake_before"]     # True면 명령 전에 A,idle로 깨운다. ACK 성공 뒤에만 sleeping=false (interface 3.2)
    rec["planned_actions"]   # 실행 예정 순서 ["wake", "call"] 중 해당하는 것
    rec["execution_status"]  # "pending"(실행할 것 있음) / "none" → 실행 뒤 runtime.execute()가 "acked"/"failed"로 바꿈
    rec["execution_results"] # {"wake": None|"acked"|"failed", "call": None|"acked"|"failed"|"skipped"}
    rec["output_text"]       # 실제로 출력한 대사 (execute() 뒤에 채워짐, 실행 실패면 "")

대사 검사는 키워드·정규식 방식이라 한계가 있다. 명백한 모순(먹으면서 '안 먹을래', 재우면서 '놀자!', 다른 음식 이름,
틀린 수치, 다른 캐릭터 어미, 실제 날씨·배고픔과 반대인 표현)만 잡고, 문장의 의미 전체를 이해해 판단하지는 않는다.

검증 모드 (Guard(mode=...))
- strict  : 기존 방식. 규칙 이벤트에서 rules.decide()의 정답과 다르면 정답으로 바꾼다.
            Dataset v3 시스템 평가(규칙 준수율 92.7%)는 이 모드 결과다. 재현·비교 실험용.
- validate: 실제 배포용. 모델의 판단이 실행 가능하면 규칙 정답과 달라도 그대로 둔다.
            형식·허용 함수, 인식 음식과 feed 인자, 미검출·복수·저신뢰 음식, 게임 규칙상 먹을 수 없는 조건
            (배부름·비선호 음식·더위·식탐 낮은 수면), 수면 중 반응, 상태 모순(이미 자는데 재우기)만 막는다.
            서버 오류·출력 오류면 규칙으로 대신 판단하지 않고 아무것도 실행하지 않는다 (llm_failed=True).
            규칙과 다르지만 허용한 경우 correction_reason에 rule_mismatch_allowed를 남긴다.

validation_status
- accepted : 모델 출력이 검증을 통과해 그대로 실행 (함수 호출 있음)
- no_call  : 함수를 부르지 않는 것이 맞고 모델도 부르지 않음
- corrected: 모델의 함수·인자·대사 중 하나 이상을 고침
- fallback : 입력 오류, 서버 오류, 형식 오류 등으로 대체 처리
"""
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "data_gen"))
import rules  # noqa: E402  (학습 정답을 만든 규칙 코드)
try:
    from . import thresholds as T
    from .hints import sanitize
except ImportError:
    import thresholds as T
    from hints import sanitize

TOOLS = json.load(open(os.path.join(HERE, "llm_tools.json"), encoding="utf-8"))
SCHEMA = {t["function"]["name"]: t["function"]["parameters"] for t in TOOLS}
POOL = json.load(open(os.path.join(HERE, "fallback_lines.json"), encoding="utf-8"))["lines"]
T.check_same_as_rules(rules)

# 이벤트별 허용 함수 (None = 호출 없음). rules.py가 낼 수 있는 함수와 같다.
ALLOWED = {
    "food_seen": {"feed", "react", None},
    "user_command": {"set_sleep", "react", "get_status", None},
    "env_change": {"react", None},
    "tick": {"react", "set_sleep", None},
    "shake": {"react", "set_sleep", None},
    "walk_return": {"react", None},
}
# 규칙 판단에 꼭 필요한 입력: rules.decide()가 읽는 모든 값 (decide는 모든 이벤트에서 온도·습도를 먼저 읽는다)
_BASE = ["pet.sleeping", "pet.traits", "env.temp", "env.humidity"]
REQUIRED = {
    "food_seen": _BASE + ["pet.traits.appetite", "vision", "pet.likes", "pet.dislikes", "pet.satiety"],
    "env_change": _BASE,
    "tick": _BASE + ["pet.satiety", "pet.energy", "pet.happiness"],
    "shake": _BASE + ["pet.energy", "pet.traits.active", "pet.traits.grumpy"],
    "walk_return": _BASE + ["walk.campus_minutes", "walk.places", "walk.hp_gain", "pet.energy"],
    "user_command": ["pet.sleeping", "pet.energy"],
}
NO_TEXT_RULES = {"T1", "T5"}                     # 대사도 없는 규칙
FALLBACK_REACT = {"name": "react", "arguments": {"emotion": "idle", "led": "white", "pattern": "on", "sound": "none"}}
# user_command에서 react 인자 조합 (rules.py U6·U7·U9)
U_PLAY = rules.react("play", "purple", "fast", "happy")
U_TIRED = rules.react("refuse", "blue", "slow", "none")
U_PRAISE = rules.react("happy", "green", "slow", "happy")

FOOD_KO = {"banana": "바나나", "apple": "사과", "orange": "오렌지", "broccoli": "브로콜리", "carrot": "당근"}
TAIL = {"boogi": (r"부기[~!]", r"부기[.…]"), "nyangi": (r"(?<!그)냥[~!]", r"(?<!그)냥[.…]"),
        "sangjji": (r"찌[~!]", r"찌[.…]")}
ANY_TAIL = {c: re.compile(g + "|" + b) for c, (g, b) in TAIL.items()}
SLEEP_TALK = ("쿨", "음냐", "하암", "으음", "Zz", "zz", "꿈", "잘래", "잘 거")
EAT_WORDS = ("잘 먹을게", "맛있게 먹", "냠냠", "먹을래!", "잘 먹겠")
REFUSE_EAT_WORDS = ("안 먹", "못 먹", "먹기 싫", "안 먹을")
SLEEP_GO_WORDS = ("잘게", "잘래", "잘 거", "자자", "쿨쿨")
STILL_ASLEEP = re.compile(r"(?:아직|지금)\s*(?:자고\s*있|자는\s*중|잠들어\s*있)|자는데\s*왜\s*(?:아직\s*)?깨어\s*있")
WAKE_NOW = re.compile(r"일어났|깨어났|깼어|잘 잤|눈 떴|깼다|깼는데|(?<!내일 )(?<!이따 )(?<!나중에 )(?<!자고 )일어날게")
PLAY_NOW = re.compile(r"(?<!나중에 )(?<!내일 )(?<!이따 )(?<!다음에 )놀자[!~]")
# 실제 상황과 맞아야 하는 표현: (표현들, 조건 설명, 조건 함수(x) → True면 써도 됨)
SITUATION_WORDS = [
    (("더워", "덥", "더위", "땀"), "온도 ≥ 30", lambda x: _num(x, "env.temp", lambda v: v >= T.HOT_TEMP)),
    (("추워", "춥", "덜덜", "쌀쌀"), "온도 ≤ 15", lambda x: _num(x, "env.temp", lambda v: v <= T.COLD_TEMP)),
    (("습해", "습하", "눅눅", "습도가 높"), "습도 ≥ 70", lambda x: _num(x, "env.humidity", lambda v: v >= T.HUMID)),
    (("출출",), "포만 < 70", lambda x: _num(x, "pet.satiety", lambda v: v < 70)),
    (("배고프", "배고파", "배고픈"), "포만 < 30", lambda x: _num(x, "pet.satiety", lambda v: v < T.HUNGRY_BELOW)),
    (("배불", "빵빵", "배가 꽉", "배부르"), "포만 ≥ 60", lambda x: _num(x, "pet.satiety", lambda v: v >= 60)),
    (("체력이 부족",), "체력 < 20", lambda x: _num(x, "pet.energy", lambda v: v < T.TIRED_BELOW)),
    (("기운이 없",), "체력 < 20 또는 더움·배고픔", lambda x: _num(x, "pet.energy", lambda v: v < T.TIRED_BELOW)
        or _num(x, "env.temp", lambda v: v >= T.HOT_TEMP) or _num(x, "pet.satiety", lambda v: v < T.HUNGRY_BELOW)),
]
STATUS_LABELS = {"satiety": r"(?:포만감?|배는|배가)", "happiness": r"(?:행복도?|기분은|기분이)", "energy": r"(?:체력|힘은|힘이)"}


def _num(x, path, cond):
    v = _get(x, path)
    return isinstance(v, (int, float)) and not isinstance(v, bool) and cond(v)


NUMBER = r"(\d+(?:[.,]\d+)?)"                  # 숫자 전체 ('11.9'를 11로 읽지 않음)


def _as_int(tok):
    """'22' → 22, '11.9'·'1,000' 같은 정수가 아닌 표기는 문자열 그대로 (어떤 정수와도 같지 않게)"""
    return int(tok) if tok.isdigit() else tok


def status_numbers(text):
    """대사에서 항목별 숫자 추출: {"satiety": 22, ...} (라벨 바로 뒤 몇 글자 안의 숫자, 소수점까지 통째로)"""
    out = {}
    for k, lab in STATUS_LABELS.items():
        m = re.search(lab + r"[^0-9]{0,6}?" + NUMBER, text)
        if m:
            out[k] = _as_int(m.group(1))
    return out


def status_numbers_ok(text, pet):
    """상태 질문 대사의 포만감·행복도·체력 숫자가 항목별로 실제 값과 같은지 (guard·평가 공용)."""
    found = status_numbers(text)
    return all(found.get(k) == pet.get(k) for k in ("satiety", "happiness", "energy"))


def walk_numbers_ok(text, walk):
    """산책 대사의 'N점'(회복량)·'N분'(교내 시간)이 실제 값과 같은지. 회복량 > 0이면 'N점'이 있어야 한다."""
    pts = [_as_int(v) for v in re.findall(r"(?<![\d.,])" + NUMBER + r"점", text)]
    mins = [_as_int(v) for v in re.findall(r"(?<![\d.,])" + NUMBER + r"분", text)]
    hp, mn = walk.get("hp_gain"), walk.get("campus_minutes")
    if hp and hp not in pts:
        return False
    if any(v != hp for v in pts) or any(v != mn for v in mins):
        return False
    return True


def _affirmed(text, w):
    """w가 부정 없이 쓰였는지 ('배고프지 않아', '안 더워'는 부정)."""
    for m in re.finditer(re.escape(w), text):
        after, before = text[m.end():m.end() + 4], text[max(0, m.start() - 2):m.start()]
        if not (re.match(r"\S*지\s?않", after) or before.endswith("안 ")):
            return True
    return False


def situation_conflicts(text, x):
    """실제 상황과 반대인 표현 목록 (예: 9℃인데 '더워'). 부정형은 제외."""
    out = []
    for words, desc, ok in SITUATION_WORDS:
        if any(_affirmed(text, w) for w in words) and not ok(x):
            out.append(f"situation:{words[0]}({desc} 아님)")
    if x.get("event") == "tick":
        if _num(x, "pet.satiety", lambda v: v < T.HUNGRY_BELOW):
            # 배고픔 알림인데 음식을 거절하거나 이유가 불분명하면 검수 대사를 쓴다.
            cues = ("배고", "배가 고", "꼬르륵", "출출", "허기", "밥", "간식", "먹고 싶", "먹을 거")
            if not any(_affirmed(text, w) for w in cues) or "나중에 줘" in text:
                out.append("tick_hunger_unclear")
        elif _num(x, "pet.satiety", lambda v: v >= T.HUNGRY_BELOW):
            if any(_affirmed(text, w) for w in ("배가 고파", "배가 고프", "꼬르륵")):
                out.append("tick_not_hungry")
    return out


def _get(x, path):
    cur = x
    for p in path.split("."):
        if not isinstance(cur, dict) or p not in cur:
            return None
        cur = cur[p]
    return cur


def _mood(text, char):
    good, bad = TAIL[char]
    hits = [(m.end(), "good") for m in re.finditer(good, text)] + [(m.end(), "bad") for m in re.finditer(bad, text)]
    return max(hits)[1] if hits else None


def _expected_mood():
    """검수 대사에서 (규칙, 캐릭터)별 어미 기분이 90% 이상 한쪽이면 그 기분을 기대값으로."""
    from collections import Counter, defaultdict
    acc = defaultdict(Counter)
    for k, lines in POOL.items():
        rule, char = k.split("|")[:2]
        for t in lines:
            m = _mood(t, char)
            if m:
                acc[(rule, char)][m] += 1
    out = {}
    for k, c in acc.items():
        top, n = c.most_common(1)[0]
        if n / sum(c.values()) >= 0.9 and sum(c.values()) >= 3:
            out[k] = top
    return out


EXPECTED_MOOD = _expected_mood()


def _valid_call(c):
    """{"name", "arguments"} 형식·이름·인자 검사. 문제 있으면 사유 문자열."""
    if not isinstance(c, dict) or "name" not in c:
        return "bad_format"
    sch = SCHEMA.get(c["name"])
    if sch is None:
        return "unknown_function"
    args = c.get("arguments", {})
    if not isinstance(args, dict):
        return "bad_arguments"
    props = sch.get("properties", {})
    if set(args) - set(props) or set(sch.get("required", [])) - set(args):
        return "bad_arguments"
    for k, v in args.items():
        p = props[k]
        if "enum" in p and v not in p["enum"]:
            return "bad_arguments"
        if p.get("type") == "boolean" and not isinstance(v, bool):
            return "bad_arguments"
    return None


STATUS_FLAGS = [  # U5 대사에 붙일 상태 설명: (조건, 이어지는 꼴, 끝나는 꼴)
    (lambda x: _num(x, "pet.satiety", lambda v: v < T.HUNGRY_BELOW), "배고프고", "배고파"),
    (lambda x: _num(x, "pet.energy", lambda v: v < T.TIRED_BELOW), "기운이 없고", "기운이 없어"),
    (lambda x: _num(x, "pet.happiness", lambda v: v < T.SULKY_BELOW), "심심하고", "심심해"),
    (lambda x: _num(x, "env.temp", lambda v: v >= T.HOT_TEMP), "덥고", "더워"),
    (lambda x: _num(x, "env.humidity", lambda v: v >= T.HUMID), "습하고", "습해"),
    (lambda x: _num(x, "env.temp", lambda v: v <= T.COLD_TEMP), "춥고", "추워"),
]
U5_TAIL = {"boogi": ("부기~", "부기."), "nyangi": ("냥!", "냥."), "sangjji": ("찌!", "찌.")}


def status_line(x, rng):
    """U5(상태 질문) 대사를 실제 수치로 만든다. 상태 설명은 조건이 맞는 것만 붙인다."""
    pet = x["pet"]; char = pet.get("character")
    vals = {k: pet.get(k) for k in ("satiety", "happiness", "energy")}
    if None in vals.values():
        return ""
    parts = {"satiety": f"포만감은 {vals['satiety']}점", "happiness": f"행복도는 {vals['happiness']}점",
             "energy": f"체력은 {vals['energy']}점"}
    order = rng.choice([("satiety", "happiness", "energy"), ("energy", "satiety", "happiness")])
    nums = ", ".join(parts[k] for k in order)
    if pet.get("sleeping"):
        return f"음냐… {nums}이야… 쿨…"
    flags = [f for f in STATUS_FLAGS if f[0](x)][:2]
    good, bad = U5_TAIL.get(char, ("", ""))
    if flags:
        desc = " ".join(f[1] for f in flags[:-1]) + (" " if len(flags) > 1 else "") + flags[-1][2]
        return f"{nums}이야. {desc} {bad}".strip()
    return f"{nums}이야. 지금은 괜찮아 {good}".strip()



def _plan(rec):
    """실행 예정 동작과 실행 기록 칸을 채운다. 실제 성공 여부는 runtime.execute()가 ACK를 보고 채운다."""
    plan = (["wake"] if rec.get("wake_before") else []) + (["call"] if rec.get("executed_call") else [])
    rec["planned_actions"] = plan
    rec["execution_status"] = "pending" if plan else "none"
    rec["execution_results"] = {"wake": None, "call": None}
    rec["output_text"] = None
    return rec


MODES = ("strict", "validate")


class Guard:
    def at_capacity(self, situation):
        """실행 모드의 포만감 상한. strict는 기존 학습 자료 대조용이다."""
        return (self.mode == "validate" and situation.get("event") == "food_seen"
                and _get(situation, "pet.satiety") == T.RANGE_0_100[1])

    def __init__(self, model_version="exp03", seed=12, mode="strict"):
        if mode not in MODES:
            raise ValueError(f"guard mode는 {MODES} 중 하나여야 합니다: {mode}")
        self.model_version = model_version
        self.seed = seed
        self.mode = mode

    # ---------------- 대사 ----------------
    def line_fits(self, t, x, rule):
        """검수 대사를 지금 상황에 써도 되는지 (상황 표현·잠꼬대·동상 언급 확인)."""
        if situation_conflicts(t, x):
            return False
        if not x["pet"].get("sleeping") and any(w in t for w in ("쿨", "음냐")):
            return False
        if rule == "W2" and "동상" in t:
            return False
        return True

    def pick_line(self, rule, x, event_id=""):
        """규칙에 맞는 대사 하나 (숫자는 실제 값으로, 상황과 안 맞는 문장은 제외). 맞는 문장이 없으면 ''."""
        if rule is None or rule in NO_TEXT_RULES:
            return ""
        rng = random.Random(f"{self.seed}|{event_id}|{rule}")
        if rule == "U5":
            return status_line(x, rng)
        pet = x["pet"]; char = pet.get("character")
        asleep = int(bool(pet.get("sleeping")))
        if rule.startswith("F"):
            food = _get(x, "vision.food")
            keys = [f"{rule}|{char}|{asleep}|{food}", f"{rule}|{char}|0|{food}"]
            keys += [k for k in POOL if k.startswith(f"{rule}|{char}|{asleep}|")]
            if asleep:
                keys += [k for k in POOL if k.startswith(f"{rule}|{char}|0|")]
        elif rule.startswith("W"):
            flag = "hp0" if (_get(x, "walk.hp_gain") or 0) == 0 else "hp"
            keys = [f"{rule}|{char}|0|{flag}"] + [f"{r}|{char}|0|{flag}" for r in ("W1", "W2") if r != rule]
        else:
            keys = [f"{rule}|{char}|{asleep}"]
        vals = {"hp_gain": _get(x, "walk.hp_gain"), "campus_minutes": _get(x, "walk.campus_minutes")}
        for k in keys:
            cands = []
            for t in POOL.get(k, []):
                if rule.startswith("F") and not k.endswith(f"|{_get(x, 'vision.food')}") and any(v in t for v in FOOD_KO.values()):
                    continue
                filled = t
                for name, v in vals.items():
                    if "{" + name + "}" in filled:
                        filled = filled.replace("{" + name + "}", str(v)) if v is not None else None
                        if filled is None:
                            break
                if filled and self.line_fits(filled, x, rule):
                    cands.append(filled)
            if cands:
                return rng.choice(sorted(cands))
        return ""

    def text_problems(self, x, call, text, rule=None):
        """대사가 실제 동작·음식·상태·수치·말투와 명백히 어긋나는지 (키워드 방식, 한계 있음). 문제 목록."""
        p = []
        pet = x.get("pet") or {}
        char = pet.get("character")
        ev = x.get("event")
        if rule in NO_TEXT_RULES:
            return ["text_should_be_empty"] if text else []
        if not text:
            return ["text_missing"]
        if char in ANY_TAIL and any(ANY_TAIL[o].search(text) for o in ANY_TAIL if o != char):
            p.append("other_character_tail")
        name = call["name"] if call else None
        args = call["arguments"] if call else {}
        if ev == "food_seen":
            food = _get(x, "vision.food")
            if [v for k, v in FOOD_KO.items() if k != food and v in text]:
                p.append("wrong_food_in_text")
            if name == "feed" and any(w in text for w in REFUSE_EAT_WORDS):
                p.append("text_refuses_but_eats")
            if name != "feed" and any(w in text for w in EAT_WORDS):
                p.append("text_eats_but_no_feed")
        if name == "set_sleep" and args.get("on") is True and PLAY_NOW.search(text):
            p.append("text_plays_but_sleeps")
        if name == "set_sleep" and args.get("on") is True and WAKE_NOW.search(text):
            p.append("text_wakes_but_sleeps")
        if name == "set_sleep" and args.get("on") is False and STILL_ASLEEP.search(text):
            p.append("text_still_asleep_after_wake")
        if name == "react" and pet.get("sleeping") is False and WAKE_NOW.search(text):
            p.append("text_wakes_but_already_awake")
        if (name == "set_sleep" and args.get("on") is False or name == "react" and args.get("emotion") in ("play", "happy")) \
                and any(w in text for w in SLEEP_GO_WORDS):
            p.append("text_sleeps_but_awake_action")
        if name == "react" and args.get("emotion") == "refuse" and PLAY_NOW.search(text):
            p.append("text_plays_but_refuses")
        if name == "get_status" and not status_numbers_ok(text, pet):
            p.append("wrong_numbers")
        if ev == "walk_return" and rule in ("W1", "W2") and not walk_numbers_ok(text, x.get("walk") or {}):
            p.append("wrong_numbers")
        if rule == "W2" and "동상" in text:
            p.append("statue_not_visited")
        p.extend(situation_conflicts(text, x))
        if pet.get("sleeping") is True and (name is None or name == "get_status") and \
                not (ev == "food_seen" and rule not in (None, "F1")):
            if not any(w in text for w in SLEEP_TALK):
                p.append("not_sleep_talk")
        if rule and char and (rule, char) in EXPECTED_MOOD:
            m = _mood(text, char)
            if m and m != EXPECTED_MOOD[(rule, char)]:
                p.append("mood_mismatch")
        return p

    # ---------------- 검증 ----------------
    def check(self, situation, calls, text, input_issues=None, latency_ms=None, llm_error=None):
        """situation: LLM에 보낸 상황 JSON (hint가 있어도 됨)
        calls: 모델이 낸 함수 목록 [{"name", "arguments"}] (없으면 [])
        text: 모델 대사, input_issues: hints.prepare_input의 두 번째 반환값
        llm_error: 서버 오류·시간 초과·출력 잘림·파싱 오류 등 사유 문자열 (없으면 None)
        어떤 입력에도 예외를 내지 않는다. 예상하지 못한 오류는 상태 변경 없이 fallback으로 기록한다."""
        rec = {"event_id": situation.get("event_id") if isinstance(situation, dict) else None,
               "event": situation.get("event") if isinstance(situation, dict) else None,
               "model_version": self.model_version,
               "predicted_call": calls, "predicted_text": text,
               "executed_call": None, "executed_text": "", "validation_status": None,
               "correction_reason": [], "expected_rule": None, "input_issues": list(input_issues or []),
               "wake_before": False, "latency_ms": latency_ms, "guard_mode": self.mode}
        try:
            if not isinstance(situation, dict):
                rec.update(validation_status="fallback")
                rec["correction_reason"].append(f"input_invalid:상황 JSON이 객체가 아님({type(situation).__name__})")
            else:
                self._check(situation, calls, text, rec, llm_error)
        except Exception as e:     # 예상하지 못한 입력·버그: 아무것도 실행하지 않음
            rec.update(validation_status="fallback", executed_call=None, executed_text="", wake_before=False)
            rec["correction_reason"].append(f"internal_error:{type(e).__name__}:{e}")
        return _plan(rec)

    def _check(self, situation, calls, text, rec, llm_error):
        x, issues2 = sanitize({k: v for k, v in situation.items() if k != "hint"})
        rec["input_issues"] += [i for i in issues2 if i not in rec["input_issues"]]
        ev = x.get("event")
        calls_ok = isinstance(calls, list) or calls is None
        calls = list(calls) if isinstance(calls, list) else []
        text = (text or "").strip() if isinstance(text, str) else ""
        rec["predicted_call"], rec["predicted_text"] = calls, text
        reasons = rec["correction_reason"]

        def done(status, call, txt):
            rec.update(validation_status=status, executed_call=call, executed_text=txt)
            return rec

        # 1. 입력 검사
        if ev not in ALLOWED:
            reasons.append(f"unknown_event:{ev}")
            return done("fallback", None, "")
        bad_inputs = [f for f in REQUIRED[ev] if _get(x, f) is None]
        if ev == "food_seen":
            food = _get(x, "vision.food")
            if isinstance(food, str) and food not in T.FOODS and food != "multiple":
                bad_inputs.append("vision.food(미등록)")
            if food in T.FOODS and _get(x, "vision.conf") is None:
                bad_inputs.append("vision.conf")
        if ev == "walk_return" and any(i.startswith("walk.hp_gain:") and "≠" in i for i in rec["input_issues"]):
            bad_inputs.append("walk.hp_gain(계산값과 다름)")
        if bad_inputs:
            reasons.append("input_invalid:" + ",".join(bad_inputs))
            return done("fallback", None, "")        # 무리하게 행동하지 않음 (상태 변경 없음)

        # 2. 응답 형식 검사
        fmt, valid_calls = [], []
        for c in calls:
            why = _valid_call(c)
            if why:
                fmt.append(why)
            else:
                valid_calls.append({"name": c["name"], "arguments": c.get("arguments", {})})
        if len(calls) > 1:
            fmt.append("multiple_calls")
        if llm_error:
            fmt.append(f"llm_error:{llm_error}")
        # 3. 이벤트별 허용 함수
        disallowed = [c for c in valid_calls if c["name"] not in ALLOWED[ev]]
        if disallowed:
            fmt.append("function_not_allowed:" + ",".join(c["name"] for c in disallowed))
        model_call = next((c for c in valid_calls if c["name"] in ALLOWED[ev]), None)

        if ev == "user_command":
            return self._check_user(x, rec, model_call, text, fmt, disallowed, llm_error, done)

        # 4·5. 규칙 이벤트: rules.decide()로 기대 함수 계산 후 비교
        rule, expected = rules.decide(x)
        # 선호 음식의 학습 기준은 100을 넘을 수 있다. 포만감이 최대면 먹기 대신 거절한다.
        if rule in ("F8", "F9") and self.at_capacity(x):
            rule, expected = "F6", rules.react("refuse", "green", "slow", "refuse")
        rec["expected_rule"] = rule
        if self.mode == "validate":
            return self._validate_event(x, rec, rule, expected, model_call, text,
                                        fmt if calls_ok else fmt + ["bad_format"], llm_error, done)
        if ev == "food_seen" and x["pet"]["sleeping"] and rule != "F1":
            rec["wake_before"] = True     # 식탐 50 이상이면 엔진이 먼저 깨움 (interface 3.2)
        func_ok = (model_call == expected) and not fmt
        if not func_ok:
            reasons.extend(fmt)
            if expected is None and model_call is not None:
                reasons.append("unneeded_call")
            elif expected is not None and model_call is None:
                reasons.append("missing_call")
            elif expected is not None and model_call is not None and model_call["name"] != expected["name"]:
                reasons.append("wrong_function")
            elif expected is not None and model_call is not None and model_call != expected:
                reasons.append("wrong_arguments")
            if ev == "food_seen" and model_call and model_call["name"] == "feed" and \
                    model_call["arguments"].get("food") != _get(x, "vision.food"):
                reasons.append("feed_food_mismatch")
            # 함수를 고쳤으면 원래 대사는 쓰지 않는다
            return done("fallback" if llm_error else "corrected", expected, self.pick_line(rule, x, rec["event_id"]))
        probs = self.text_problems(x, expected, text, rule)
        if probs:
            reasons.extend(probs)
            return done("corrected", expected, self.pick_line(rule, x, rec["event_id"]))
        return done("accepted" if expected else "no_call", expected, text)

    # ---------------- validate 모드 ----------------
    @staticmethod
    def _hard_block(x, ev, rule, call):
        """실행하면 안 되는 호출이면 사유, 실행 가능하면 None. 판단의 옳고 그름이 아니라 실행 가능성만 본다."""
        if call is None:
            return None
        pet = x["pet"]
        asleep = bool(pet["sleeping"])
        name, args = call["name"], call["arguments"]
        if ev == "food_seen":
            if asleep and rule == "F1":
                return "asleep_low_appetite"          # 식탐 낮은 펫은 음식이 보여도 깨지 않는다
            if name == "feed":
                food, conf = _get(x, "vision.food"), _get(x, "vision.conf")
                if food not in T.FOODS:
                    return "feed_no_confirmed_food"   # 미검출·복수 음식
                if args.get("food") != food:
                    return "feed_food_mismatch"
                if not isinstance(conf, (int, float)) or conf < T.LOW_CONF:
                    return "feed_low_conf"
                if rule in ("F5", "F6", "F7"):
                    return f"feed_blocked:{rule}"     # 비선호·배부름·더위 (game-rules.md 먹기 조건)
        if name == "react" and asleep and ev not in ("food_seen", "shake"):
            return "react_while_asleep"
        if name == "set_sleep":
            if ev == "tick" and args["on"] and rule != "T3":
                return "tick_sleep_not_tired"
            if args["on"] and asleep:
                return "already_asleep"
            if not args["on"] and not asleep:
                return "already_awake"
        return None

    def _validate_event(self, x, rec, rule, expected, model_call, text, fmt, llm_error, done):
        """규칙 이벤트 validate 모드. 실행 가능한 모델 판단은 유지하고, 실행할 수 없는 호출만 막는다."""
        reasons = rec["correction_reason"]
        ev = x["event"]
        reasons.extend(fmt)
        if llm_error:                                       # 서버·출력 오류: 규칙으로 대신 판단하지 않음
            rec["llm_failed"] = True
            return done("fallback", None, "")
        if model_call is None and any(f != "multiple_calls" for f in fmt):
            return done("fallback", None, "")              # 형식 오류로 의도를 알 수 없음 → 실행 안 함
        blocked = self._hard_block(x, ev, rule, model_call)
        if blocked:
            reasons.append(blocked)
            # 게임 규칙상 거절해야 하는 상황이면 규칙의 거절 반응, 먹기 인자 오류이면 실행 차단
            call = expected if expected is None or expected["name"] != "feed" else None
            return self._finish_validate(x, rec, rule, call, done, "corrected",
                                         self.pick_line(rule, x, rec["event_id"]) if call == expected else "")
        call = model_call
        if call == expected:
            probs = self.text_problems(x, expected, text, rule)
            if probs:
                reasons.extend(probs)
                return self._finish_validate(x, rec, rule, call, done, "corrected", self.pick_line(rule, x, rec["event_id"]))
            return self._finish_validate(x, rec, rule, call, done, "corrected" if fmt else ("accepted" if call else "no_call"), text)
        reasons.append("rule_mismatch_allowed")
        probs = [q for q in self.text_problems(x, call, text, None) if q not in ("mood_mismatch", "text_missing")]
        if probs:                                           # 판단은 유지, 모순된 대사만 버림 (결과 보고가 대신함)
            reasons.extend("text_mismatch:" + q for q in probs)
            return self._finish_validate(x, rec, rule, call, done, "corrected", "")
        return self._finish_validate(x, rec, rule, call, done, "corrected" if fmt else ("accepted" if call else "no_call"), text)

    @staticmethod
    def _finish_validate(x, rec, rule, call, done, status, text):
        # 수면 중 음식: 식탐 50 이상(F1 아님)이고 실제로 실행할 동작이 있을 때만 먼저 깨운다.
        if x["event"] == "food_seen" and x["pet"]["sleeping"] and rule != "F1" and call is not None:
            rec["wake_before"] = True
        return done(status, call, text)

    def _check_user(self, x, rec, model_call, text, fmt, disallowed, llm_error, done):
        """user_command: 의도는 LLM을 믿고, 형식·허용 함수·명백한 상태 위반만 막는다.
        함수를 고치거나 빼거나 넣으면 원래 대사는 쓰지 않는다. 의도를 모르면 상태를 바꾸지 않는다."""
        reasons = rec["correction_reason"]
        pet = x["pet"]
        asleep, tired = pet["sleeping"], pet["energy"] < T.TIRED_BELOW
        if llm_error:                                       # 서버 오류: 의도를 모름 → 아무것도 안 함
            reasons.extend(fmt)
            return done("fallback", None, "")
        if any(c["name"] == "feed" for c in disallowed):
            reasons.append("feed_without_camera")
            return done("corrected", None, self.pick_line("U10", x, rec["event_id"]))
        if fmt and model_call is None:                      # 형식 오류로 함수를 알 수 없음 → 아무것도 안 함
            reasons.extend(fmt)
            return done("fallback", None, "")
        reasons.extend(fmt)                                 # 여러 개 등: 허용된 첫 함수만 아래에서 검사
        call, rule_for_line = model_call, None
        if call and call["name"] == "set_sleep":
            on = call["arguments"]["on"]
            if on and asleep:
                reasons.append("already_asleep"); call, rule_for_line = None, "U2"
            elif not on and not asleep:
                reasons.append("already_awake"); call, rule_for_line = None, "U4"
        elif call and call["name"] == "react":
            emo = call["arguments"]["emotion"]
            if asleep:
                reasons.append("react_while_asleep"); call, rule_for_line = None, "U8"
            elif emo == "play" and tired:
                reasons.append("play_while_tired"); call = U_TIRED
            elif self.mode == "validate":
                pass                                        # 스키마를 통과한 LED·점멸·소리 선택은 유지
            elif emo == "play" and call != U_PLAY:
                reasons.append("wrong_arguments"); call = U_PLAY
            elif emo == "happy" and call != U_PRAISE:
                reasons.append("wrong_arguments"); call = U_PRAISE
            elif call not in (U_PLAY, U_TIRED, U_PRAISE):
                reasons.append("react_args_not_allowed"); call = None
        elif call and call["name"] == "get_status":       # 보여 줄 수치가 없으면 상태 질문을 실행하지 않음
            missing = [k for k in ("satiety", "happiness", "energy") if not _num(x, f"pet.{k}", lambda v: True)]
            if missing:
                reasons.append("input_invalid:get_status에 필요한 값 없음(" + ",".join(f"pet.{k}" for k in missing) + ")")
                return done("fallback", None, "")
        if reasons:
            line = self.pick_line(rule_for_line, x, rec["event_id"]) if rule_for_line else self._user_line(x, call, rec["event_id"])
            return done("corrected", call, line)
        bad = self._user_text_bad(x, call, text)
        if bad:
            reasons.append("text_mismatch:" + ",".join(bad))
            return done("corrected", call, self._user_line(x, call, rec["event_id"]))
        return done("accepted" if call else "no_call", call, text)

    def _user_line(self, x, call, event_id):
        """실행할 함수에 맞는 대사. 함수가 없으면 의도를 모르므로 대사를 내지 않는다."""
        if call is None:
            return ""
        rule = {"get_status": "U5"}.get(call["name"])
        if call["name"] == "set_sleep":
            rule = "U1" if call["arguments"]["on"] else "U3"
        elif call == U_PLAY:
            rule = "U6"
        elif call == U_TIRED:
            rule = "U7"
        elif call == U_PRAISE:
            rule = "U9"
        return self.pick_line(rule, x, event_id) if rule else ""

    def _user_text_bad(self, x, call, text):
        probs = self.text_problems(x, call, text, None)
        return [q for q in probs if q != "mood_mismatch"]
