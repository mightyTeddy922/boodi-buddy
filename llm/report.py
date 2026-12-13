"""실행 결과 보고.

1회 모드(방법 B)는 실행이 ACK로 확인된 경우에만 1회차 LLM의 캐릭터 대사를 내보내고, 실제로 확정된
행동과 DB 상태 변화를 Python이 붙인다 (result_note). 실패·ACK 유실은 시스템 문구로만 보고하고, 부분 실행은
확인된 결과만 덧붙인다 (confirmed_note). LLM 2회차 호출은 하지 않는다.

2회 모드(JETSON_AI_REPORT=1)는 도구 결과를 모델에 다시 보낸다. exp04는 조회와 실패·미확인도 보고한다.
    ① system  ② user(상황 JSON)  ③ assistant: tool_calls  ④ tool: 실제 실행 결과(facts)  ⑤ assistant: 보고
2차 출력은 한국어 대사로 제한한다. 검증 실패 시 1차 방식으로 돌아가며 행동은 재실행하지 않는다.
이전 비교 실험은 llm/eval/report_variants.py에서 별도로 재현한다.
"""
import json
import re

try:
    from .guard import ANY_TAIL, EAT_WORDS, FOOD_KO, REFUSE_EAT_WORDS, SLEEP_GO_WORDS, STILL_ASLEEP, WAKE_NOW, situation_conflicts, status_numbers_ok
except ImportError:
    from guard import ANY_TAIL, EAT_WORDS, FOOD_KO, REFUSE_EAT_WORDS, SLEEP_GO_WORDS, STILL_ASLEEP, WAKE_NOW, situation_conflicts, status_numbers_ok

TAIL = {"boogi": "부기", "nyangi": "냥", "sangjji": "찌"}
EMOTION_KO = {"happy": "기쁨", "play": "놀이", "refuse": "거절", "hungry": "배고픔", "idle": "기본"}
MAX_CHARS = 60

# llama-server의 2차 출력만 한글 대사로 제한한다. 수치는 DB 확정값을 result_note가 붙인다.
# tool_choice=none만으로는 exp03이 본문에 <tool_call>을 다시 생성할 수 있다.
REPORT_GRAMMAR = "root ::= [가-힣] [가-힣 .,?!~…♡♥-]*"

# 규칙 번호 → 행동 이유 (규칙과 같은 판단을 실행한 경우에만 쓴다)
RULE_REASON = {
    "F1": "졸려서", "F2": "음식이 보이지 않아서", "F3": "음식이 여러 개라서", "F4": "음식이 잘 안 보여서",
    "F5": "싫어하는 음식이라서", "F6": "배가 불러서", "F7": "너무 더워서", "F8": "좋아하는 음식이라서",
    "F9": "배가 고파서",
    "E2": "덥고 습해서", "E3": "더워서", "E4": "습해서", "E5": "추워서", "E6": "날씨가 좋아서",
    "S1": "자는데 깨워서", "S2": "흔들어 깨워서", "S3": "체력이 부족해서", "S4": "더워서",
    "S5": "같이 놀고 싶어서", "S6": "흔들리는 게 좋아서",
    "W1": "동상에 다녀와서", "W2": "산책을 다녀와서",
    "T2": "배가 고파서", "T3": "체력이 부족해서", "T4": "기분이 울적해서",
}

# tool 결과에 함께 넣는 보고 규칙 (시스템 프롬프트는 학습 때와 같은 것을 그대로 쓴다)
REPORT_RULE = ("executed_function과 arguments가 기기에서 실제로 실행된 행동이다. 그 행동과 이유(reason, guard_note)를 "
               "캐릭터 말투로 한국어 1~2문장, 60자 이내로 보고하고 tail로 끝낸다. 수치는 프로그램이 따로 표시한다.")

