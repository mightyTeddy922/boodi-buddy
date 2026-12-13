"""Report figures for the verified one-pass cohort. Select explicit runs to avoid mixing experiments."""

from pathlib import Path
from collections import Counter
import csv
import json
import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from common import OUT, table, read
from first import rows, save, BLUE, GREEN, GRAY

# This is a dated snapshot for the submitted report. New measurements remain in their run folders.
SELECTION = "603c719991e3daee"
TEST = "20261214-035511-exp03-q8-first-test-638504"
VISION = "20261214-043021-precision-556679"
REPORT = OUT / "report"
INK = "#1f495d"
GRAY = "#708795"


def canvas(w=8.5, h=3.7):
    fig, ax = plt.subplots(figsize=(w, h), layout="constrained")
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=6)
    ax.grid(axis="y", color="#DCE5EA", linewidth=0.8)
    ax.set_axisbelow(True)
    return fig, ax


def curve():
    fig, ax = canvas(h=3.4)
    data = rows(OUT / "epochs.csv")
    for src, name, color in [
        ("functiongemma", "FunctionGemma", GRAY),
        ("qwen3", "Qwen3 exp01", BLUE),
        ("qwen3_exp03", "Qwen3 exp03", GREEN),
    ]:
        items = [r for r in data if r["model"] == src]
        y = [float(r["완전 일치율"]) * 100 for r in items]
        ax.plot(range(1, 5), y, lw=2.6, marker="o", color=color, markersize=7)
        ax.text(4.09, y[-1], f"{name}    {y[-1]:.1f}%", color=color, va="center", fontsize=11, weight="bold")
    ax.set(xlim=(0.87, 5.9), ylim=(0, 100), ylabel="완전 일치율 (%)")
    ax.set_xticks([1, 2, 3, 4], ["1회차", "2회차", "3회차", "4회차"])
    save(fig, "report/learning.png")


def selection():
    data = rows(OUT / f"selection-{SELECTION}.csv")
    if len(data) != 6:
        raise ValueError("선정 실험이 완성되지 않았습니다.")
    fig, ax = canvas(h=3.6)
    for i, r in enumerate(data):
        x = float(r["ms_p95"])
        y = float(r["notebook_exact_pct"])
        color = GREEN if r["frontier"] == "True" else GRAY
        label = (
            r["label"]
            .replace("functiongemma270m", "FG")
            .replace("qwen3_0.6b_", "")
            .replace("-Q4_K_M", " Q4")
            .replace("-Q8_0", " Q8")
        )
        ax.scatter(x, y, color=color, s=98, zorder=4, marker="D" if color == GREEN else "o")
        dx, dy = {"FG Q4": (0, 14), "FG Q8": (-12, -5), "exp01 Q4": (10, -7), "exp03 Q8": (11, 0)}.get(
            label, (11, 2)
        )
        ax.annotate(
            label,
            (x, y),
            xytext=(dx, dy),
            textcoords="offset points",
            color=color,
            va="center",
            ha="right" if dx < 0 else "center" if not dx else "left",
            weight="bold",
            fontsize=11,
        )
    ax.set(xlim=(920, 1145), ylim=(0, 100), xlabel="응답 시간 p95 (ms)", ylabel="완전 일치율 (%)")
    save(fig, "report/pareto.png")


