import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from bottleneck import ROOT, aggregate, fusion, replay, rows
from common import read, stats
from conv_roof import tensor_bytes
from yolo import tf32_mode


class BottleneckTest(unittest.TestCase):
    def test_repeatable(self):
        self.assertEqual(aggregate(ROOT), read(ROOT / "summary.json"))

    def test_exp04_cases(self):
        published = rows(ROOT.parent / "exp04-test-cases.csv")
        timing = rows(ROOT / "timing.csv")
        self.assertEqual(len(timing), 323)
        self.assertCountEqual([(r["id"], r["outcome"], r["ms"]) for r in published],
                              [(r["id"], r["outcome"], r["ms"]) for r in timing])
        result = aggregate(ROOT)["llm"]
        old, = rows(ROOT.parent / "exp04-test.csv")
        for phase in ("first", "report"):
            for k in ("ms", "tokens_s", "decode_ms", "prompt_ms"):
                self.assertAlmostEqual(result[phase][k]["mean"], float(old[phase + "_" + k + "_mean"]), places=3)

    def test_frames_and_pairs(self):
        frames = rows(ROOT / "frames/frames.csv")
        self.assertEqual(len(frames), 630)
        for trial in ("1", "2", "3"):
            batch = [r for r in frames if r["trial"] == trial]
            self.assertEqual(sorted(int(r["frame"]) for r in batch), list(range(210)))
            for r in batch:
                self.assertAlmostEqual(float(r["total_ms"]), sum(float(r[k + "_ms"]) for k in
                                       ("read", "pre", "infer", "post", "other")), places=4)
        pairs = rows(ROOT / "fusion/pairs.csv")
        self.assertEqual(len(set(r["input_hash"] for r in pairs)), 72)
        self.assertEqual({k: v["exact"] for k, v in fusion(pairs).items()},
                         {"camera_24": 24, "camera_31": 0, "fusion_24": 24, "fusion_31": 24})
        with self.assertRaises(ValueError):
            fusion(pairs[1:])

    def test_replay(self):
        events = rows(ROOT / "replay/events.csv")
        self.assertEqual(len({r["frame"] for r in events}), 20)
        for r in events:
            hit = r["case"] == "hit"
            self.assertEqual(r["end_satiety"], "50" if hit else "30")
            self.assertEqual(r["confirmed"], "2" if hit else "")
            self.assertEqual(r["report"], "llm" if hit else "none")
        with self.assertRaises(ValueError):
            replay([dict(events[0], origin="nano"), events[1]])
        with self.assertRaises(ValueError):
            replay([dict(events[0], runtime_ms=0), events[1]])
        telemetry = rows(ROOT / "replay/telemetry.csv")
        res = read(ROOT / "replay/resources.json")
        self.assertEqual(len(telemetry), res["samples"])
        for k in ("ram_mb", "board_mw"):
            self.assertEqual(stats(float(r[k]) for r in telemetry), res[k])

    def test_engine(self):
        self.assertEqual(tf32_mode(Path("yolo26n_selected.engine")), "0")
        self.assertEqual(tensor_bytes({"Dimensions": [1, 3, 4, 4],
                         "Format/Datatype": "Channel major FP16 format where channel % 4 == 0"}), 128)
        conv = rows(ROOT / "engine/conv.csv")
        layers = {r["name"]: r for r in rows(ROOT / "engine/layers.csv")}
        self.assertEqual(len(conv), 97)
        for r in conv:
            self.assertEqual(float(r["average_ms"]), float(layers[r["name"]]["averageMs"]))
            self.assertAlmostEqual(float(r["flops"]) / float(r["tensor_bytes"]), float(r["flops_per_byte"]))
            self.assertAlmostEqual(float(r["flops"]) / float(r["average_ms"]) / 1e6, float(r["nominal_gflops"]))


if __name__ == "__main__":
    unittest.main()
