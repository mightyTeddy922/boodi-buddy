import sys
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from vision_compare import choose, PRECISIONS


class VisionSelectionTests(unittest.TestCase):
    def cases(self, scores=(0.25, 0.252, 0.251, 0.235)):
        return [
            dict(precision=k, image_ms_p95=latency, map50_95=ap)
            for k, latency, ap in zip(PRECISIONS, (44, 37, 35, 29), scores)
        ]

    def test_faster_lossy_engine_is_pareto_but_ineligible(self):
        winner, rows = choose(self.cases())
        self.assertEqual(winner, "FP16")
        self.assertTrue(rows[-1]["pareto"])
        self.assertFalse(rows[-1]["eligible"])
        self.assertFalse(rows[0]["pareto"])
        self.assertEqual(sum(r["selected"] for r in rows), 1)

    def test_tolerance_boundary(self):
        self.assertEqual(choose(self.cases((0.25, 0.255, 0.253, 0.250)))[0], "INT8")

    def test_equal_latency_prefers_accuracy(self):
        rows = self.cases()
        rows[1]["image_ms_p95"] = rows[2]["image_ms_p95"]
        self.assertEqual(choose(rows)[0], "FP32")

    def test_missing_or_duplicate_or_corrupt_run(self):
        rows = self.cases()
        for bad in (rows[:-1], rows[:-1] + [rows[0]], rows[:-1] + [dict(rows[-1], map50_95=float("nan"))]):
            with self.assertRaises(ValueError):
                choose(bad)


class VisionDeploymentTests(unittest.TestCase):
    def test_select_and_restore(self):
        from vision_install import install
        from jetson.yolo.common import game_engine
        from models import digest

        with TemporaryDirectory() as folder:
            work = Path(folder)
            previous = work / "yolo26n_fp16.engine"
            selected = work / "yolo26n_selected.engine"
            candidate = work / "next.engine"
            previous.write_bytes(b"previous")
            candidate.write_bytes(b"tested")
            self.assertEqual(Path(game_engine(folder)), previous)
            install(candidate, digest(candidate), selected)
            self.assertEqual(Path(game_engine(folder)), selected)
            self.assertEqual(selected.read_bytes(), b"tested")
            with self.assertRaises(ValueError):
                install(candidate, "wrong hash", selected)
            self.assertEqual(selected.read_bytes(), b"tested")
            selected.unlink()
            self.assertEqual(Path(game_engine(folder)), previous)
            self.assertEqual(previous.read_bytes(), b"previous")


if __name__ == "__main__":
    unittest.main()
