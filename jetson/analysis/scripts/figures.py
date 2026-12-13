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
VISION = "20261214-034912-precision-114116"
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
        ax.text(
            4.09, y[-1], f"{name}    {y[-1]:.1f}%", color=color, va="center", fontsize=11, weight="bold"
        )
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


def yolo():
    data = {r["precision"]: r for r in rows(OUT / "yolo" / VISION / "metrics.csv")}
    fig, ax = canvas(h=2.45)
    ax.grid(False)
    for i, key in enumerate(["FP16", "PT"]):
        r = data[key]
        total = float(r["image_ms_mean"])
        infer = float(r["infer_ms_mean"])
        rest = total - infer
        for value, left, color, label in [(infer, 0, INK, "추론"), (rest, infer, GREEN, "추론 외")]:
            ax.barh(i, value, left=left, color=color, height=0.54)
            ax.text(
                left + value / 2,
                i,
                f"{label} {value:.2f}",
                ha="center",
                va="center",
                color="white",
                fontsize=10.5,
            )
        ax.text(total + 0.6, i, f"{total:.2f} ms", va="center", color=INK, weight="bold")
    ax.set_xlim(0, 47)
    ax.set_ylim(-0.55, 1.55)
    ax.set_yticks([0, 1], ["TensorRT FP16", "PyTorch FP32"])
    ax.set_xlabel("사진 한 장의 평균 처리 시간 (ms)")
    save(fig, "report/vision.png")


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
