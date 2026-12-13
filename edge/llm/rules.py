"""규칙 판단. (1) LLM 서버가 없을 때 개발용 대체 (2) 데이터셋 초안의 정답.

파인튜닝 모델을 평가할 때는 이 대체를 끄고 측정해야 한다 (evaluation/llm_eval.py).
"""
from edge.llm.functions import react


def appetite_limit(ctx):
    limit = 60 + (ctx["식탐"] - 50) * 0.5
    if ctx["food"] in ctx["likes"]:
        limit += 10
    if ctx["food"] in ctx["dislikes"]:
        limit -= 40
    return limit - (20 if ctx["hot"] else 0)


def decide(ctx):
    event = ctx["event"]
    if event == "food":
        if ctx["sleeping"]:
            return react("sleepy", "blue", "none")
        if ctx["satiety"] < appetite_limit(ctx):
            return {"name": "feed", "args": {"food": ctx["food"]}}
        return react("angry" if ctx["까칠함"] >= 60 else "refuse", "red", "refuse")
    if event == "unrecognized":
        return react("confused", "yellow", "none")
    if event == "dark":
        return {"name": "set_sleep", "args": {"on": True}}
    if event == "light":
        return {"name": "set_sleep", "args": {"on": False}}
    if event in ("hot", "humid"):
        return react("angry" if ctx["까칠함"] >= 60 else "sad", "red", "sad")
    if event == "cool":
        return react("happy", "green", "happy")
    if event == "shake":
        if ctx["sleeping"]:
            if ctx["까칠함"] >= 60:
                return react("angry", "red", "refuse")
            return {"name": "set_sleep", "args": {"on": False}}
        return react("happy", "green", "happy") if ctx["활발함"] >= 50 else react("neutral", "blue", "none")
    if event == "walk":
        return react("happy", "green", "happy")
    if event == "breed":
        return ({"name": "breed", "args": {"partner": ctx["partner"]}} if ctx["tickets"] > 0
                else react("refuse", "red", "refuse"))
    if event == "text":
        return _text(ctx)
    return react("neutral", "off", "none")


def _text(ctx):
    t = ctx["text"].replace(" ", "")
    if any(w in t for w in ("일어나", "깨어", "기상", "그만자")):
        return {"name": "set_sleep", "args": {"on": False}}
    if any(w in t for w in ("자자", "졸리", "잘시간", "잘자", "코하자", "눈감")):
        return {"name": "set_sleep", "args": {"on": True}}
    if any(w in t for w in ("기분어때", "상태", "배고파?", "컨디션", "괜찮아?")):
        return {"name": "get_status", "args": {}}
    if "교배" in t:
        for p in ctx["partners"]:
            if p in t:
                return ({"name": "breed", "args": {"partner": p}} if ctx["tickets"] > 0
                        else react("refuse", "red", "refuse"))
    return None
