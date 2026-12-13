"""기존 실험 결과만 읽어 CSV와 발표용 그림을 만든다. 새 추론이나 장치 제어는 없다."""

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt

OUT = Path(__file__).resolve().parent
import os

ROOT = Path(
    os.getenv(
        "BOODI_TEAM",
        OUT.parents[1] if (OUT.parents[1] / "llm/runtime.py").exists() else OUT.parent / "boodi-buddy-team",
    )
)
RESULTS = ROOT / "llm/results"
MODELS = {"functiongemma": "FunctionGemma", "qwen3": "Qwen3 exp01", "qwen3_exp03": "Qwen3 exp03"}
NAVY, GREEN, BLUE, GRAY = "#142C44", "#007565", "#2558AC", "#627284"
plt.rcParams.update(
    {
        "font.family": "Noto Sans CJK JP",
        "font.size": 12,
        "text.color": NAVY,
        "axes.labelcolor": GRAY,
        "axes.unicode_minus": False,
        "xtick.color": GRAY,
        "ytick.color": GRAY,
    }
)


def write_csv(name, rows):
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, lineterminator="\n", fieldnames=rows[0].keys())
        out.writeheader()
        out.writerows(rows)


references = {}


def score(path, split):
    with path.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    gold = {r["id"]: r["gold_call"] for r in rows}
    if not gold or len(gold) != len(rows) or gold != references.setdefault(split, gold):
        raise ValueError(f"중복 ID 또는 평가 대상·정답 불일치 {path}")
    flags = [r["exact_ok"].lower() for r in rows]
    if not set(flags) <= {"true", "false"}:
        raise ValueError(path)
    return {
        "correct": flags.count("true"),
        "n": len(flags),
        "exact_pct": round(flags.count("true") * 100 / len(rows), 2),
    }


def panel(title, subtitle, footer):
    fig, ax = plt.subplots(figsize=(12, 6.75))
    fig.subplots_adjust(left=0.095, right=0.96, bottom=0.21, top=0.78)
    fig.text(0.05, 0.89, title, fontsize=22, weight="bold")
    fig.text(0.05, 0.825, subtitle, color=GRAY, fontsize=12)
    fig.text(0.05, 0.047, footer, color=GRAY, fontsize=10.8)
    ax.spines[:].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#DDE6EB")
    ax.tick_params(length=0, pad=8)
    return fig, ax


def save(fig, name):
    fig.savefig(OUT / name, dpi=170, facecolor="white")
    plt.close(fig)


def dominates(a, b):
    return (
        a["size_mib"] <= b["size_mib"]
        and a["correct"] >= b["correct"]
        and (a["size_mib"] < b["size_mib"] or a["correct"] > b["correct"])
    )


variants, tuned = [], []
for folder, label in MODELS.items():
    src = RESULTS / folder
    sizes = json.loads((src / "summary.json").read_text())["gguf"]["MB"]
    for quant in ("Q4_K_M", "Q8_0"):
        variants.append(
            dict(
                model=label,
                gguf=quant,
                size_mib=sizes[quant],
                **score(src / f"server_{quant}_rules41.csv", "rules41"),
            )
        )
    for split in ("val", "test"):
        for stage in ("before", "after"):
            file = src / f"pred_{stage}_{split}.csv"
            if file.exists():
                tuned.append(dict(model=label, split=split, stage=stage, **score(file, split)))
for item in variants:
    item["pareto_size_accuracy"] = not any(dominates(other, item) for other in variants)
write_csv("llm-gguf.csv", variants)
write_csv("llm-tuning.csv", tuned)

fig, ax = panel(
    "튜닝 전후의 함수 호출 완전 일치율",
    "검증 세트 247건  ·  모델의 함수명 및 인자가 정답과 일치한 비율  ·  Guard 적용 전",
    "원본 평가 CSV의 exact_ok 기준이다. exp03은 힌트와 시스템 프롬프트도 변경했다. 독립 테스트 240건의 결과와 구분한다.",
)
for i, stage in enumerate(("before", "after")):
    group = [r for r in tuned if r["split"] == "val" and r["stage"] == stage]
    bars = ax.bar(
        [j + (i - 0.5) * 0.38 for j in range(3)],
        [r["exact_pct"] for r in group],
        width=0.33,
        color=["#87A8C6", GREEN][i],
        label=["튜닝 전", "튜닝 후"][i],
    )
    ax.bar_label(bars, labels=[f"{r['exact_pct']:.1f}%  ({r['correct']}건)" for r in group], padding=5)
