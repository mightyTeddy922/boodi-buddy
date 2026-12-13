"""Summarize real runtime / browser durations without retaining user inputs."""

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from common import pct, start, stats, table

STAGES = ["vision_ms", "first_ms", "guard_ms", "ble_ms", "state_ms", "second_ms"]


def extract(path):
    for line in path.read_text().splitlines():
        if "BOODI_TIMING " in line:
            line = line.split("BOODI_TIMING ", 1)[1]
        elif not line.startswith("{"):
            continue
        sample = json.loads(line)
        if not ("browser_ms" in sample or "runtime_ms" in sample):
            continue
        row = {k: sample.get(k, "none") for k in ["origin", "event", "status", "action", "report"]}
        browser = row["origin"] == "browser"
        row["total_ms"] = sample["browser_ms" if browser else "runtime_ms"]
        for key in ["commands", "confirmed"] + STAGES:
            row[key] = sample.get(key, 0)
        if any(
            not math.isfinite(row[k]) or row[k] < 0 for k in ["commands", "confirmed", "total_ms"] + STAGES
        ):
            raise ValueError("측정 시간 오류")
        other = row["total_ms"] - sum(row[k] for k in STAGES)
        if other < -0.01 or row["confirmed"] > row["commands"]:
            raise ValueError("구간 중복 또는 ACK 개수 확인 필요")
        if not browser:
            row["other_ms"] = max(0.0, other)
        yield row


def summarize(data):
    groups = defaultdict(list)
    keys = ["variant", "origin", "event", "action", "status", "report"]
    for r in data:
        groups[tuple(r[k] for k in keys)].append(r)
    result = []
    for g, rows in groups.items():
        info = dict(zip(keys, g))
        info.update(
            n=len(rows),
            commands=sum(r["commands"] for r in rows),
            ack_success_pct=pct(sum(r["confirmed"] for r in rows), sum(r["commands"] for r in rows)),
        )
        for k in ["total_ms"] if info["origin"] == "browser" else ["total_ms"] + STAGES + ["other_ms"]:
            info.update({k + "_" + key: v for key, v in stats(r[k] for r in rows).items()})
            if k in STAGES:
                info[k + "_invoked"] = sum(r[k] > 0 for r in rows)
        result.append(info)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", nargs="+", type=Path, help="파일 하나가 한 조건. 파일명이 조건 이름.")
    a = p.parse_args()
    if len({f.stem for f in a.files}) != len(a.files):
        p.error("조건 이름을 구분해 주세요.")
    data = []
    for f in a.files:
        rows = list(extract(f))
        if not rows:
            p.error(f"계측 결과 없음 {f}")
        data.extend(dict(variant=f.stem, **r) for r in rows)
    d = start("trace", "latency")
    table(d / "events.csv", data)
    summary = summarize(data)
    table(d / "breakdown.csv", summary)
    for origin in ("browser", "runtime"):
        group = [r for r in summary if (r["origin"] == "browser") == (origin == "browser")]
        if not group:
            continue
        import matplotlib

        matplotlib.use("Agg")
        from matplotlib import pyplot as plt

        fig, ax = plt.subplots(figsize=(12, max(4, len(group) * 0.5 + 2)), layout="constrained")
        names = [
            " / ".join(r[k] for k in ("variant", "origin", "event", "action", "status", "report"))
            for r in group
        ]
        left = [0] * len(group)
        for key in ["total_ms"] if origin == "browser" else STAGES + ["other_ms"]:
            v = [r[key + "_mean"] for r in group]
            ax.barh(names, v, left=left, label=key[:-3])
            left = [x + y for x, y in zip(left, v)]
        ax.set(title=origin + "   /   per-event mean", xlabel="ms")
        ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.06), ncol=4)
        fig.savefig(d / (origin + ".png"), dpi=155)
        plt.close(fig)


if __name__ == "__main__":
    main()
