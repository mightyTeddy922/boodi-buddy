"""Read locally recorded AI timings. Do not retain event identifiers or user contents."""

import argparse
from collections import defaultdict, Counter
from contextlib import closing
from pathlib import Path
import json
import sqlite3
from common import TEAM, start, stats, pct, table


def aggregate(path):
    groups = defaultdict(list)
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        for event, status, blob in db.execute(
            "SELECT event_type,execution_status,input_json FROM game_events "
            "WHERE json_type(input_json,'$.ai_result')='object'"
        ):
            d = json.loads(blob)
            rec = d["ai_result"]
            report = rec.get("report") or {}
            results = rec.get("transport_results") or []
            key = (rec.get("model_version"), event, status, report.get("source", "none"))
            groups[key].append(
                (
                    rec.get("latency_ms"),
                    report.get("latency_ms"),
                    [r.get("status") for r in results],
                    bool(report.get("problems")),
                )
            )
    rows = []
    for (model, event, status, source), records in groups.items():
        ack = Counter(v for rec in records for v in rec[2])
        row = dict(
            model=model,
            event=event,
            status=status,
            source=source,
            n=len(records),
            transport_n=sum(ack.values()),
            transport_success_pct=pct(ack["success"], sum(ack.values())),
            report_flagged=sum(r[3] for r in records),
        )
        for i, k in enumerate(["first_ms", "second_ms"]):
            values = [r[i] for r in records if isinstance(r[i], (float, int))]
            row[k + "_n"] = len(values)
            row.update({k + "_" + q: v for q, v in stats(values).items()})
        rows.append(row)
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, default=TEAM / "jetson/data/development/sqlite/boodi.db")
    rows = aggregate(p.parse_args().db)
    if not rows:
        p.error("AI 기록 없음")
    d = start("trace", "audit")
    table(d / "partial.csv", rows)
    print("기존 기록", sum(r["n"] for r in rows), "건. 일부 단계만 포함")