ax.set(ylim=(0, 100), ylabel="완전 일치율 (%)")
ax.set_xticks(range(3), list(MODELS.values()))
ax.legend(loc="upper left", ncol=2, frameon=False)
save(fig, "llm-tuning.png")

fig, ax = panel(
    "GGUF 용량과 함수 호출 완전 일치율",
    "동일한 검증 사례 41건  ·  왼쪽일수록 작고, 위쪽일수록 정확함",
    "실선은 두 지표에서 다른 후보에 밀리지 않는 구성을 잇는다. 파일 크기만 사용했으며 실행 메모리와 Jetson 지연은 반영하지 않았다.",
)
front = sorted((r for r in variants if r["pareto_size_accuracy"]), key=lambda r: r["size_mib"])
ax.plot([r["size_mib"] for r in front], [r["exact_pct"] for r in front], color=GREEN, lw=2, alpha=0.55)
for row in variants:
    x, y, name = row["size_mib"], row["exact_pct"], row["model"]
    q4, win = row["gguf"].startswith("Q4"), row["pareto_size_accuracy"]
    col = GREEN if win else GRAY
    ax.scatter(x, y, s=132, color=col if win else "white", edgecolors=col, lw=2.3, zorder=3)
    dx, dy, align = (12, -14, "left") if q4 else (-12, 14, "right")
    if not win:
        dy = -6
    if name == "FunctionGemma":
        dx, dy, align = (-13, 10, "right") if q4 else (13, -4, "left")
    label = f"{name}  {'Q4_K_M' if q4 else 'Q8_0'}\n{row['exact_pct']:.1f}%  ·  {x:.1f} MiB"
    ax.annotate(
        label,
        (x, y),
        xytext=(dx, dy),
        textcoords="offset points",
        ha=align,
        va="center",
        fontsize=11,
        color=col,
        weight="bold" if win else "normal",
    )
ax.set(xlim=(90, 650), ylim=(0, 100), xlabel="GGUF 파일 크기 (MiB)", ylabel="완전 일치율 (%)")
save(fig, "llm-pareto.png")

source = json.loads((OUT / "inputs/benchmark.json").read_text())
vision = []
for model, row in source["결과"].items():
    vision.append(
        dict(
            runtime=model if "PyTorch" in model else "TensorRT " + model,
            map50=row["음식 mAP50"],
            map50_95=row["음식 mAP50-95"],
            infer_mean_ms=row["추론 ms(평균)"],
            image_mean_ms=row["전체 ms(평균)"],
            image_p95_ms=row["전체 ms(p95)"],
            fps=row["FPS(1장씩)"],
        )
    )
write_csv("yolo.csv", vision)
c = source["조건"]
fig, ax = panel(
    "YOLO26n 추론 시간과 사진 한 장의 처리 시간",
    f"Jetson Orin Nano  ·  음식 평가 사진 {c['평가 사진 수']}장  ·  입력 {c['imgsz']}  ·  배치 {c['batch']}  ·  단위 ms",
    "사진 처리에는 파일 읽기와 전후처리가 포함된다. 런타임과 정밀도가 함께 달라졌으며, 카메라부터 기기 동작까지의 지연은 별도로 측정해야 한다.",
)
cols = ("infer_mean_ms", "image_mean_ms", "image_p95_ms")
for i, v in enumerate(vision):
    pos = [j + (i - (len(vision) - 1) / 2) * 0.72 / len(vision) for j in range(3)]
    bars = ax.bar(
        pos,
        [v[k] for k in cols],
        width=0.62 / len(vision),
        color=[BLUE, GREEN, "#AE5C17", "#8B64B5"][i],
        label=f"{v['runtime']}   ·   mAP50 {v['map50']:.3f}",
    )
    ax.bar_label(bars, fmt="%.2f", padding=4, fontsize=11)
ax.set_xticks(range(3), ("추론 평균", "사진 처리 평균", "사진 처리 p95"))
ax.set_ylim(0, max(v[k] for v in vision for k in cols) * 1.28)
ax.legend(frameon=False, loc="upper left", ncol=2)
save(fig, "yolo-timing.png")
print(
    "검증한 구성", len(variants), "개 / 파레토 후보", len(front), "개 / YOLO 실행 환경", len(vision), "개"
)