# Guard가 모델 요청을 막거나 바꾼 이유 → tool 결과에 알릴 문장
GUARD_NOTE = {
    "feed_food_mismatch": "인식한 음식과 달라서 먹기가 막힘", "feed_no_confirmed_food": "음식이 확정되지 않아 먹기가 막힘",
    "feed_low_conf": "음식이 잘 안 보여서 먹기가 막힘", "feed_blocked:F5": "싫어하는 음식이라 먹기가 막힘",
    "feed_blocked:F6": "배가 불러서 먹기가 막힘", "feed_blocked:F7": "너무 더워서 먹기가 막힘",
    "play_while_tired": "체력이 부족해 놀기 대신 쉼",
}


def _josa(word, with_final="은", without_final="는"):
    ch = word[-1]
    if "가" <= ch <= "힣":
        return word + (with_final if (ord(ch) - 0xAC00) % 28 else without_final)
    return word + without_final


def build_facts(situation, rec, before, after, status):
    """보고에 쓸 확정 실행 결과. before/after는 DB pets 행(실행 전·후 확정값)."""
    pet = situation.get("pet") or {}
    call = rec.get("executed_call") if (rec.get("execution_results") or {}).get("call") == "acked" else None
    predicted = rec.get("predicted_call") if isinstance(rec.get("predicted_call"), list) else []
    proposal = next((c for c in predicted if isinstance(c, dict)), {})
    model_fn = proposal.get("name")
    planned = rec.get("executed_call") or {}
    char = pet.get("character")
    f = {
        "event": situation.get("event"), "pet_name": pet.get("name"), "character": char,
        "tail": TAIL.get(char, ""),
        "execution_status": status, "ack_received": status == "success",
        "executed_function": call["name"] if call else None,
        "arguments": dict(call["arguments"]) if call else {},
        "model_function": model_fn,
        "changed_by_guard": bool(proposal and planned and (
            model_fn != planned["name"] or proposal.get("arguments", {}) != planned.get("arguments", {}))),
        "woke_up_first": (rec.get("execution_results") or {}).get("wake") == "acked",
        "satiety_before": before["satiety"], "satiety_after": after["satiety"],
        "happiness_before": before["happiness"], "happiness_after": after["happiness"],
        "energy": after["energy"],
        "sleeping_before": bool(before["sleeping"]), "sleeping_after": bool(after["sleeping"]),
    }
    reasons = rec.get("correction_reason") or []
    f["guard_note"] = next((GUARD_NOTE[r] for r in reasons if r in GUARD_NOTE), None)
    rule = rec.get("expected_rule")
    f["reason"] = RULE_REASON.get(rule) if rule and "rule_mismatch_allowed" not in reasons else None
    if rule == "F9" and f["reason"] and before["satiety"] >= 30:
        f["reason"] = "아직 먹을 여유가 있어서"
    env = situation.get("env") or {}
    if env.get("temp") is not None:
        f["temperature"] = env["temp"]
    if env.get("humidity") is not None:
        f["humidity"] = env["humidity"]
    if situation.get("event") == "food_seen":
        food = (situation.get("vision") or {}).get("food")
        f["food"] = food
        if food in FOOD_KO:
            f["food_ko"] = FOOD_KO[food]
        f["liked_food"] = food in (pet.get("likes") or [])
        f["disliked_food"] = food in (pet.get("dislikes") or [])
        f["satiety_gain"] = after["satiety"] - before["satiety"]
    extra = situation.get("_report") or {}
    if extra.get("shake_happiness"):
        f["shake_happiness"] = list(extra["shake_happiness"])   # 엔진이 LLM 전에 반영한 흔들기 보상 (전, 후)
    walk = situation.get("walk")
    if isinstance(walk, dict):
        f["campus_minutes"] = walk.get("campus_minutes")
        f["hp_gain"] = walk.get("hp_gain")
    if situation.get("event") == "user_command":
        f["user_text"] = situation.get("user")
        if call and call["name"] == "get_status":
            f["ack_received"] = None
        elif call and not f["guard_note"] and not f["changed_by_guard"]:
            f["reason"] = "사용자가 요청해서"
    return f


