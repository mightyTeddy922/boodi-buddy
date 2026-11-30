"""LLM 튜닝 전후 비교. 규칙 대체 없이 모델의 원래 응답만 채점한다.

python -m evaluation.llm_eval --label base|tuned
"""
import argparse
import json
import statistics
import time
from pathlib import Path

from edge import config
from edge.llm.client import LlamaClient


def score(pairs):
    """[(정답, 응답)] → 지표. 호출이 없어야 하는데 부른 비율이 불필요 호출률."""
    need = [(t, c) for t, c in pairs if t]
    none = [c for t, c in pairs if not t]
    ratio = lambda xs: round(sum(xs) / len(xs), 4) if xs else None
    return {"n": len(pairs), "함수명 정확도": ratio([bool(c) and c["name"] == t["name"] for t, c in need]),
            "함수명+인자 정확도": ratio([c == t for t, c in need]),
            "불필요 호출률": ratio([c is not None for c in none])}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", default="training/data/draft.jsonl")
    p.add_argument("--label", required=True)
    a = p.parse_args()
    client = LlamaClient(**{**config.load()["llm"], "timeout_s": 60})
    with open(a.data, encoding="utf-8") as f:
        rows = [r for r in map(json.loads, f) if r["split"] == "test"]
    pairs, ms, speed = [], [], []
    for r in rows:
        start = time.perf_counter()
        try:
            call, _ = client.decide(r["input"])
        except OSError as e:
            raise SystemExit(f"llama-server 응답 없음: {e}")
        ms.append((time.perf_counter() - start) * 1000)
        speed.append(client.last.get("timings", {}).get("predicted_per_second", 0))
        pairs.append((r["target"], call))
    speed = [s for s in speed if s]
    result = {"label": a.label, **score(pairs), "미검수 수": sum(not r["reviewed"] for r in rows),
              "지연 중앙값 ms": round(statistics.median(ms), 1),
              "토큰/초": round(statistics.mean(speed), 1) if speed else None}
    Path("evaluation/results").mkdir(exist_ok=True)
    Path(f"evaluation/results/llm_{a.label}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
