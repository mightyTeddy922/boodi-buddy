"""Rebuild the three TensorRT plans on the target board from the same static FP32 ONNX."""

import argparse
import ast
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
from datetime import datetime
from typing import Final

from common import read, write
from models import digest
from yolo import SOURCE, WORK, prepare

BUILD: Final = WORK / "build4"
GRAPH: Final = WORK / "yolo26n.onnx"
SIDE: Final = 640
TRTEXEC: Final = "/usr/src/tensorrt/bin/trtexec"


def input_tensor(path: Path):
    """Match validation with a square letterbox, RGB, NCHW, range [0,1]."""
    import cv2
    import numpy as np

    frame = cv2.imread(str(path))
    if frame is None:
        raise ValueError(f"보정용 이미지 읽기 실패 {path.name}")
    h, w = frame.shape[:2]
    ratio = SIDE / max(h, w)
    nh, nw = round(h * ratio), round(w * ratio)
    y, x = (SIDE - nh) // 2, (SIDE - nw) // 2
    canvas = np.full((SIDE, SIDE, 3), 114, dtype=np.uint8)
    canvas[y : y + nh, x : x + nw] = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)
    return np.ascontiguousarray(canvas[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32) / 255.0


def calibrate_and_build(plan: Path) -> None:
    """Insert explicit INT8 Q/DQ nodes on convolution inputs and weights before TensorRT."""
    import cv2
    import onnx
    import onnxruntime as ort
    from onnxruntime.quantization import (
        CalibrationDataReader,
        CalibrationMethod,
        QuantFormat,
        QuantType,
        quantize_static,
    )

    cv2.setNumThreads(1)
    paths = sorted((WORK / "food/calib/images").glob("*.jpg"))
    expected = read(WORK / "inputs.json")
    if len(paths) != 100 or sorted(digest(p) for p in paths) != expected["calib"]:
        raise ValueError("보정 사진 100장과 입력 해시를 확인하세요.")

    class FoodCalibration(CalibrationDataReader):
        count: int = 0

        def get_next(self) -> dict | None:
            if self.count == len(paths):
                return None
            batch = input_tensor(paths[self.count])
            self.count += 1
            if self.count % 20 == 0:
                print("calibration", self.count, flush=True)
            return {"images": batch}

    reader = FoodCalibration()
    qdq = BUILD / "conv-int8.onnx"
    quantize_static(
        GRAPH,
        qdq,
        reader,
        quant_format=QuantFormat.QDQ,
        op_types_to_quantize=["Conv"],
        per_channel=True,
        activation_type=QuantType.QInt8,
        weight_type=QuantType.QInt8,
        calibrate_method=CalibrationMethod.MinMax,
        calibration_providers=["CPUExecutionProvider"],
        extra_options={
            "ActivationSymmetric": True,
            "WeightSymmetric": True,
            "QuantizeBias": False,
            "OpTypesToExcludeOutputQuantization": ["Conv"],
        },
    )
    model = onnx.load(qdq)
    onnx.checker.check_model(model)
    nodes = {n.op_type for n in model.graph.node}
    if reader.count != len(paths) or not {"QuantizeLinear", "DequantizeLinear"} <= nodes:
        raise ValueError("보정 수 또는 Q/DQ 노드를 확인하세요.")
    print("ONNX Runtime", ort.__version__, "Q/DQ", digest(qdq), flush=True)
    subprocess.run(
        [
            TRTEXEC,
            "--onnx=build4/conv-int8.onnx",
            "--saveEngine=build4/" + plan.name,
            "--int8",
            "--noTF32",
            "--memPoolSize=workspace:512M",
            "--skipInference",
            "--timingCacheFile=build4/timing.cache",
            "--profilingVerbosity=detailed",
        ],
        cwd=WORK,
        check=True,
    )


def wrap(prec: str, plan: Path) -> None:
    import onnx

    graph = onnx.load(GRAPH)
    dims = [d.dim_value for d in graph.graph.input[0].type.tensor_type.shape.dim]
    if dims != [1, 3, SIDE, SIDE] or graph.graph.input[0].type.tensor_type.elem_type != 1:
        raise ValueError("정적 FP32 ONNX 입력 [1, 3, 640, 640] 필요")
    meta = {v.key: v.value for v in graph.metadata_props}
    for key in ("stride", "batch", "imgsz", "names", "args", "channels", "end2end"):
        meta[key] = ast.literal_eval(meta[key])
    meta["args"].update(half=prec == "FP16", int8=prec == "INT8", dynamic=False)
    meta["date"] = datetime.now().astimezone().isoformat()
    header = json.dumps(meta).encode()
    engine = WORK / f"yolo26n_{prec.lower()}.engine"
    tmp = engine.with_suffix(".tmp")
    tmp.write_bytes(struct.pack("<I", len(header)) + header + plan.read_bytes())
    tmp.replace(engine)
    engine.with_suffix(".tf32-off").write_text(digest(engine))
    print(prec, engine.name, digest(engine), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("precision", nargs="+", choices=["FP32", "FP16", "INT8"])
    args = parser.parse_args()
    os.environ["NVIDIA_TF32_OVERRIDE"] = "0"
    prepare()
    BUILD.mkdir(exist_ok=True)
    source = SOURCE / GRAPH.name
    if not GRAPH.exists():
        shutil.copyfile(source, GRAPH)
    if source.exists() and digest(source) != digest(GRAPH):
        raise ValueError("분석용 ONNX와 원본 해시가 다릅니다.")
    for prec in args.precision:
        plan = BUILD / (prec.lower() + ".plan")
        if prec == "INT8":
            calibrate_and_build(plan)
        else:
            command = [
                TRTEXEC,
                "--onnx=yolo26n.onnx",
                "--saveEngine=build4/" + plan.name,
                "--noTF32",
                "--memPoolSize=workspace:512M",
                "--skipInference",
                "--timingCacheFile=build4/timing.cache",
                "--profilingVerbosity=detailed",
            ]
            if prec == "FP16":
                command.append("--fp16")
            subprocess.run(command, cwd=WORK, check=True)
        wrap(prec, plan)
        write(
            BUILD / (prec + ".json"),
            dict(
                mode=prec,
                tf32=False,
                workspace_mib=512,
                onnx_sha256=digest(GRAPH),
                plan_sha256=digest(plan),
                engine_sha256=digest(WORK / f"yolo26n_{prec.lower()}.engine"),
                calibration="conv_qdq_minmax" if prec == "INT8" else None,
                calibration_images=100 if prec == "INT8" else 0,
                calibration_sha256=digest(BUILD / "conv-int8.onnx") if prec == "INT8" else None,
            ),
        )


if __name__ == "__main__":
    main()