def yolo(run=VISION):
    path = OUT / "yolo" / run
    data = {r["precision"]: r for r in rows(path / "metrics.csv")}
    decision = {r["precision"]: r for r in rows(path / "decision.csv")}
    if set(data) != {"PT", "FP32", "FP16", "INT8"} or set(data) != set(decision):
        raise ValueError("네 구성의 측정값과 선정 결과가 모두 필요합니다.")
    labels = {"PT": "PyTorch FP32", **{k: "TensorRT " + k for k in ["FP32", "FP16", "INT8"]}}
    fig, ax = canvas(h=3.3)
    ax.grid(False)
    max_ms = max(float(r["image_ms_mean"]) for r in data.values())
    for i, key in enumerate(reversed(labels)):
        r = data[key]
        total = float(r["image_ms_mean"])
        infer = float(r["infer_ms_mean"])
        for value, left, color, name in [(infer, 0, INK, "추론"), (total - infer, infer, GREEN, "추론 외")]:
            ax.barh(i, value, left=left, color=color, height=0.66, label=name if i == 0 else None)
            ax.text(
                left + value / 2,
                i,
                f"{value:.2f}",
                ha="center",
                va="center",
                color="white",
                fontsize=10.5,
                weight="bold",
            )
        ax.text(total + max_ms * 0.017, i, f"{total:.2f} ms", va="center", color=INK, weight="bold")
    ax.set_xlim(0, max_ms * 1.22)
    ax.set_ylim(-0.5, 3.58)
    ax.set_yticks(range(4), list(reversed(labels.values())))
    ax.set_xlabel("사진 한 장의 평균 처리 시간 (ms)")
    ax.legend(loc="lower right", bbox_to_anchor=(1, 1), ncol=2, frameon=False, borderpad=0)
    save(fig, "report/vision.png")

    fig, ax = canvas(h=3.65)
    order = sorted(labels, key=lambda k: float(data[k]["image_ms_p95"]))
    x = [float(data[k]["image_ms_p95"]) for k in order]
    y = [float(data[k]["map50_95"]) for k in order]
    span = max(max(x) - min(x), 1)
    gap = max(max(y) - min(y), 0.001)
    selected = read(path / "selection.json")
    lower = max(y) - selected["tolerance"]
    ax.axhspan(lower, max(y) + gap * 0.28, color="#e6f4f1", zorder=-1)
    ax.axhline(lower, color=GREEN, ls="--", linewidth=1)
    xs = [x[i] for i, k in enumerate(order) if decision[k]["pareto"] == "True"]
    ys = [y[i] for i, k in enumerate(order) if decision[k]["pareto"] == "True"]
    ax.plot(xs, ys, color=GREEN, lw=1.4, alpha=0.62, zorder=2)
    for i, key in enumerate(order):
        chosen = key == selected["selected"]
        pareto = decision[key]["pareto"] == "True"
        color = GREEN if pareto else "#4e6272"
        ax.scatter(x[i], y[i], color=color, marker="D" if pareto else "o", s=110 if chosen else 68, zorder=3)
        align = "right" if i == 3 else "left"
        dx = -9 if align == "right" else 9
        dy = -18 if i == 1 else 10
        name = labels[key].replace("TensorRT ", "TRT ") + ("  (선정)" if chosen else "")
        ax.annotate(
            name,
            (x[i], y[i]),
            xytext=(dx, dy),
            textcoords="offset points",
            color=color,
            va="center",
            ha=align,
            weight="bold",
            fontsize=10.5,
        )
    ax.set(
        xlim=(min(x) - span * 0.09, max(x) + span * 0.08),
        ylim=(min(min(y), lower) - gap * 0.23, max(y) + gap * 0.32),
        xlabel="사진 한 장의 처리 시간 p95 (ms)",
        ylabel="음식 5종 mAP50–95",
    )
    ax.ticklabel_format(axis="y", style="plain", useOffset=False)
    save(fig, "report/vision-pareto.png")


def test_chart():
    data = [r for r in rows(OUT / "llm" / TEST / "test-breakdown.csv") if r["group"] == "event"]
    labels = {
        "user_command": "사용자 명령",
        "food_seen": "음식 인식",
        "shake": "흔들기",
        "tick": "정기 점검",
        "env_change": "환경 변화",
        "walk_return": "산책 복귀",
    }
    data.sort(key=lambda r: float(r["exact_pct"]))
    fig, ax = canvas(h=3.4)
    ax.grid(False)
    for i, r in enumerate(data):
        x = float(r["exact_pct"])
        ax.barh(i, x, height=0.62, color=GREEN if i else "#ad5528")
        ax.text(x + 1.3, i, f"{x:.1f}%   ({r['correct']}/{r['n']})", va="center", color=INK)
    ax.set_xlim(0, 128)
    ax.set_yticks(range(len(data)), [labels[r["value"]] for r in data])
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_xlabel("Jetson Q8_0 함수 호출 완전 일치율 (%)")
    save(fig, "report/events.png")
    raw = [json.loads(s) for s in (OUT / "llm" / TEST / "rows.jsonl").read_text().splitlines()]
    counts = Counter()
    for r in raw:
        if not r["notebook_exact"]:
            counts[r["event"], "extra" if not r["gold"] else ("missed" if not r["pred"] else "wrong")] += 1
    table(
        REPORT / "error-types.csv",
        [dict(event=k, **{name: counts[k, name] for name in ["extra", "missed", "wrong"]}) for k in labels],
    )


if __name__ == "__main__":
    REPORT.mkdir(exist_ok=True)
    curve()
    if (OUT / f"selection-{SELECTION}.csv").exists():
        selection()
    if (OUT / "yolo" / VISION / "metrics.csv").exists():
        yolo()
    if (OUT / "llm" / TEST / "test-breakdown.csv").exists():
        test_chart()
