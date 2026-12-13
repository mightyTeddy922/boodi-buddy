"""동일한 FP16 검출 결과에서 온습도와 그로부터 만든 힌트를 제외한 효과를 비교한다."""
import argparse
import csv
import json
import random
from pathlib import Path

import requests

from common import signature, start, table
from jetson.ai_bridge import build_situation
from llm.data_gen.rules import decide
from llm.runtime import LLMRuntime, parse_response
from llm.thresholds import LOW_CONF

PET = dict(pet_id=2, name="한성냥이", character_code="nyangi", satiety=30, happiness=50,
           energy=50, sleeping=0, traits_json=dict(appetite=40, activity=60, pickiness=80,
                                                   liked_foods=["apple"], disliked_foods=["carrot"]))


def inputs(runtime, row, temp):
    # 프레임별 ID는 모든 조건에서 동일하다.
    frame = int(row["frame"])
    vision = {"food": "banana", "conf": float(row["conf"]), "person": json.loads(row["person"].lower())}
    situation = build_situation(PET, f"frame-{frame}", "food_seen", environment=(temp, 55), vision=vision)
    body, sent, issues = runtime.build_request(situation)
    if issues:
        raise ValueError(issues)
    return body, sent


def blind(body, sent):
    # 실서비스 Guard는 온습도가 필요하므로 모델에 보내는 입력에서만 제거한다.
    reduced = {k: v for k, v in sent.items() if k != "env"}
    reduced["hint"] = {k: v for k, v in sent["hint"].items() if k != "hot"}
    return {**body, "messages": [body["messages"][0], {"role": "user", "content": json.dumps(reduced, ensure_ascii=False)}]}


def eligible(rows):
    bananas = [r for r in rows if int(r["trial"]) == 1 and r["gold"] == "banana"]
    if len(bananas) != 45 or len({r["frame"] for r in bananas}) != 45:
        raise ValueError("평가 사진 중 바나나 45장 필요")
    return [r for r in bananas if r["label"] == "banana" and LOW_CONF <= float(r["conf"]) <= 1]


def predict(http, rt, body):
    r = http.post(rt.url + "/v1/chat/completions", json=body, timeout=rt.timeout)
    r.raise_for_status()
    return parse_response(r.json())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path)
    parser.add_argument("--url", required=True, help="local exp04 Q8_0 llama-server")
    args = parser.parse_args()
    rt = LLMRuntime("exp04", url=args.url.rstrip("/"), guard_mode="validate")
    rt.ensure_server()
    with args.frames.open(encoding="utf-8-sig") as f:
        frames = eligible(csv.DictReader(f))
    if not frames:
        raise ValueError("no usable banana detection")
    d = start("profile", "fusion")
    data = []
    rng = random.Random(12)
    with requests.Session() as http:
        for row in frames:
            pairs = {t: inputs(rt, row, t) for t in (24, 31)}
            bodies = {str(t): b for t, (b, _) in pairs.items()}
            bodies["camera"] = blind(*pairs[24])
            if bodies["camera"] != blind(*pairs[31]):
                raise ValueError("temperature leaked into camera-only input")
            order = list(bodies)
            rng.shuffle(order)
            for mode in order:
                body = bodies[mode]
                calls, text, error = predict(http, rt, body)
                for temp in ([24, 31] if mode == "camera" else [int(mode)]):
                    sent = pairs[temp][1]
                    rule, expected = decide(sent)
                    guarded = None
                    if mode != "camera":
                        rec = rt.guard.check(sent, calls, text, llm_error=error)
                        guarded = rec.get("executed_call") == expected
                    data.append(dict(frame=row["frame"], degrees=temp, input="camera" if mode == "camera" else "fusion",
                                     rule=rule, input_hash=signature(body), error=error or "",
                                     raw_call=calls[0]["name"] if len(calls) == 1 else "none_or_multiple",
                                     exact=not error and calls == [expected], guarded_exact=guarded))
    table(d / "pairs.csv", data)
    print(len(frames), "frames,", len(frames)*3, "requests")


if __name__ == "__main__":
    main()
