"""Nsight Compute 원본의 단위·누락 처리와 공개 계측표를 검증한다."""
import csv
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from bottleneck import ROOT, rows
from common import read
from export_ncu import CLOCK, DRAM, DURATION, family, parse, recover_prefix, split
from kernel_profile import summarize


class KernelTest(unittest.TestCase):
    def test_units_and_missing_counter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ncu.log"
            with path.open("w") as f:
                f.write("==PROF== Connected\n")
                writer = csv.writer(f, quoting=csv.QUOTE_ALL)
                writer.writerows([
                    ["ID", "Process ID", "Kernel Name", "Grid Size", "Block Size", "launch__grid_size",
                     "launch__block_size", "launch__sm_count", "launch__waves_per_multiprocessor",
                     "profiler__replayer_passes", DURATION, CLOCK, DRAM[0], DRAM[1]],
                    ["", "", "", "", "", "", "", "", "", "", "us", "mhz", "byte", "byte"],
                    [0, "private", "void op<T,1>", "1", "64", 1, 64, 8, 0.25, 4, 3.125, 305, "n/a", "0"],
                ])
            batch, info = parse(path)
        self.assertNotIn("private", str(batch))
        self.assertEqual(batch[0]["ns"], 3125)
        self.assertEqual(batch[0]["sm_mhz"], 305)
        self.assertEqual(info["dram_columns"], list(DRAM[:2]))
        self.assertEqual([info["numeric_rows"][k] for k in DRAM], [0, 1, 0])

    def test_groups(self):
        self.assertEqual(family("sm80_xmma_fprop_implicit_gemm"), "conv_gemm")
        self.assertEqual(family("void genericReformat::copyVectorizedKernel"), "layout")
        self.assertEqual(family("generatedNativePointwise"), "pointwise")
        self.assertEqual(family("__myl_ResTop"), "other")

    def test_split_requires_complete_repetitions(self):
        a = dict(signature="a", family="layout", grid=7, block=32, sms=8, waves=.5,
                 ns=10, sm_mhz=300, passes=4)
        b = dict(a, signature="b", grid=8, waves=1, ns=20)
        with self.assertRaises(ValueError):
            split([a, b, a])
        with self.assertRaises(ValueError):
            split([a, b, b, a])
        kernels, launches = split([a, b, dict(a, ns=20), b])
        summary = summarize(kernels, launches, dict(rows=4, numeric_rows={}))
        self.assertEqual(summary["sequences"], 2)
        self.assertEqual(summary["fewer_blocks_than_sms"]["count"], 1)
        self.assertEqual(summary["waves_below_one"]["share_pct"], 42.857)
        launches[1]["slot"] = 0
        with self.assertRaises(ValueError):
            summarize(kernels, launches, dict(rows=4, numeric_rows={}))

    def test_partial_capture(self):
        batch = [dict(signature=s) for s in "abcabcab"]
        self.assertEqual(recover_prefix(batch), batch[:6])
        with self.assertRaises(ValueError):
            recover_prefix(batch[:5])
        with self.assertRaises(ValueError):
            recover_prefix([*batch, dict(signature="d")])

    def test_published_measurements(self):
        engine = ROOT / "engine"
        kernels, launches = rows(engine / "kernels.csv"), rows(engine / "launches.csv")
        info = read(engine / "coverage.json")
        summary = summarize(kernels, launches, info)
        self.assertEqual(info["raw_rows"], 382)
        self.assertEqual(info["discarded"], 0)
        self.assertEqual(info["profiler_status"], "complete")
        self.assertEqual(summary["l2"]["sequence_sectors"], [8782424, 8784798])
        self.assertAlmostEqual(summary["l2"]["mean_mib"], 268.05453)
        self.assertAlmostEqual(sum(r["l2_pct"] for r in summary["families"].values()), 100, places=2)
        self.assertEqual(summary["replay_passes"], {"1": 382})
        self.assertEqual(info["raw_rows"] - info["discarded"], len(launches))
        interrupted = read(engine / "partial/coverage.json")
        self.assertEqual(interrupted["profiler_status"], "LaunchFailed")
        self.assertEqual(interrupted["raw_rows"], 482)
        self.assertEqual(interrupted["discarded"], 100)
        self.assertEqual(interrupted["missing_time"], 1)
        self.assertNotIn("l2", read(ROOT / "summary.json")["interrupted_profile"])
        self.assertEqual(len(launches), 382)
        self.assertEqual(summary["sequences"], 2)
        self.assertEqual(summary["kernels_per_sequence"], 191)
        self.assertEqual(summary["sm_count"], 8)
        self.assertEqual(summary["fewer_blocks_than_sms"]["count"], 23)
        self.assertEqual(summary["waves_below_one"]["count"], 87)
        self.assertEqual(summary["launches"], summary["sequences"] * 191)
        self.assertEqual(info["numeric_rows"], dict.fromkeys(DRAM, 0))
        self.assertAlmostEqual(sum(r["share_pct"] for r in summary["families"].values()), 100, places=2)
        self.assertAlmostEqual(sum(int(s["ns"]) for s in launches)/1e6,
                               sum(summary["sequence_ms"]), delta=.001)
        self.assertEqual(summary, read(ROOT / "summary.json")["kernel_profile"])
        self.assertEqual(read(ROOT / "summary.json")["recheck_ms"]["n"], 738)


if __name__ == "__main__":
    unittest.main()
