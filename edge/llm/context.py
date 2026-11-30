"""LLM 입력. 학습 데이터와 실행 코드가 같은 형식을 쓰도록 여기서만 만든다."""
import json

SYSTEM = ("너는 다마고치 캐릭터다. 입력 JSON의 상황, 상태, 성격을 보고 필요한 함수를 하나만 호출한다. "
          "잡담에는 함수를 부르지 않고 짧게 대답한다.")


def build(event, game, sensors, **extra):
    me = game.me
    ctx = {"event": event, "satiety": round(game.satiety), "sleeping": game.sleeping,
           "temp": sensors.get("temp"), "hum": sensors.get("hum"),
           "hot": bool(sensors.get("hot")), "humid": bool(sensors.get("humid")), "dark": bool(sensors.get("dark")),
           **me.traits, "likes": me.likes, "dislikes": me.dislikes, "tickets": game.tickets,
           "partners": [n for n in game.characters if n != game.active]}
    ctx.update(extra)
    return ctx


def messages(ctx):
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(ctx, ensure_ascii=False)}]
