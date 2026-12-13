"""YOLO 음식·사람 인식. model에 .pt 대신 TensorRT .engine 경로를 넣어도 된다."""
from edge.llm.functions import FOODS


class Detector:
    def __init__(self, model, camera=0, confidence=0.5):
        import cv2
        from ultralytics import YOLO
        self.model, self.conf = YOLO(model, task="detect"), confidence
        self.cap = cv2.VideoCapture(camera)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not self.cap.isOpened():
            raise RuntimeError("웹캠을 열 수 없음")

    def read(self):
        """(음식 이름 집합, 사람 있음). 프레임을 못 읽으면 (빈 집합, False)."""
        ok, frame = self.cap.read()
        if not ok:
            return set(), False
        result = self.model.predict(frame, conf=self.conf, verbose=False)[0]
        names = {result.names[int(c)] for c in result.boxes.cls}
        return names & set(FOODS), "person" in names
