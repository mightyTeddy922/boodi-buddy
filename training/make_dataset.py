"""데이터셋 초안 720건 생성. 정답은 edge/llm/rules.py 규칙이므로 팀 전수 검수가 반드시 필요하다.

실행: python -m training.make_dataset
"""
import argparse
import json
import random
from pathlib import Path

from edge import config
from edge.game import state
from edge.llm import context, rules
from edge.llm.functions import FOODS

COUNTS = {"음식 먹기": 120, "조건부 거절": 110, "자연어 명령": 120, "환경 반응": 80,
          "흔들기·산책": 80, "상태 질문": 40, "교배": 50, "잡담": 60, "비정상 입력": 60}
CONTRAST = 50
SLEEP = ["자자", "이제 자자", "졸리지?", "잘 시간이야", "이제 잘 자", "코 하자", "눈 감아 볼까", "우리 그만 놀고 자자",
         "피곤해 보이는데 졸리니?", "불 끌게 잘 자", "벌써 잘 시간이네", "침대로 가서 자자"]
WAKE = ["일어나", "이제 일어나!", "깨어나 봐", "아침이야 일어나", "기상!", "그만 자", "얼른 일어나서 놀자", "해 떴어 깨어나",
        "기상 시간이야", "그만 자고 밥 먹자", "일어나 볼까?", "학교 가자 일어나"]
STATUS = ["기분 어때?", "오늘 기분 어때", "지금 상태 알려줘", "배고파?", "컨디션 좋아?", "몸은 괜찮아?", "너 상태가 어때", "혹시 배고파?"]
CHAT = ["오늘 시험 망했어", "과제가 너무 많아", "오늘 비 온대", "점심에 돈가스 먹었어", "나 장학금 받았어", "버스를 놓쳤어",
        "내일 발표라 떨려", "친구랑 싸웠어", "주말에 영화 봤어", "새 신발 샀어", "도서관에 자리가 없더라", "너 정말 귀엽다"]
BREED = ["{}와 교배하자", "{}랑 교배해 줘", "{} 교배 부탁해", "교배할래? 상대는 {}", "{}하고 교배 가능해?"]
BAD = [{"reason": "none"}, {"reason": "low_confidence", "food": "banana", "confidence": 0.2},
       {"reason": "low_confidence", "food": "apple", "confidence": 0.3},
       {"reason": "multiple", "food": "orange", "confidence": 0.4}, {"reason": "camera_error"},
       {"reason": "unknown_object"}]


