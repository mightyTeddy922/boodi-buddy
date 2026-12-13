"""네이티브 Simulator 전용 음식 인식. 기본 제어판은 GPU 의존성을 불러오지 않는다."""

from pathlib import Path

from jetson.game import GameUnavailable


class YoloInput:
    def __init__(self, engine: str | None, source: str) -> None:
        if not engine:
            raise RuntimeError("SIM_YOLO_ENGINE에 .pt 또는 .engine 파일을 지정하세요.")
        model = Path(engine).expanduser().resolve()
        if not model.is_file() or model.suffix not in {".engine", ".pt"}:
            raise RuntimeError("로컬 YOLO 모델을 준비하거나 SIM_YOLO_ENGINE을 확인하세요.")
        if not source or (not source.isdigit() and not Path(source).expanduser().is_dir()):
            raise RuntimeError("SIM_YOLO_SOURCE에 카메라 번호 또는 사진 폴더를 지정하세요.")

        import numpy as np
        from jetson.yolo.common import IMGSZ
        from jetson.yolo.vision import FoodVision, open_source

        self._source = source
        self._open = open_source
        self._vision = FoodVision(str(model))
        # 모델 로딩과 GPU 첫 실행을 3초 투표 시간에서 제외한다. 웹캠은 아직 열지 않는다.
        self._vision.detect(np.zeros((IMGSZ, IMGSZ, 3), dtype=np.uint8))

    def __call__(self) -> dict[str, object]:
        try:
            source = self._open(self._source)
            try:
                result = self._vision.wait_for_food(source, timeout=3.0)
            finally:
                if hasattr(source, "release"):
                    source.release()
        except Exception as error:
            raise GameUnavailable("YOLO 인식에 실패했어요. 카메라 연결과 모델을 확인해 주세요.") from error
        if result["latency_ms"] is None:
            raise GameUnavailable("YOLO가 영상을 읽지 못했어요. 카메라나 사진 폴더를 확인해 주세요.")
        return result
