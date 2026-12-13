"""YOLO 스크립트 공통 설정 (부디버디)."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("BOODI_YOLO_WORK", os.path.join(HERE, "work"))   # 데이터·엔진·결과 저장 위치
MODEL = "yolo26n.pt"
IMGSZ = 640
_dev = os.environ.get("BOODI_YOLO_DEVICE", "0")
DEVICE = int(_dev) if _dev.isdigit() else _dev   # Jetson GPU = 0 (시험용으로 cpu 지정 가능)

# 게임에서 쓰는 음식 (interface.md 3장의 vision.food 값)
FOODS = ["banana", "apple", "orange", "broccoli", "carrot"]
PERSON = "person"

# 정밀도별 엔진 파일 이름
ENGINES = {
    "FP32": os.path.join(WORK, "yolo26n_fp32.engine"),
    "FP16": os.path.join(WORK, "yolo26n_fp16.engine"),
    "INT8": os.path.join(WORK, "yolo26n_int8.engine"),
}
CALIB_YAML = os.path.join(WORK, "food_calib.yaml")   # INT8 보정용
EVAL_YAML = os.path.join(WORK, "food_eval.yaml")     # 정확도·속도 평가용 (보정용과 겹치지 않음)


def game_engine(work: str = WORK) -> str:
    """이 보드에서 검증해 설치한 엔진을 우선하고, 최초 설치 전에는 기존 FP16을 쓴다."""
    selected = os.path.join(work, "yolo26n_selected.engine")
    return selected if os.path.isfile(selected) else os.path.join(work, "yolo26n_fp16.engine")


def name_to_id(model_names):
    """모델의 클래스 이름 → 번호 (COCO 80종 순서)."""
    return {v: k for k, v in model_names.items()}