def sample(rng, cfg, category, i):
    """(묶음 이름, 이벤트, 추가 입력)을 정하고 상황을 무작위로 채운다."""
    if category in ("음식 먹기", "조건부 거절"):
        if i < CONTRAST:  # 두 카테고리가 같은 상황을 나눠 갖고 성격만 달라 정답이 갈린다
            return f"scene-contrast{i}", "food", {"food": FOODS[i % len(FOODS)]}
        return f"scene{i // 2}", "food", {"food": FOODS[(i // 2) % len(FOODS)]}
    if category == "자연어 명령":
        t = (SLEEP + WAKE)[i % 24]
    elif category == "상태 질문":
        t = STATUS[i % len(STATUS)]
    elif category == "잡담":
        t = CHAT[i % len(CHAT)]
    elif category == "교배":
        t = BREED[i % len(BREED)]
        return f"p{i % len(BREED)}", "text", {"template": t}
    elif category == "비정상 입력":
        return f"bad{i % len(BAD)}", "unrecognized", dict(BAD[i % len(BAD)])
    elif category == "환경 반응":
        return f"scene{i // 2}", ("hot", "humid", "dark", "light", "cool")[i // 2 % 5], {}
    else:
        if i // 2 % 2:
            p = rng.choice(cfg["places"])["name"]
            return f"scene{i // 2}", "walk", {"walk": {"coins": rng.randrange(10, 120), "minutes": rng.randrange(3, 60), "places": [p]}}
        return f"scene{i // 2}", "shake", {}
    return f"p{t}", "text", {"text": t}


def scene(rng, cfg, event):
    hot = event == "hot" or (event not in ("cool",) and rng.random() < 0.25)
    humid = event == "humid" or rng.random() < 0.2
    dark = event == "dark" or (event != "light" and rng.random() < 0.15)
    return {"satiety": rng.randrange(0, 101), "sleeping": event == "light" or rng.random() < (0.4 if event == "shake" else 0.1),
            "tickets": rng.choice((0, 0, 1, 2)),
            "sensors": {"temp": round(rng.uniform(28, 34) if hot else rng.uniform(18, 27), 1),
                        "hum": rng.randrange(70, 90) if humid else rng.randrange(30, 69),
                        "hot": hot, "humid": humid, "dark": dark}}


def build(cfg, seed=7):
    rng, rows, seen, contrast = random.Random(seed), [], set(), {}
    for category, total in COUNTS.items():
        made, local = 0, {}
        while made < total:
            group, event, extra = sample(rng, cfg, category, made)
            scenes = contrast if "contrast" in group else local
            for _ in range(2000):
                # scene 묶음의 두 번째는 같은 상황에서 성격만 바꾼 쌍이다.
                paired = group.startswith("scene") and group in scenes
                if paired:
                    sc, x, active = scenes[group]
                else:
                    sc, x, active = scene(rng, cfg, event), dict(extra), rng.choice(list(cfg["characters"]))
                game = state.new_game(cfg)
                game.active, game.satiety, game.sleeping, game.tickets = active, sc["satiety"], sc["sleeping"], sc["tickets"]
                game.me.traits = {t: rng.randrange(0, 101) for t in state.TRAITS}
                if "template" in x:
                    x["text"] = x.pop("template").format(rng.choice([n for n in game.characters if n != active]))
                ctx = context.build(event, game, sc["sensors"], **x)
                call = rules.decide(ctx)
                if category == "음식 먹기" and call["name"] != "feed":
                    continue
                if "contrast" in group and (ctx["sleeping"] or not
                                            rules.appetite_limit({**ctx, "식탐": 0}) <= ctx["satiety"] - 5
                                            <= rules.appetite_limit({**ctx, "식탐": 100}) - 10):
                    continue
                if category == "조건부 거절" and (call["name"] == "feed" or ctx["sleeping"]):
                    continue
                key = json.dumps(ctx, ensure_ascii=False, sort_keys=True)
                if key not in seen:
                    break
            else:
                raise RuntimeError(f"{category}: 조건에 맞는 예시를 만들지 못함")
            seen.add(key)
            if group.startswith("scene"):
                scenes[group] = (sc, extra, active)
            rows.append({"id": len(rows) + 1, "category": category, "group": group if "contrast" in group else f"{category}/{group}", "input": ctx,
                         "target": call, "reviewed": False, "edited": False})
            made += 1
    split(rows, rng)
    return rows


def split(rows, rng):
    """카테고리별 약 70/15/15. 같은 문장 변형과 성격 쌍(group)은 한쪽에만 둔다."""
    where = {}
    for category in COUNTS:
        groups = list(dict.fromkeys(r["group"] for r in rows if r["category"] == category))
        rng.shuffle(groups)
        groups = [g for g in groups if g not in where]
        n = max(1, round(len(groups) * 0.15))
        where.update({g: "test" if i < n else "validation" if i < 2 * n else "train" for i, g in enumerate(groups)})
    for r in rows:
        r["split"] = where[r["group"]]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="training/data/draft.jsonl")
    p.add_argument("--force", action="store_true", help="검수한 내용이 있어도 덮어씀")
    a = p.parse_args()
    out = Path(a.out)
    if out.exists() and not a.force and '"reviewed": true' in out.read_text(encoding="utf-8"):
        raise SystemExit("검수한 항목이 있어 덮어쓰지 않음 (--force로 강제)")
    rows = build(config.load())
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(len(rows), {s: sum(r["split"] == s for r in rows) for s in ("train", "validation", "test")})


if __name__ == "__main__":
    main()
