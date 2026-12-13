"""보고서와 저장소의 그림을 공개 CSV에서 다시 그린다."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.ticker import ScalarFormatter

from bottleneck import ROOT, aggregate, rows, values

INK, GRAY = "#192f46", "#526273"
TEAL, BLUE, GOLD, LIGHT = "#086e65", "#2854a1", "#a94c15", "#afbdcb"
plt.rcParams.update({"font.family": "Noto Sans CJK JP", "font.size": 12, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.spines.left": False, "axes.spines.bottom": False,
                     "axes.labelcolor": INK, "axes.titlecolor": INK, "axes.titleweight": "bold",
                     "text.color": INK, "xtick.color": GRAY, "ytick.color": GRAY,
                     "axes.unicode_minus": False})


def bars(data, path):
    fig, ax = plt.subplots(figsize=(9, 3.65))
    fig.subplots_adjust(left=.14, right=.96, bottom=.24, top=.78)
    fig.text(.035, .89, "밥 주기 요청의 평균 처리 시간", fontsize=17, weight="bold")
    fig.text(.964, .90, "Jetson  |  사진 재생 · 가상 ACK  |  각 10건", ha="right", color=GRAY)
    ax.set_xlim(0, 4400)
    ax.set_ylim(-.6, 1.6)
    ax.set_xticks([0, 1000, 2000, 3000, 4000], ["0", "1,000", "2,000", "3,000", "4,000 ms"])
    ax.set_yticks([1, 0], ["인식 확정", "미검출"], weight="bold")
    ax.set_axisbelow(True)
    ax.grid(axis="x", color="#e1e8ef")
    ax.tick_params(length=0, pad=7)
    for y, case in [(1, "hit"), (0, "miss")]:
        r = data[case]
        total = r["runtime_ms"]["mean"]
        left = 0
        for key, label, color in [("vision_ms", "영상 판정", TEAL), ("first_ms", "1차 판단", BLUE),
                                  ("second_ms", "2차 보고", GOLD), (None, "검증 · 가상 응답 · 기타", LIGHT)]:
            width = r[key]["mean"] if key else total-left
            ax.barh(y, width, left=left, height=.58, color=color, label=label if y else None)
            if width > 380:
                ax.text(left+width/2, y, f"{width:,.0f}", color="white", ha="center", va="center", weight="bold")
            left += width
        ax.text(total+65, y, f"{total:,.0f} ms", weight="bold", va="center")
    fig.legend(loc="lower center", ncol=4, frameon=False, handlelength=1.15, handleheight=.9)
    fig.savefig(path, dpi=200)
    plt.close(fig)


def models(data, root):
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, 4.45))
    fig.subplots_adjust(left=.09, right=.97, bottom=.19, top=.76, wspace=.32)
    for ax in (left, right):
        ax.set_axisbelow(True)
        ax.grid(color="#e1e8ef")
        ax.tick_params(length=0)
    timing = rows(root / "timing.csv")
    for is_first, name, color in [(True, "판단", BLUE), (False, "보고", GOLD)]:
        batch = [r for r in timing if (r["outcome"] == "first") == is_first]
        left.scatter(values(batch, "tokens"), values(batch, "decode_ms"), s=23, alpha=.7, color=color,
                     label=f"{name} {len(batch)}건", edgecolors="none")
    left.set(xlabel="출력 토큰 수", ylabel="토큰 생성 시간 (ms)", xlim=(0, 71), ylim=(0, 1000))
    left.set_title("exp04 Q8_0  |  출력 길이와 지연", loc="left", pad=17, fontsize=14)
    left.legend(loc="upper left", frameon=False)
    conv = rows(root / "engine/conv.csv")
    bw, peak, ridge = data["copy_gb_s"], data["gemm_gflops"], data["ridge"]
    right.loglog([1, ridge, 410], [bw, peak, peak], color=INK, linewidth=2.1)
    right.axvline(ridge, color=GOLD, linestyle="--", linewidth=1.1)
    right.scatter(values(conv, "flops_per_byte"), values(conv, "nominal_gflops"), s=26, color=TEAL, alpha=.72,
                  edgecolors="none")
    right.set(xlim=(1, 410), ylim=(1, 14000), xlabel="추정 연산 집약도 (FLOP/byte)", ylabel="GFLOP/s")
    right.set_title("YOLO FP16  |  합성곱의 Roofline 추정", loc="left", pad=17, fontsize=14)
    right.set_xticks([1, 3, 10, 30, 100, 300])
    right.xaxis.set_major_formatter(ScalarFormatter())
    right.text(ridge*.87, 6, f"분기점 {ridge:.1f}", color=GOLD, ha="right")
    fig.text(.5, .942, "Jetson에서 측정한 토큰 생성 시간과 합성곱 성능", weight="bold", fontsize=16, ha="center")
    fig.text(.5, .025, "실선은 메모리 복사와 행렬곱의 실측 기준선이다. 합성곱의 바이트 수는 텐서 크기로 추정했다.",
             color=GRAY, ha="center", fontsize=11.5)
    fig.savefig(root / "models.png", dpi=200)
    plt.close(fig)


def kernel_plot(data, root):
    """실측 커널의 시간 구성과 스레드 블록 분포를 같은 계측 범위로 표시한다."""
    kernels = rows(root / "engine/kernels.csv")
    launches = rows(root / "engine/launches.csv")
    fig, (ax, grid) = plt.subplots(1, 2, figsize=(10, 4.45), gridspec_kw={"width_ratios": [1, 1.1]})
    fig.subplots_adjust(left=.16, right=.97, bottom=.21, top=.74, wspace=.37)
    labels = {"conv_gemm": "합성곱·행렬곱", "layout": "텐서 배치 변환", "pointwise": "원소별 연산", "other": "기타"}
    for idx, name in enumerate(labels):
        group = data["families"][name]
        for dy, key, tag, color in [(-.18, "share_pct", "커널 시간", BLUE), (.18, "l2_pct", "L2 요청량", TEAL)]:
            val = group[key]
            ax.barh(idx+dy, val, color=color, height=.31, label=tag if idx == 0 else None)
            ax.text(val+1.6, idx+dy, f"{val:.1f}%", va="center", weight="bold", fontsize=11)
    ax.set_yticks(range(len(labels)), list(labels.values()))
    ax.set_xlim(0, 91)
    ax.invert_yaxis()
    ax.set_xticks([])
    ax.tick_params(length=0)
    ax.legend(loc="upper center", ncol=2, bbox_to_anchor=(.45, .01), frameon=False, handlelength=1.1)
    ax.set_title("연산 종류별 시간과 요청량 비중", loc="left", pad=13, fontsize=13)
    grid.set_title("커널 호출별 L2 요청량과 실행 시간", loc="left", pad=13, fontsize=13)
    sms = data["sm_count"]
    for small, color, label in [(False, BLUE, f"블록 {sms}개 이상"), (True, GOLD, f"블록 {sms}개 미만")]:
        slots = [i for i,r in enumerate(kernels) if (int(r["grid"]) < sms) == small]
        samples = [launches[i::len(kernels)] for i in slots]
        x = [sum(values(b, "l2_sectors"))*32/len(b)/2**20 for b in samples]
        y = [sum(values(b, "ns"))/len(b)/1000 for b in samples]
        grid.scatter(x, y, color=color, alpha=.7, edgecolors="none", s=30, label=label)
    grid.set_axisbelow(True)
    grid.grid(color="#e1e8ef")
    grid.set_ylabel("μs", rotation=0, labelpad=12)
    grid.set_xlabel("L2 요청량 (MiB)")
    grid.set_ylim(bottom=0)
    grid.tick_params(length=0)
    grid.legend(frameon=False, loc="upper right", fontsize=10, markerscale=1.3)
    fig.text(.5, .92, "YOLO26n FP16  |  GPU 커널 시간과 L2 캐시 요청량", weight="bold", fontsize=16, ha="center")
    fig.text(.5, .022, f'각 점은 같은 순번의 커널 호출 {data["sequences"]}회를 평균한 값이다. '
             'L2 요청량은 캐시 적중을 포함한 섹터 수에 32바이트를 곱해 구했다.',
             color=GRAY, ha="center", fontsize=11)
    fig.savefig(root / "kernels.png", dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=ROOT)
    args = parser.parse_args()
    summary = aggregate(args.root)
    bars(summary["replay"], args.root / "replay.png")
    models(summary["roofline"], args.root)
    if "kernel_profile" in summary:
        kernel_plot(summary["kernel_profile"], args.root)