def template(facts):
    """1회차 대사가 없을 때 쓰는 캐릭터 기본 문장 (수치는 result_note가 붙인다)."""
    tail = facts.get("tail", "")
    fn, args = facts.get("executed_function"), facts.get("arguments") or {}
    reason = facts.get("reason")
    food_ko = facts.get("food_ko")
    if fn == "feed" and food_ko:
        return f"{food_ko} 맛있게 먹었어 {tail}!"
    if fn == "set_sleep":
        return f"이제 잘게 {tail}… 쿨." if args.get("on") else f"잘 잤다! 일어났어 {tail}!"
    if fn == "react":
        emo = args.get("emotion")
        if facts.get("event") == "food_seen" and emo == "refuse" and food_ko:
            return f"{reason + ' ' if reason else ''}{_josa(food_ko)} 지금 안 먹을래 {tail}."
        if facts.get("event") == "walk_return":
            return f"산책 즐거웠어 {tail}!"
        if emo == "refuse":
            return f"{reason or '지금은'} 좀 쉬고 싶어 {tail}."
        if emo == "play":
            return f"신난다, 같이 놀자 {tail}!"
        if emo == "happy":
            return f"{reason + ' ' if reason else ''}기분 좋아 {tail}!"
        if emo == "hungry":
            return f"배고파 {tail}…"
        return f"응, 알겠어 {tail}."
    return ""


def _action_label(call):
    name, args = call["name"], call.get("arguments") or {}
    if name == "feed":
        return "먹기 완료"
    if name == "set_sleep":
        return "잠들기 완료" if args.get("on") else "깨어남"
    if name == "react":
        return f"{EMOTION_KO.get(args.get('emotion'), args.get('emotion'))} 반응 표시"
    return None


def _state_changes(before, after):
    out = []
    for key, label in (("satiety", "포만감"), ("happiness", "행복도")):
        if before.get(key) != after.get(key):
            out.append(f"{label} {before.get(key)}→{after.get(key)}")
    return out


def result_note(facts):
    """방법 B: 실행이 확인된 행동과 DB 확정 상태를 Python이 만든 한 줄. 예: (먹기 완료 · 포만감 30→50)"""
    if facts.get("execution_status") != "success":
        return ""
    parts = []
    if facts.get("woke_up_first"):
        parts.append("잠에서 깸")
    if facts.get("executed_function"):
        label = _action_label({"name": facts["executed_function"], "arguments": facts.get("arguments")})
        if label:
            parts.append(label)
    ev = facts.get("event")
    sh = facts.get("shake_happiness")
    if ev == "shake" and sh and sh[0] != sh[1]:
        parts.append(f"흔들기 행복도 {sh[0]}→{sh[1]}")
    if ev == "env_change" and facts.get("temperature") is not None and facts.get("humidity") is not None:
        parts.append(f"온도 {facts['temperature']:g}℃ · 습도 {facts['humidity']:g}%")
    if ev == "walk_return" and facts.get("campus_minutes") is not None:
        parts.append(f"산책 정산: 교내 {facts['campus_minutes']}분 · 체력 +{facts.get('hp_gain') or 0}")
    parts += _state_changes({k: facts.get(f"{k}_before") for k in ("satiety", "happiness")},
                            {k: facts.get(f"{k}_after") for k in ("satiety", "happiness")})
    return f"({' · '.join(parts)})" if parts else ""


def _play_invitation(line: str, tail: str) -> str:
    """놀이 수락 대사 끝에 캐릭터 말투로 다음 행동을 한 번만 안내한다."""
    if re.search(r"흔들어\s*(?:줘|주라|주세요|줄래|봐|볼래)", line):
        return line
    prompt = f"나를 살짝 흔들어 줘 {tail}~" if tail else "나를 살짝 흔들어 줘!"
    # "뭐부터 할까 부기?"의 물음표는 말투를 떼기 전에 확인한다.
    if "?" in line:
        return f"좋아! {prompt}"
    # '같이 놀자 부기~' → '같이 놀자! 나를 살짝 흔들어 줘 부기~'
    if tail:
        line = re.sub(rf"\s+{re.escape(tail)}[~!?.…♡♥]*$", "", line)
    if not line or len(line) + len(prompt) + 2 > MAX_CHARS:
        return f"좋아! {prompt}"
    if line[-1] not in "~!?.…♡♥":
        line += "!"
    return f"{line} {prompt}"


