"""보고 문장. LLM이 대사를 주면 그것을, 없으면 템플릿을 쓴다 (인정 여부는 교수님 확인 필요)."""
FOOD_KO = {"banana": "바나나", "apple": "사과", "orange": "오렌지", "broccoli": "브로콜리", "carrot": "당근"}
EMOTION_KO = {"happy": "신난다!", "sad": "힘들어…", "angry": "흥, 싫어!", "sleepy": "졸려…", "sleep": "쿨쿨…",
              "refuse": "지금은 안 할래.", "confused": "잘 모르겠어.", "neutral": "응, 그렇구나.", "eat": "냠냠!"}


def sentence(call, ctx, game, say="", why="", walk=None):
    if walk:
        places = ", ".join(walk["places"]) or "들른 지점 없음"
        base = f"{walk['minutes']}분 산책하고 {walk['coins']}코인을 벌었어! ({places})"
        return f"{say} {base}".strip()
    if why:
        return f"{EMOTION_KO.get(call['args'].get('emotion'), '')} ({why})"
    if say:
        return say
    if call is None:
        return "그랬구나, 내가 옆에 있을게."
    name, args = call["name"], call["args"]
    if name == "feed":
        return f"{FOOD_KO[args['food']]} 최고! 배가 든든해졌어."
    if name == "set_sleep":
        return "이제 잘게. 잘 자!" if args["on"] else "일어났어!"
    if name == "get_status":
        return f"포만감 {game.satiety:.0f}, 체력 {game.health:.0f}이야."
    if name == "breed":
        return f"{args['partner']}와 새 캐릭터가 태어났어!"
    cause = {"hot": "너무 더워. ", "humid": "너무 습해. ", "shake": "흔들흔들! "}.get(ctx["event"], "")
    if ctx["event"] == "food" and args["emotion"] in ("refuse", "angry"):
        cause = f"{FOOD_KO[ctx['food']]}는 됐어. "
    return cause + EMOTION_KO[args["emotion"]]
