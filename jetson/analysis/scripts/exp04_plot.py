"""exp04 검증 요약표에서 판단과 보고 통과율을 독립적으로 표시한다."""
import argparse
import csv
from pathlib import Path

from first import plt, GREEN, BLUE, GRAY


def plot(source: Path, target: Path) -> None:
    with source.open(encoding="utf-8-sig") as f:
        data = list(csv.DictReader(f))
    fig, axes = plt.subplots(1, 2, figsize=(8.5, 3.25))
    fig.subplots_adjust(left=.18, right=.96, bottom=.17, top=.78, wspace=.18)
    for i, ax in enumerate(axes):
        ax.set_title(("함수·인자 완전 일치", "실행 결과 보고 자동 검사")[i], loc="left",
                     fontsize=12, pad=14, fontweight="bold")
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#DFE8EC")
        for j, row in enumerate(data):
            n = int(row["first_n"]) if i == 0 else sum(int(row[t + "_n"]) for t in ("success", "failed", "unknown"))
            k = int(row["report_ok" if i else "first_ok"])
            x = k * 100 / n
            color = GRAY if j == 0 else (GREEN if row.get("selected") == "yes" else BLUE)
            ax.barh(j, x, height=.56, color=color)
            ax.text(x - 2 if x > 44 else x + 2, j, f"{k}/{n}", va="center",
                    ha="right" if x > 44 else "left", color="white" if x > 44 else "#173144",
                    fontsize=10, fontweight="bold")
        ax.set_yticks(range(len(data)), [r["label"].replace("-", " ") if i == 0 else "" for r in data])
        ax.set_xticks([0, 25, 50, 75, 100], ["0", "25", "50", "75", "100%"])
        ax.set_xlim(0, 100)
        ax.invert_yaxis()
        ax.tick_params(length=0, pad=7, labelsize=10)
        ax.spines[:].set_visible(False)
    fig.savefig(target, dpi=190, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv", type=Path)
    p.add_argument("png", type=Path)
    args = p.parse_args()
    plot(args.csv, args.png)