def compose(line, note, *, facts=None):
    """검증한 캐릭터 대사와 실행 결과를 1회·2회 보고에 동일하게 반영한다."""
    line = (line or "").strip()
    if (facts and facts["event"] == "user_command" and facts["ack_received"] and not facts["sleeping_after"]
            and facts["executed_function"] == "react" and facts["arguments"].get("emotion") == "play"):
        line = _play_invitation(line, facts["tail"])
    return " ".join(x for x in (line, note) if x)


def confirmed_note(rec, before, after):
    """실패했지만 일부 단계가 ACK로 확인되고 DB에 반영된 경우, 그 결과만 알린다 (성공 표현 없음)."""
    res = rec.get("execution_results") or {}
    parts = []
    if res.get("wake") == "acked":
        parts.append("잠에서 깸")
    call = rec.get("executed_call")
    if res.get("call") == "acked" and call:
        label = _action_label(call)
        if label:
            parts.append(label)
    parts += _state_changes(before, after)
    return f"확인된 결과: {' · '.join(parts)}" if parts else ""


def proposed_call(rec):
    """assistant tool_calls에 넣을 호출: 모델이 실제로 요청한 첫 함수(없으면 실행된 함수)."""
    for c in rec.get("predicted_call") or []:
        if isinstance(c, dict) and isinstance(c.get("name"), str) and isinstance(c.get("arguments", {}), dict):
            return {"name": c["name"], "arguments": c.get("arguments") or {}}
    return rec.get("executed_call")


def report_request(facts, call, base_messages, tools, max_tokens=96):
    """2차 요청 body: [system, user] + assistant(tool_calls) + tool(실행 결과). 함수 추가 호출 금지, 생각 모드 끔."""
    result = dict(facts, report_rule=REPORT_RULE)
    grammar = REPORT_GRAMMAR
    if facts.get("executed_function") == "get_status":
        grammar = grammar.replace("[가-힣 .", "[가-힣0-9 .")
    messages = list(base_messages) + [
        {"role": "assistant", "content": "",
         "tool_calls": [{"id": "call_0", "type": "function",
                         "function": {"name": call["name"],
                                      "arguments": json.dumps(call.get("arguments") or {}, ensure_ascii=False)}}]},
        {"role": "tool", "tool_call_id": "call_0", "name": call["name"],
         "content": json.dumps(result, ensure_ascii=False)},
    ]
    return {"messages": messages, "tools": tools, "tool_choice": "none", "grammar": grammar, "temperature": 0,
            "max_tokens": max_tokens, "chat_template_kwargs": {"enable_thinking": False}}


