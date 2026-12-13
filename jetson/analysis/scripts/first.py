"""Rebuild the first training report without model execution."""

from collections import defaultdict, Counter
import csv
import json
import math
from pathlib import Path
import random
import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from common import OUT, read, table, stats
from protocol import SEED, LLM, dataset

BLUE = "#285a99"
GREEN = "#067362"
GRAY = "#8396a7"
plt.rcParams.update(
    {
        "font.family": "Noto Sans CJK JP",
        "font.size": 11,
        "text.color": "#173144",
        "axes.labelcolor": "#173144",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.unicode_minus": False,
    }
)


def rows(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def save(fig, name):
    fig.savefig(OUT / name, dpi=175, facecolor="white")
    plt.close(fig)


def interval(left, right, groups):
    """Paired change, resampling whole groups to preserve linked examples."""
    rng = random.Random(SEED)
    blocks = defaultdict(list)
    if set(left) != set(right) or set(left) != set(groups):
        raise ValueError("평가 ID 확인 필요")
    for i in groups:
        blocks[groups[i]].append(int(right[i]) - int(left[i]))
    sums = [(sum(g), len(g)) for g in blocks.values()]
    samples = []
    for _ in range(3000):
        conf = rng.choices(sums, k=len(sums))
        samples.append(100 * sum(c[0] for c in conf) / sum(c[1] for c in conf))
    samples.sort()
    return dict(
        n=len(groups),
        groups=len(blocks),
        delta_pp=round(100 * (sum(right.values()) - sum(left.values())) / len(left), 2),
        lo95=round(samples[74], 2),
        hi95=round(samples[2924], 2),
        gained=sum(not left[i] and right[i] for i in groups),
        lost=sum(left[i] and not right[i] for i in groups),
    )


def validation():
    groups = {r["id"]: r["group"] for r in dataset("exp03", "val")}
    pairs = []
    after = {}
    for name in ("functiongemma", "qwen3", "qwen3_exp03"):
        before, after[name] = [
            {r["id"]: r["exact_ok"] == "True" for r in rows(LLM / f"results/{name}/pred_{stage}_val.csv")}
            for stage in ("before", "after")
        ]
        pairs.append(
            dict(before=name + "_before", after=name + "_after", **interval(before, after[name], groups))
        )
    pairs.append(
        dict(
            before="qwen3_after",
            after="qwen3_exp03_after",
            **interval(after["qwen3"], after["qwen3_exp03"], groups),
        )
    )
    table(OUT / "val-paired.csv", pairs)


def epochs():
    fig, axes = plt.subplots(1, 2, figsize=(12, 5), layout="constrained")
    all_rows = []
    for source, name, c in [
        ("functiongemma", "FunctionGemma", GRAY),
        ("qwen3", "Qwen3 exp01", BLUE),
        ("qwen3_exp03", "Qwen3 exp03", GREEN),
    ]:
        raw = read(LLM / f"results/{source}/epoch_eval.json")
        for r in raw:
            all_rows.append(dict(model=source, **r))
        it = [r["epoch"] for r in raw]
        axes[0].plot(
            it, [r["완전 일치율"] * 100 for r in raw], marker="o", label=name, color=c, linewidth=2.5
        )
        axes[1].plot(it, [r["val_loss"] for r in raw], marker="o", label=name, color=c, linewidth=2.5)
    for ax, lab in zip(axes, ["함수 완전 일치율 (%)", "검증 손실"]):
        ax.set(xticks=[1, 2, 3, 4], xlabel="Epoch", ylabel=lab)
        ax.grid(axis="y", alpha=0.2)
    axes[0].set_ylim(0, 100)
    axes[1].legend(frameon=False)
    fig.suptitle("1차 학습 중 검증 성능   ·   동일 247문항", fontsize=16)
    table(OUT / "epochs.csv", all_rows)
    save(fig, "epochs.png")


def chart_test():
    data = rows(OUT / "colab-test.csv")
    fig, ax = plt.subplots(figsize=(9, 4.8), layout="constrained")
    for i, stage in enumerate(["before", "after"]):
        chosen = [r for r in data if r["stage"] == stage]
        vals = [float(r["함수 호출 완전 일치율"]) for r in chosen]
        bars = ax.bar(
            [x + 0.35 * (i - 0.5) for x in range(2)],
            vals,
            width=0.32,
            color=[GRAY, GREEN][i],
            label=["튜닝 전", "1차 튜닝 후"][i],
        )
        ax.bar_label(bars, labels=[f"{v:.2f}%" for v in vals], padding=3)
    ax.set_xticks([0, 1], ["Qwen3 exp01", "Qwen3 exp03  ·  힌트 포함"])
    ax.set_ylim(0, 104)
    ax.set(ylabel="함수 호출 완전 일치율 (%)", title="Colab  ·  동일 Test 240건  ·  양자화 전")
    ax.legend(loc="upper left", frameon=False)
    save(fig, "colab-test.png")


def selection(items):
    for file in OUT.glob("selection-*.csv"):
        group = rows(file)
        if not group or group[0]["protocol"] != "notebook" or len(group) != 6:
            continue
        group.sort(key=lambda r: r["model"])
        labels = [
            r["label"]
            .replace("functiongemma270m", "FunctionGemma")
            .replace("qwen3_0.6b_", "Qwen3 ")
            .replace("-Q4_K_M", " Q4")
            .replace("-Q8_0", " Q8")
            for r in group
        ]
        fig, axes = plt.subplots(1, 3, figsize=(13, 5), layout="constrained", sharey=True)
        for ax, (field, unit, factor) in zip(
            axes,
            [
                ("notebook_exact_pct", "완전 일치율 (%)", 1),
                ("ms_p95", "응답 p95 (ms)", 1),
                ("power_mw", "보드 평균 전력 (W)", 0.001),
            ],
        ):
            values = [float(r[field]) * factor if r.get(field) else 0 for r in group]
            bars = ax.barh(
                labels,
                values,
                height=0.58,
                color=[GREEN if r.get("frontier") == "True" else BLUE for r in group],
            )
            ax.bar_label(
                bars,
                labels=[f"{x:,.1f}" if r.get(field) else "—" for x, r in zip(values, group)],
                padding=4,
            )
            ax.set_xlim(0, max(1, max(values)) * 1.27)
            ax.set_title(unit)
            ax.spines[:].set_visible(False)
            ax.set_xticks([])
            ax.tick_params(length=0)
        axes[0].invert_yaxis()
        fig.suptitle(
            f"Jetson  ·  {group[0]['split']}  ·  {group[0]['repeat']}회  |  초록은 정확도와 지연의 파레토 후보",
            fontsize=15,
        )
        save(fig, file.stem + ".png")


def test_breakdown(item):
    path = OUT / "llm" / item["run"]
    raw = [json.loads(s) for s in (path / "rows.jsonl").read_text().splitlines()]
    groups = defaultdict(list)
    for r in raw:
        for key in ("event", "character", "rule"):
            groups[key, r[key]].append(r)
    report = []
    for (k, v), rs in sorted(groups.items()):
        n = len(rs)
        correct = sum(x["notebook_exact"] for x in rs)
        report.append(
            dict(
                group=k,
                value=v,
                n=n,
                correct=correct,
                exact_pct=round(correct * 100 / n, 2),
                ms_p95=stats(r["ms"] for r in rs)["p95"],
            )
        )
    table(path / "test-breakdown.csv", report)
    # Keep mistakes inspectable without distributing text or training prompts.
    table(
        path / "mistakes.csv",
        [
            dict(
                id=r["id"],
                event=r["event"],
                rule=r["rule"],
                error=r["error"],
                gold=json.dumps(r["gold"], ensure_ascii=False),
                pred=json.dumps(r["pred"], ensure_ascii=False),
            )
            for r in raw
            if not r["notebook_exact"]
        ],
    )
    events = [r for r in report if r["group"] == "event"]
    fig, ax = plt.subplots(figsize=(9, 4.4), layout="constrained")
    bars = ax.barh([r["value"] for r in events], [r["exact_pct"] for r in events], color=GREEN, height=0.65)
    ax.bar_label(
        bars, labels=[f"{r['exact_pct']:.1f}%   ({r['correct']}/{r['n']})" for r in events], padding=4
    )
    ax.set_xlim(0, 122)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_title(f"Jetson  ·  {item['model']}  ·  Test 이벤트별 완전 일치율")
    save(fig, path.relative_to(OUT) / "test-by-event.png")


def main():
    validation()
    epochs()
    chart_test()
    if (OUT / "functions.csv").exists():
        items = rows(OUT / "functions.csv")
        selection(items)
        for r in items:
            if (
                r["protocol"] == "notebook"
                and r["split"] == "test"
                and r["full"] == "True"
                and r["transport_errors"] == "0"
            ):
                test_breakdown(r)


if __name__ == "__main__":
    main()
