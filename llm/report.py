"""실행 결과 보고.

기본(시연) 방식 = 방법 B: 실행이 ACK로 확인된 경우에만 1회차 LLM의 캐릭터 대사를 내보내고, 실제로 확정된
행동과 DB 상태 변화를 Python이 붙인다 (result_note). 실패·ACK 유실은 시스템 문구로만 보고하고, 부분 실행은
확인된 결과만 덧붙인다 (confirmed_note). LLM 2회차 호출은 하지 않는다.

실험용 (JETSON_AI_REPORT=1): 강의(13주차) 흐름 그대로 2회차 호출로 보고를 받는다.
    ① system  ② user(상황 JSON)  ③ assistant: tool_calls  ④ tool: 실제 실행 결과(facts)  ⑤ assistant: 보고
exp03으로 비교한 결과(llm/results/report_variants/) 함수 재호출·말투 붕괴·실패를 성공으로 보고하는 문제가
남아 시연 기본값에서 뺐다. 이 경로는 비교 실험 재현을 위해 남겨 둔다.
"""
import json
import re

try:
    from .guard import ANY_TAIL, EAT_WORDS, FOOD_KO, REFUSE_EAT_WORDS, SLEEP_GO_WORDS
except ImportError:
    from guard import ANY_TAIL, EAT_WORDS, FOOD_KO, REFUSE_EAT_WORDS, SLEEP_GO_WORDS

TAIL = {"boogi": "부기", "nyangi": "냥", "sangjji": "찌"}
EMOTION_KO = {"happy": "기쁨", "play": "놀이", "refuse": "거절", "hungry": "배고픔", "idle": "기본"}
MAX_CHARS = 120

# 규칙 번호 → 행동 이유 (규칙과 같은 판단을 실행한 경우에만 쓴다)
RULE_REASON = {
    "F1": "졸려서", "F2": "음식이 보이지 않아서", "F3": "음식이 여러 개라서", "F4": "음식이 잘 안 보여서",
    "F5": "싫어하는 음식이라서", "F6": "배가 불러서", "F7": "너무 더워서", "F8": "좋아하는 음식이라서",
    "F9": "배가 고파서",
    "E2": "덥고 습해서", "E3": "더워서", "E4": "습해서", "E5": "추워서", "E6": "날씨가 좋아서",
    "S1": "자는데 깨워서", "S2": "흔들어 깨워서", "S3": "체력이 부족해서", "S4": "더워서",
    "S5": "같이 놀고 싶어서", "S6": "쓰다듬어 줘서",
    "W1": "동상에 다녀와서", "W2": "산책을 다녀와서",
}

# tool 결과에 함께 넣는 보고 규칙 (시스템 프롬프트는 학습 때와 같은 것을 그대로 쓴다)
REPORT_RULE = ("executed_function과 arguments가 기기에서 실제로 실행된 행동이다. 그 행동과 이유(reason, guard_note)를 "
               "캐릭터 말투로 한국어 1~2문장, 60자 이내로 보고하고 tail로 끝낸다. 수치는 이 결과의 값만 쓴다.")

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
    model_fn = next((c.get("name") for c in predicted if isinstance(c, dict)), None)
    char = pet.get("character")
    f = {
        "event": situation.get("event"), "pet_name": pet.get("name"), "character": char,
        "tail": TAIL.get(char, ""),
        "execution_status": status, "ack_received": status == "success",
        "executed_function": call["name"] if call else None,
        "arguments": dict(call["arguments"]) if call else {},
        "model_function": model_fn,
        "changed_by_guard": bool(call) and model_fn != call["name"] or (not call and model_fn is not None),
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


def compose(line, note):
    """1회차 대사 + Python 결과. 둘 중 없는 것은 뺀다."""
    return " ".join(x for x in (line.strip() if line else "", note) if x)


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
    messages = list(base_messages) + [
        {"role": "assistant", "content": "",
         "tool_calls": [{"id": "call_0", "type": "function",
                         "function": {"name": call["name"],
                                      "arguments": json.dumps(call.get("arguments") or {}, ensure_ascii=False)}}]},
        {"role": "tool", "tool_call_id": "call_0", "name": call["name"],
         "content": json.dumps(result, ensure_ascii=False)},
    ]
    return {"messages": messages, "tools": tools, "tool_choice": "none", "temperature": 0,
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


def check_report(text, facts):
    """보고 문장의 명백한 오류 목록 (비어 있으면 사용 가능)."""
    p = []
    if facts.get("execution_status") != "success":
        p.append("not_success")
    if not isinstance(text, str) or not text.strip():
        return p + ["empty"]
    if len(text) > MAX_CHARS:
        p.append("too_long")
    if any(t in text for t in ("<", ">", "{", "}", "tool_call", "```")):
        p.append("format")
    allowed = _allowed_numbers(facts)
    if any(n not in allowed for n in re.findall(r"\d+(?:\.\d+)?", text)):
        p.append("wrong_numbers")
    char = facts.get("character")
    if char in ANY_TAIL and any(ANY_TAIL[o].search(text) for o in ANY_TAIL if o != char):
        p.append("other_character_tail")
    food = facts.get("food")
    if [v for k, v in FOOD_KO.items() if k != food and v in text]:
        p.append("wrong_food")
    fn, args = facts.get("executed_function"), facts.get("arguments") or {}
    if fn == "feed" and any(w in text for w in REFUSE_EAT_WORDS):
        p.append("refuses_but_ate")
    if fn != "feed" and (any(w in text for w in EAT_WORDS) or "먹었" in text):
        p.append("ate_but_no_feed")
    if fn == "set_sleep" and args.get("on") and "일어났" in text:
        p.append("woke_but_slept")
    if (fn == "set_sleep" and args.get("on") is False) and any(w in text for w in SLEEP_GO_WORDS):
        p.append("slept_but_woke")
    return p