def _allowed_numbers(facts):
    out = set()

    def add(v):
        if isinstance(v, bool):
            return
        if isinstance(v, int):
            out.add(str(v))
        elif isinstance(v, float):
            out.update({f"{v:g}", str(round(v))})
        elif isinstance(v, dict):
            for x in v.values():
                add(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                add(x)
    add(facts)
    return out


def _outcome_problems(text, facts):
    """미확인은 성공과 실패 모두 단정할 수 없다. 모호한 대사는 시스템 안내로 대체한다."""
    status = facts.get("execution_status")
    if status not in ("failed", "unknown") or facts.get("executed_function") or facts.get("ack_received"):
        return ["not_success"]
    # 먼저 깨어난 경우에만 그 결과를 확정해 말할 수 있다.
    if facts.get("woke_up_first"):
        text = re.sub(r"^(?:잠에서 깼어|눈을 떴어|잠이 확 깼어)[.!~… ]+", "", text)
    stripped = re.sub(r"못 (?:먹었어|깼어|일어났어)|안 떴어", "", text)
    if re.search(r"성공|완료|냠|맛있|잠들었어|일어났어|깼어|떴어|잘게|놀았어|보여 줬어|표시했어|먹었어", stripped):
        return ["unconfirmed_claim"]
    # '확인하지 못했어'는 동작 실패가 아니라 확인 불가다.
    uncertainty = r"모르겠|몰라|알 수가? 없|확인(?:이|을)? (?:안|못|할 수 없)|확인하지 못|답이 (?:안|없)"
    failure = (r"실패|못 먹었|안 됐|안 떴|안 바뀌|지 못했|못 했|못 잤|못 깼|못 보여|못 띄"
               r"|잠이 안 (?:와|오|들)|잠들지 못|아직 깨어 있|아직 꿈속|못 일어났")
    failed = re.search(failure, text.replace("확인하지 못", ""))
    uncertain = re.search(uncertainty, text)
    if status == "failed":
        return [] if failed and not uncertain else ["failure_unclear"]
    return [] if uncertain and not failed else ["unknown_unclear"]


def check_report(text, facts):
    """보고 문장의 명백한 오류 목록 (비어 있으면 사용 가능)."""
    p = []
    if not isinstance(text, str) or not text.strip():
        return p + ["empty"]
    if len(text) > MAX_CHARS:
        p.append("too_long")
    if not re.search("[가-힣]", text) or re.search("[A-Za-zㄱ-ㅎㅏ-ㅣ一-鿿]", text):
        p.append("invalid_language")
    if any(t in text for t in ("<", ">", "{", "}", "tool_call", "```")):
        p.append("format")
    allowed = _allowed_numbers(facts)
    if any(n not in allowed for n in re.findall(r"\d+(?:\.\d+)?", text)):
        p.append("wrong_numbers")
    char = facts.get("character")
    if char in TAIL and TAIL[char] not in text:
        p.append("missing_character_tail")
    if char in ANY_TAIL and any(ANY_TAIL[o].search(text) for o in ANY_TAIL if o != char):
        p.append("other_character_tail")
    food = facts.get("food")
    if [v for k, v in FOOD_KO.items() if k != food and v in text]:
        p.append("wrong_food")
    fn, args = facts.get("executed_function"), facts.get("arguments") or {}
    if facts.get("execution_status") != "success":
        return p + _outcome_problems(text, facts)
    if re.search(r"실패|응답이 (?:안|없)|확인(?:이 안|하지 못)|답이 (?:안|없)|화면이 안 바뀌", text):
        p.append("contradicts_success")
    if fn == "get_status":
        pet = dict(satiety=facts["satiety_after"], happiness=facts["happiness_after"], energy=facts["energy"])
        if not status_numbers_ok(text, pet) or len(re.findall(r"\d+", text)) != 3:
            p.append("wrong_status")
    if facts.get("event") == "tick":
        p.extend(situation_conflicts(text, {
            "event": "tick",
            "pet": {"satiety": facts.get("satiety_after"), "energy": facts.get("energy")},
            "env": {"temp": facts.get("temperature"), "humidity": facts.get("humidity")},
        }))
    if fn == "feed" and any(w in text for w in REFUSE_EAT_WORDS):
        p.append("refuses_but_ate")
    if fn != "feed" and (any(w in text for w in EAT_WORDS) or "먹었" in text):
        p.append("ate_but_no_feed")
    # 2차 먹기 대사가 수치를 다시 설명하면 전후 값을 모두 확인할 수 있을 때만 사용한다.
    if fn == "feed" and re.search(r"\d|포만감|행복도|체력", text):
        before, after = facts.get("satiety_before"), facts.get("satiety_after")
        if (re.findall(r"\d+(?:\.\d+)?", text) != [str(before), str(after)]
                or not re.search(rf"포만감[이은]?\s*{before}(?:점)?\s*(?:에서|→)\s*{after}", text)):
            p.append("unconfirmed_food_values")
    if fn == "set_sleep" and args.get("on") and WAKE_NOW.search(text):
        p.append("woke_but_slept")
    if fn == "react" and facts.get("sleeping_before") is False and not facts.get("woke_up_first") and WAKE_NOW.search(text):
        p.append("woke_but_already_awake")
    if fn == "set_sleep" and args.get("on") is False and (
            STILL_ASLEEP.search(text) or any(w in text for w in SLEEP_GO_WORDS)):
        p.append("slept_but_woke")
    return p
