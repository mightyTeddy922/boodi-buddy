"""YOLO 모델 없이 입력 프레임 및 투표 경계 확인. 실제 검출 정확도 테스트 아님."""
import collections
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from jetson.yolo.vision import FoodVision, FolderSource, SnapshotSource


def fake_vision(conf=0.4999):
    vision = FoodVision.__new__(FoodVision)
    vision.window, vision.need = 5, 3
    vision.hist = collections.deque(maxlen=5)
    vision.detect = Mock(return_value={"label":"apple", "conf":conf, "person":False, "latency_ms":1.0})
    return vision


class VisionInputTests(unittest.TestCase):
    def test_food_only_weights_use_names_and_do_not_invent_person_detection(self):
        model = Mock(names=dict(enumerate(["apple", "orange", "banana", "broccoli", "carrot"])))
        result = Mock()
        result.boxes.cls.tolist.return_value = [2]
        result.boxes.conf.tolist.return_value = [0.89]
        model.predict.return_value = [result]
        with patch.dict(sys.modules, {"ultralytics": Mock(YOLO=Mock(return_value=model))}):
            vision = FoodVision("best.pt")
            for _ in range(3):
                detected, _ = vision.observe(None)
            self.assertEqual(detected["food"], "banana")
            self.assertIsNone(detected["person"])
            self.assertEqual(model.predict.call_args.kwargs["classes"], [0, 1, 2, 3, 4])
            del model.names[0]
            with self.assertRaisesRegex(ValueError, "apple"):
                FoodVision("incompatible.pt")

    def test_same_capture_not_counted(self):
        src = SnapshotSource("http://unused/frame.jpg")
        payload = cv2.imencode(".jpg", np.zeros((10,10,3),np.uint8))[1].tobytes()
        src.s = Mock()
        first = Mock(content=payload, headers={"X-Frame-ID":"1"})
        second = Mock(content=payload, headers={"X-Frame-ID":"2"})
        src.s.get.side_effect = [first,first,second]
        self.assertTrue(src.read()[0])
        self.assertFalse(src.read()[0])
        self.assertTrue(src.read()[0])

    def test_single_picture_not_three_frames(self):
        with tempfile.TemporaryDirectory() as folder:
            cv2.imwrite(str(Path(folder)/"only.jpg"),np.zeros((10,10,3),np.uint8))
            src = FolderSource(folder)
            v = fake_vision()
            result = v.wait_for_food(src, timeout=.15)
            self.assertIsNone(result["food"])
            self.assertEqual(v.detect.call_count, 1)

    def test_confidence_boundary_not_rounded(self):
        v = fake_vision()
        for _ in range(3):
            result,_ = v.observe(None)
        self.assertEqual(result["food"],"apple")
        self.assertLess(result["conf"],.5)

if __name__ == "__main__":
    unittest.main(verbosity=2)
