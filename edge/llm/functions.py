"""LLM 함수 정의와 실행 전 검증기."""
from edge.game.state import can_breed

FOODS = ("banana", "apple", "orange", "broccoli", "carrot")
EMOTIONS = ("neutral", "happy", "sad", "angry", "sleepy", "sleep", "eat", "refuse", "confused")
LEDS = ("off", "red", "green", "blue", "yellow")
SOUNDS = ("none", "happy", "sad", "eat", "refuse", "sleep")


def _tool(name, description, props):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": props, "required": list(props), "additionalProperties": False}}}


def _enum(values):
    return {"type": "string", "enum": list(values)}


TOOLS = [
    _tool("feed", "인식된 음식을 먹는다", {"food": _enum(FOODS)}),
    _tool("react", "표정, LED, 소리로 반응한다",
          {"emotion": _enum(EMOTIONS), "led": _enum(LEDS), "sound": _enum(SOUNDS)}),
    _tool("set_sleep", "잠들거나 깬다", {"on": {"type": "boolean"}}),
    _tool("get_status", "현재 상태를 말한다", {}),
    _tool("breed", "다른 캐릭터와 교배를 요청한다", {"partner": {"type": "string"}}),
]
SCHEMA = {t["function"]["name"]: t["function"]["parameters"]["properties"] for t in TOOLS}


def react(emotion, led, sound):
    return {"name": "react", "args": {"emotion": emotion, "led": led, "sound": sound}}


DEFAULT = react("confused", "yellow", "none")


def validate(call, ctx, game):
    """(실행할 호출, 거부 이유). 이유가 ""이면 원래 호출을 그대로 실행한다."""
    if call is None:
        if ctx["event"] == "text":
            return None, ""
        return DEFAULT, "행동이 필요한 상황에 함수가 없음"
    name, args = call.get("name"), call.get("args")
    if not isinstance(name, str) or name not in SCHEMA:
        return DEFAULT, f"없는 함수: {name}"
    props = SCHEMA[name]
    if not isinstance(args, dict) or set(args) != set(props):
        return DEFAULT, "인자 이름이 맞지 않음"
    for key, rule in props.items():
        v = args[key]
        ok = type(v) is bool if rule["type"] == "boolean" else isinstance(v, str)
        if not ok or ("enum" in rule and v not in rule["enum"]):
            return DEFAULT, f"잘못된 값: {key}={v}"
    if name == "feed":
        if ctx["event"] != "food" or args["food"] != ctx.get("food"):
            return DEFAULT, "이번 인식 결과와 다른 음식"
        if game.sleeping:
            return DEFAULT, "자는 중에는 먹을 수 없음"
    if name == "breed":
        if ctx["event"] not in ("text", "breed"):
            return DEFAULT, "교배를 요청한 상황이 아님"
        ok, why = can_breed(game, args["partner"])
        if not ok:
            return react("refuse", "red", "refuse"), why
    return call, ""
