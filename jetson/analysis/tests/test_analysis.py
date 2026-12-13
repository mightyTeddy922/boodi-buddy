import csv
import json
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import struct

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import parse_tegrastats, stats, write
import compare
from compare import frontier, reports, paired
from evaluate import sample, score, make_facts, experiments, LLMRuntime
from protocol import notebook_cases, notebook_request, schema_ok
from final import check_training
from roofline import compute
from trace import extract, summarize
from yolo import bare_engine
from first import interval
from exp04 import WEIGHTS


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)

    def test_percentile(self):
        self.assertEqual(stats(range(1, 21))["p95"], 19)
        self.assertEqual(stats([None]), {})
        self.assertEqual(stats([1, 2, 3, 4])["p50"], 2.5)

    def test_exp04_published_results(self):
        root = Path(__file__).resolve().parents[1]
        for split in ("val", "test"):
            with (root / f"exp04-{split}-cases.csv").open(encoding="utf-8-sig") as src:
                cases = list(csv.DictReader(src))
            with (root / f"exp04-{split}.csv").open(encoding="utf-8-sig") as src:
                summary = list(csv.DictReader(src))
            expected = set(WEIGHTS) if split == "val" else {"exp04-Q8"}
            self.assertEqual({r["label"] for r in summary}, expected)
            self.assertEqual({r["model"] for r in cases}, expected)
            ids = None
            for row in summary:
                self.assertEqual(row["sha256"], WEIGHTS[row["label"]])
                batch = [r for r in cases if r["model"] == row["label"]]
                inputs = [(r["id"], r["input_hash"]) for r in batch]
                self.assertEqual(len(set(inputs)), 124 if split == "val" else 323)
                self.assertEqual(inputs, ids or inputs)
                ids = inputs
                for status in ("first", "success", "failed", "unknown"):
                    group = [r for r in batch if r["outcome"] == status]
                    self.assertEqual(len(group), int(row[status + "_n"]))
                    self.assertEqual(sum(r["passed"] == "True" for r in group), int(row[status + "_ok"]))
            if split == "test":
                test = notebook_cases("exp03", "test")
                self.assertEqual([k for k, _ in ids[:240]], [r["id"] + "_first" for r in test])

    def test_frontier(self):
        a = [dict(x=x, y=y) for x, y in [(1, 1), (1, 2), (1, 2), (2, 4), (3, 2)]]
        self.assertEqual(frontier(a, "x", "y"), [False, True, True, True, False])

    def test_seed(self):
        a, b = [notebook_cases(p, "rules41") for p in ["exp01", "exp03"]]
        self.assertEqual([r["id"] for r in a], [r["id"] for r in b])
        self.assertEqual(len(set(r["rule"] for r in a)), 41)
        self.assertEqual(a[0]["id"], "d0711")
        self.assertEqual(notebook_request(b[0])["messages"], b[0]["messages"][:2])
        self.assertNotIn("hint", json.loads(notebook_request(a[0])["messages"][1]["content"]))
        self.assertIn("hint", json.loads(notebook_request(b[0])["messages"][1]["content"]))

    def test_test_cases(self):
        data = notebook_cases("exp03", "test")
        self.assertEqual(len(data), 240)
        self.assertEqual(sum(bool(sample(r)[1]) for r in data), 164)
        jobs = experiments(
            data,
            LLMRuntime(version="exp03"),
            SimpleNamespace(protocol="runtime", task="report", stress=True),
        )
        self.assertEqual(sum(1 for _ in jobs), 456)

    def test_bad_schema(self):
        row = notebook_cases("exp03", "rules41")[0]
        self.assertFalse(schema_ok(dict(name="dummy", arguments={}), row["tools"]))
        self.assertFalse(schema_ok(dict(name="set_sleep", arguments={"on": 1}), row["tools"]))
        self.assertTrue(
            all(schema_ok(c, r["tools"]) for r in notebook_cases("exp03", "test") for c in sample(r)[1])
        )

    def test_blank_and_malformed(self):
        self.assertTrue(score([], [], None)["exact"])
        self.assertFalse(score([], [], "bad_response")["exact"])
        self.assertFalse(
            score(
                [dict(name="set_sleep", arguments={"on": 1})],
                [dict(name="set_sleep", arguments={"on": True})],
                None,
            )["exact"]
        )

    def test_negative_ack(self):
        row = next(
            r
            for r in notebook_cases("exp03", "rules41")
            if sample(r)[1] and sample(r)[1][0]["name"] == "feed"
        )
        case, gold = sample(row)
        a, b, c = (make_facts(row, case, gold, x) for x in ("success", "failed", "unknown"))
        self.assertTrue(a["ack_received"])
        self.assertEqual(b["satiety_before"], b["satiety_after"])
        self.assertTrue(b["ack_received"])
        self.assertFalse(c["ack_received"])
        self.assertIsNone(c["satiety_after"])

    def test_pending_review(self):
        rec = dict(outcome="failed", id="d", repeat=1, error=None, re_call=False, ms=2)
        self.assertIsNone(reports([rec], {})[0]["false_success_pct"])
        checked = reports([rec], {("d", 1, "failed"): {"false_success": "0"}})[0]
        self.assertEqual(checked["false_success_pct"], 0)
        self.assertIsNone(checked["auto_pass_pct"])

    def test_reject_test_as_train(self):
        p = self.d / "bad.jsonl"
        p.write_text(json.dumps(dict(source_id=notebook_cases("exp03", "test")[0]["id"])))
        with self.assertRaises(ValueError):
            check_training(p)

    def test_refuse_unmatched_inputs(self):
        for tag in ["ft1", "ft2"]:
            (self.d / tag).mkdir()
            write(self.d / tag / "config.json", dict(stage=tag, sha256=tag))
        with patch.object(compare, "load_run", side_effect=[({"inputs": "a"}, []), ({"inputs": "b"}, [])]):
            with self.assertRaisesRegex(ValueError, "직접 비교"):
                paired(self.d / "ft1", self.d / "ft2")

    def test_paired_bootstrap(self):
        a = interval({"x": False, "y": True}, {"x": True, "y": True}, {"x": "g", "y": "g"})
        self.assertEqual((a["lo95"], a["hi95"], a["gained"]), (50.0, 50.0, 1))

    def test_power(self):
        r = parse_tegrastats("RAM 3333/7619MB SWAP 10/3809MB GR3D_FREQ 62% gpu@51.1C VDD_IN 12340mW/5000mW")
        self.assertEqual((r["board_mw"], r["gpu_pct"], r["ram_mb"]), (12340, 62, 3333))

    def test_trace_no_duplicate_ble(self):
        p = self.d / "sample"
        p.write_text(
            'runtime | BOODI_TIMING {"origin":"web","event":"food_seen","runtime_ms":30,"first_ms":12,"ble_ms":10,"confirmed":1,"commands":1}'
        )
        a = summarize([dict(**r, variant="v") for r in extract(p)])[0]
        self.assertEqual((a["other_ms_mean"], a["ack_success_pct"]), (8.0, 100.0))
        p.write_text('{"runtime_ms":1,"ble_ms":2}')
        with self.assertRaises(ValueError):
            list(extract(p))

    def test_engine(self):
        p = self.d / "model.engine"
        p.write_bytes(struct.pack("<I", 2) + b"{}" + b"model")
        self.assertEqual(bare_engine(p), b"model")

    def test_roofline(self):
        row = dict(
            kernel="test", flops=1000000, dram_read_bytes=400000, dram_write_bytes=100000, duration_us=10
        )
        r = compute(row, 1000, 100)
        self.assertEqual(
            (r["ops_per_byte"], r["gflops"], r["side"], r["efficiency_pct"]), (2.0, 100.0, "memory", 50.0)
        )
        with self.assertRaises(ValueError):
            compute({**row, "duration_us": 0}, 1000, 100)
