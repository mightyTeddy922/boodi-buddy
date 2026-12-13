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
from jetson.yolo.vision import FoodVision, FolderSource, SnapshotSource, open_source
from jetson.vision_result import MAX_PHOTO_BYTES


def fake_vision(conf=0.4999):
    vision = FoodVision.__new__(FoodVision)
    vision.window, vision.need = 5, 3
    vision.hist = collections.deque(maxlen=5)
    vision.detect = Mock(return_value={"label":"apple", "conf":conf, "person":False, "latency_ms":1.0})
    return vision


class VisionInputTests(unittest.TestCase):
    def test_camera_mode_matches_usb_device(self):
        for camera_id, codec, size in [(("046d", "0825"), "YUYV", (800, 600, 20)),
                                       (None, "MJPG", (1920, 1080, 30))]:
            with patch("jetson.yolo.vision._usb_camera_id", return_value=camera_id), \
                    patch("jetson.yolo.vision.cv2.VideoCapture"):
                video = open_source("0")
                self.assertEqual([call.args[1] for call in video.set.call_args_list],
                                 [cv2.VideoWriter_fourcc(*codec), *size])

    def test_slow_first_frame_still_allows_three_votes(self):
        camera = Mock(frame_id=None)
        camera.getBackendName.return_value = "V4L2"
        camera.read.return_value = True, np.zeros((10, 16, 3), np.uint8)
        vision = fake_vision(.9)
        with patch("jetson.yolo.vision.time.monotonic", side_effect=[0, 0, 2.58, 2.60, 2.65, 2.70]):
            result = vision.wait_for_food(camera, timeout=3)
        self.assertEqual(result["food"], "apple")
        self.assertEqual(vision.detect.call_count, 3)

    def test_usb_waits_for_white_balance_before_voting_and_taking_photo(self):
        vision = fake_vision(.9)
        vision.detect.return_value["box"] = [0, 0, 16, 10]
        camera = Mock(frame_id=None)
        camera.getBackendName.return_value = "V4L2"
        color_cast = np.full((10, 16, 3), (158, 137, 111), np.uint8)
        neutral = np.full_like(color_cast, 140)
        camera.read.side_effect = [(True, color_cast)] * 3 + [(True, neutral)] * 3
        clock = [0, 0, .5, .5, .6, .6, 1.05, 1.05, 1.11, 1.12, 1.13, 1.14]
        with patch("jetson.yolo.vision.time.monotonic", side_effect=clock):
            result = vision.wait_for_food(camera, include_photo=True)
        self.assertEqual(camera.read.call_count, 6)
        self.assertEqual(vision.detect.call_count, 3)
        self.assertTrue(all(call.args[0] is neutral for call in vision.detect.call_args_list))
        photo = cv2.imdecode(np.frombuffer(result["photo"], np.uint8), cv2.IMREAD_COLOR)
        np.testing.assert_allclose(photo, neutral, atol=2)

    def test_timeout_uses_last_analyzed_frame_only_when_requested(self):
        vision = fake_vision()
        vision.detect.return_value["label"] = None
        camera = Mock(frame_id=None)
        for include, frames in [(True, True), (False, True), (True, False)]:
            camera.read.side_effect = [(frames, np.full((600, 800, 3), fill, np.uint8)) for fill in (0, 180)]
            with patch("jetson.yolo.vision.time.monotonic", side_effect=[0, 1, 2, 4]), \
                    patch("jetson.yolo.vision.time.sleep"):
                result = vision.wait_for_food(camera, include_photo=include)
            self.assertIsNone(result["food"])
            if include and frames:
                photo = cv2.imdecode(np.frombuffer(result["photo"], np.uint8), cv2.IMREAD_COLOR)
                self.assertEqual(photo.shape, (600, 800, 3))
                self.assertAlmostEqual(photo.mean(), 180, delta=2)
            else:
                self.assertNotIn("photo", result)

    def test_detail_and_byte_limit(self):
        scene = np.full((1080, 1920, 3), 128, np.uint8)
        jpeg = FoodVision._photo(scene)
        self.assertEqual(cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR).shape, (540, 960, 3))
        noise = np.random.default_rng(42).integers(0, 256, size=(960, 960, 3), dtype=np.uint8)
        small = FoodVision._photo(noise)
        self.assertLessEqual(len(small), MAX_PHOTO_BYTES)
        self.assertLess(cv2.imdecode(np.frombuffer(small, np.uint8), cv2.IMREAD_COLOR).shape[0], 960)

    def test_multiple_includes_scene_without_extra_capture(self):
        vision = fake_vision()
        vision.detect.return_value["label"] = "multiple"
        camera = Mock(frame_id=None)
        camera.read.return_value = (True, np.zeros((40, 60, 3), np.uint8))
        result = vision.wait_for_food(camera, include_photo=True)
        self.assertEqual(result["food"], "multiple")
        self.assertEqual(cv2.imdecode(np.frombuffer(result["photo"], np.uint8), cv2.IMREAD_COLOR).shape, (40, 60, 3))
        self.assertEqual(camera.read.call_count, 3)

    def test_photo_is_only_the_confirming_food_region(self):
        vision = fake_vision(.88)
        vision.detect.return_value["box"] = [1, 1, 13, 9]
        frames = [np.zeros((10, 16, 3), np.uint8) for _ in range(3)]
        frames[2][1:9, 1:13] = (25, 150, 247)
        camera = Mock(frame_id=None)
        camera.read.side_effect = [(True, frame) for frame in frames]
        result = vision.wait_for_food(camera, include_photo=True)
        crop = cv2.imdecode(np.frombuffer(result["photo"], np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(crop.shape, (8, 12, 3))
        np.testing.assert_allclose(crop.mean(axis=(0, 1)), (25, 150, 247), atol=4)
        self.assertEqual(camera.read.call_count, 3)

    def test_bad_box_does_not_discard_detection(self):
        vision = fake_vision(.88)
        vision.detect.return_value["box"] = [0, 4, 0, 9]
        camera = Mock(frame_id=None)
        camera.read.return_value = (True, np.zeros((10, 16, 3), np.uint8))
        result = vision.wait_for_food(camera, include_photo=True)
        self.assertEqual(result["food"], "apple")
        self.assertIsNone(result.get("photo"))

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
