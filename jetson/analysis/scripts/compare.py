"""Tabulate completed runs. Do not combine different samples, caches, tasks or hardware."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from common import OUT, pct, read, signature, stats, table, write


def grouped(rows, field):
    groups = defaultdict(list)
    for r in rows:
        groups[r[field]].append(r)
    return groups


def rate(rows, k):
    return pct(sum(bool(r[k]) for r in rows), len(rows))


def measures(rows):
    # A truncated generation still cost time. Only exclude failed HTTP/JSON requests.
    timed = [
        r
        for r in rows
        if not r["error"]
        or r["error"] in {"truncated", "bad_tool_json", "stray_tool_tag", "empty", "bad_response"}
    ]
    return dict(
        n=len(rows),
        errors=sum(bool(r["error"]) for r in rows),
        transport_errors=len(rows) - len(timed),
        **{
            key + "_" + q: v
            for key in ["ms", "tokens_s", "prompt_ms", "decode_ms"]
            for q, v in stats(r.get(key) for r in timed).items()
            if q in ("mean", "p50", "p95")
        },
    )


def function_metrics(rows):
    needed = [r for r in rows if r["needs_call"]]
    unneeded = [r for r in rows if not r["needs_call"]]
    return dict(
        **measures(rows),
        correct=sum(r["exact"] for r in rows),
        exact_pct=rate(rows, "exact"),
        name_pct=rate(rows, "name_ok"),
        format_pct=rate(rows, "format_ok"),
        text_presence_pct=rate(rows, "text_presence_ok"),
        args_given_name_pct=rate([r for r in needed if r["name_ok"]], "args_ok"),
        missed_pct=rate(needed, "miss"),
        unneeded_call_pct=rate(unneeded, "extra"),
        guard_pct=rate(rows, "guard_ok"),
        changed_pct=rate(rows, "changed"),
    )


def reports(rows, human):
    result = []
    for outcome, samples in grouped(rows, "outcome").items():
        checks = [human.get((r["id"], r["repeat"], outcome), {}) for r in samples]
        line = dict(
            outcome=outcome,
            **measures(samples),
            re_call_pct=rate(samples, "re_call"),
            auto_pass_pct=rate(samples, "pass_auto") if outcome == "success" else None,
        )
        for key in ("action_ok", "reason_ok", "tone_ok", "false_success"):
            votes = [c.get(key) for c in checks if c.get(key) in (1, 0, "1", "0")]
            line[key + "_n"] = len(votes)
            line[key + "_pct"] = pct(sum(map(int, votes)), len(votes))
        result.append(line)
    return result


def frontier(items, x, y):
    return [
        not any(b[x] <= a[x] and b[y] >= a[y] and (b[x] < a[x] or b[y] > a[y]) for b in items)
        for a in items
    ]


def load_run(path):
    meta = read(path / "config.json")
    data = [json.loads(l) for l in (path / "rows.jsonl").read_text().splitlines()]
    if len(data) != read(path / "complete.json")["requests"]:
        raise ValueError(f"불완전한 실험 {path}")
    env = read(path / "environment.json")
    resources = read(path / "resources.json")
    protocol = meta.get("protocol", "runtime")
    info = dict(
        run=path.name,
        protocol=protocol,
        model=meta["model"],
        label=meta["label"],
        stage=meta["stage"],
        profile=meta["profile"],
        split=meta["split"],
        source=meta["source"],
        task=meta["task"],
        size_mib=round(meta["size_mib"], 2),
        full=meta["full"],
        repeat=meta["repeats"],
        peak_ram_mb=resources["ram_mb"].get("max"),
        power_mw=resources["board_mw"].get("mean"),
    )
    fn = [r for r in data if r["task"] == "function"]
    for r in fn:
        # FunctionGemma may emit markers in content instead of a structured function.
        text = r.get("text", "")
        if r.get("marker_in_text") or "<start_function_call>" in text or "<end_function_call>" in text:
            r.update(exact=False, name_ok=False, format_ok=False, args_ok=False)
    rep = [r for r in data if r["task"] == "report"]
    if fn:
        table(
            path / "by_event.csv",
            [dict(event=k, **function_metrics(v)) for k, v in grouped(fn, "event").items()],
        )
    review = read(path / "review.json") if rep else []
    detail = reports(rep, {(r["id"], r["repeat"], r["outcome"]): r for r in review})
    if rep:
        table(
            path / "report_problems.csv",
            [
                dict(problem=k, count=n)
                for k, n in Counter(p for r in rep for p in r["problems"]).most_common()
            ],
        )
    shared = (
        meta["split"],
        meta["warmup"],
        meta["repeats"],
        meta["source"],
        meta["task"],
        meta["stress"],
        env["board"],
        env["mode"],
        env["revision"],
        meta["server"],
    )
    if protocol != "runtime":
        shared += (protocol,)
    if fn:
        info.update(function_metrics(fn))
        if protocol == "notebook":
            info.update(
                notebook_correct=sum(r["notebook_exact"] for r in fn),
                notebook_exact_pct=rate(fn, "notebook_exact"),
                notebook_format_pct=rate(fn, "notebook_format"),
            )
        # Compare semantic inputs for selection, exact model inputs for before/after training.
        info["cohort"] = signature([shared, [(r["id"], r["gold"], r["repeat"]) for r in fn]])[:16]
        info["inputs"] = signature([shared, [r["input_hash"] for r in fn]])[:16]
    for line in detail:
        line["inputs"] = signature(
            [shared, [r["input_hash"] for r in rep if r["outcome"] == line["outcome"]]]
        )[:16]
    write(path / "scores.json", dict(function=info if fn else None, report=detail))
    return info if fn else None, [
        dict(
            run=path.name,
            stage=meta["stage"],
            split=meta["split"],
            source=meta["source"],
            model=meta["model"],
            **line,
        )
        for line in detail
    ]


def paired(first, second):
    a, b = read(first / "config.json"), read(second / "config.json")
    if a["sha256"] == b["sha256"]:
        raise ValueError("같은 가중치입니다.")
    if (a["stage"], b["stage"]) not in [("base", "ft1"), ("ft1", "ft2"), ("base", "ft2")]:
        raise ValueError("학습 전후 순서로 지정하세요.")
    src1, src2 = load_run(first), load_run(second)
    pairs = []
    tasks = [
        (
            "function",
            src1[0],
            src2[0],
            ["exact_pct", "notebook_exact_pct", "name_pct", "guard_pct", "ms_p95", "tokens_s_mean"],
        )
    ]
    for outcome in ("success", "failed", "unknown"):
        parts = [next((r for r in src[1] if r["outcome"] == outcome), None) for src in (src1, src2)]
        tasks.append(
            (
                "report-" + outcome,
                *parts,
                [
                    "auto_pass_pct",
                    "re_call_pct",
                    "ms_p95",
                    "reason_ok_pct",
                    "action_ok_pct",
                    "false_success_pct",
                    "tone_ok_pct",
                ],
            )
        )
    for task, left, right, fields in tasks:
        if not left and not right:
            continue
        if not left or not right or left["inputs"] != right["inputs"]:
            raise ValueError("대상·입력·실행 조건이 달라 직접 비교할 수 없습니다.")
        if left["transport_errors"] or right["transport_errors"]:
            raise ValueError("전송 오류가 있는 실험은 쌍 비교에서 제외하세요.")
        for key in fields:
            count = key.removesuffix("_pct") + "_n"
            if count in left and (left[count] != left["n"] or right[count] != right["n"]):
                continue
            if left.get(key) is not None and right.get(key) is not None:
                pairs.append(
                    dict(
                        task=task,
                        metric=key,
                        before=left[key],
                        after=right[key],
                        change=round(right[key] - left[key], 3),
                    )
                )
    if not pairs:
        raise ValueError("비교 가능한 공통 지표가 없습니다.")
    result = OUT / ("delta-" + first.name + "--" + second.name + ".csv")
    table(result, pairs)
    print(result)
    values = [r for r in pairs if r["metric"].endswith("_pct")]
    if values:
        import matplotlib

        matplotlib.use("Agg")
        from matplotlib import pyplot as plt

        fig, ax = plt.subplots(figsize=(9, 2 + len(values) * 0.5), layout="constrained")
        for i, side in enumerate(("before", "after")):
            bars = ax.barh(
                [x + (i - 0.5) * 0.36 for x in range(len(values))],
                [v[side] for v in values],
                height=0.34,
                label=[a, b][i]["stage"],
                color=["#698cb0", "#087562"][i],
            )
            ax.bar_label(bars, fmt="%.1f", padding=2, fontsize=8)
        ax.set_yticks(range(len(values)), [r["task"] + " / " + r["metric"] for r in values])
        ax.set(xlabel="%", xlim=(0, 112))
        ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=2)
        fig.savefig(result.with_suffix(".png"), dpi=160)
        plt.close(fig)


def main():
    functions, reports_all = [], []
    for done in sorted((OUT / "llm").glob("*/complete.json")):
        fn, rep = load_run(done.parent)
        if fn:
            functions.append(fn)
        reports_all.extend(rep)
    # Each plot contains one run per model and a common set of validation observations.
    eligible = [
        r
        for r in functions
        if r["full"]
        and r["stage"] == "ft1"
        and r["split"] != "test"
        and r["source"] == "dedicated"
        and r["task"] == "function"
        and r["transport_errors"] == 0
    ]
    for key, group in grouped(eligible, "cohort").items():
        latest = list({r["model"]: r for r in group}.values())
        if len(latest) < 2:
            continue
        accuracy = "notebook_exact_pct" if latest[0]["protocol"] == "notebook" else "exact_pct"
        flags = frontier(latest, "ms_p95", accuracy)
        import matplotlib

        matplotlib.use("Agg")
        from matplotlib import pyplot as plt

        plt.rcParams["font.family"] = "Noto Sans CJK JP"
        fig, ax = plt.subplots(figsize=(10, 5.4), layout="constrained")
        front = []
        for i, (row, win) in enumerate(zip(latest, flags), 1):
            row["frontier"] = win
            x, y = row["ms_p95"], row[accuracy]
            col = "#087562" if win else "#768391"
            ax.scatter(x, y, s=125, color=col, zorder=3, label=f"{i}. {row['model']}")
            ax.annotate(str(i), (x, y), xytext=(0, 9), textcoords="offset points", ha="center")
            if win:
                front.append((x, y))
        if len(front) > 1:
            ax.plot(*zip(*sorted(front)), color="#087562")
        table(OUT / f"selection-{key}.csv", latest)
        ax.legend(loc="center left", bbox_to_anchor=(1, 0.5), frameon=False, fontsize=9)
        ax.set(
            xlabel="응답 시간 p95 (ms)",
            ylabel="함수 완전 일치율 (%)",
            ylim=(0, 110),
            title=f"Jetson 지연과 정확도  ·  초록색은 파레토 후보  ·  {latest[0]['protocol']}  ·  {latest[0]['split']}",
        )
        fig.savefig(OUT / f"pareto-{key}.png", dpi=160)
        plt.close(fig)
    table(OUT / "functions.csv", functions)
    table(OUT / "reports.csv", reports_all)
    print(f"함수 평가 {len(functions)}회, 결과 보고 {len(reports_all)}개 조건")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pair", nargs=2, type=Path)
    args = p.parse_args()
    main()
    if args.pair:
        paired(*args.pair)
