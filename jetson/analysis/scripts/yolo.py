"""Isolated YOLO26n precision comparison. Existing running engines and datasets stay untouched."""

import argparse
import gc
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import time

from common import BASE, TEAM, read, write, start, table, telemetry, stats
from compare import frontier
from models import digest

SOURCE = TEAM / "jetson/yolo/work"
WORK = BASE / "vision"
CONFIGS = ("PT", "FP32", "FP16", "INT8")


def prepare():
    import yaml

    WORK.mkdir(exist_ok=True)
    for f in ["yolo26n.pt", "yolo26n_fp16.engine"]:
        if not (WORK / f).exists() and (SOURCE / f).exists():
            shutil.copyfile(SOURCE / f, WORK / f)
    if not (WORK / "food").exists():
        shutil.copytree(SOURCE / "food", WORK / "food", ignore=shutil.ignore_patterns("*.cache"))
    groups = []
    for group in ("calib", "eval"):
        data = yaml.safe_load((SOURCE / f"food_{group}.yaml").read_text())
        data.update(path=str(WORK / "food"), train=group + "/images", val=group + "/images")
        (WORK / f"food_{group}.yaml").write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False))
        images = sorted((WORK / "food" / group / "images").glob("*.jpg"))
        if not images:
            raise ValueError(f"평가 자료 누락 {group}")
        hashes = {digest(p) for p in images}
        if len(hashes) != len(images):
            raise ValueError("중복 이미지 확인 필요")
        if any(not (p.parent.parent / "labels" / (p.stem + ".txt")).exists() for p in images):
            raise ValueError("정답 파일 누락")
        groups.append(hashes)
    if groups[0] & groups[1]:
        raise ValueError("보정과 평가 이미지 중복")
    print("보정·평가 사진", list(map(len, groups)), flush=True)
    write(
        WORK / "inputs.json",
        dict(model_sha256=digest(WORK / "yolo26n.pt"), calib=sorted(groups[0]), evaluation=sorted(groups[1])),
    )


def bare_engine(path):
    """Remove the Ultralytics metadata prefix for TensorRT and trtexec."""
    data = path.read_bytes()
    length = struct.unpack("<I", data[:4])[0]
    if 0 < length < min(len(data) - 4, 2**20):
        try:
            if isinstance(json.loads(data[4 : 4 + length]), dict):
                return data[4 + length :]
        except (UnicodeError, ValueError):
            pass
    return data


def tf32_mode(path):
    # The installed deployment uses the same TF32 policy as FoodVision.
    if path.name == "yolo26n_selected.engine":
        return "0"
    tag = path.with_suffix(".tf32-off")
    return "0" if tag.exists() and tag.read_text().strip() == digest(path) else "unset"


def configure_tf32(mode):
    if mode == "0":
        os.environ["NVIDIA_TF32_OVERRIDE"] = "0"
    else:
        os.environ.pop("NVIDIA_TF32_OVERRIDE", None)


def engine_times(path, a, directory):
    import cv2
    import tensorrt as trt
    import torch

    logger = trt.Logger(trt.Logger.ERROR)
    trt.init_libnvinfer_plugins(logger, "")
    runtime = trt.Runtime(logger)
    engine = runtime.deserialize_cuda_engine(bare_engine(path))
    if not engine:
        raise ValueError("엔진 로드 실패")
    if engine.profiling_verbosity == trt.ProfilingVerbosity.DETAILED:
        inspector = engine.create_engine_inspector()
        layers = json.loads(inspector.get_engine_information(trt.LayerInformationFormat.JSON))
        # Tensor formats shown by the inspector are not operation or FLOP counts.
        formats = []
        for i, layer in enumerate(layers.get("Layers", [])):
            if not isinstance(layer, dict):
                continue
            for output in layer.get("Outputs", []):
                if isinstance(output, dict):
                    formats.append(
                        dict(layer=i, type=layer.get("LayerType"), output=output.get("Format/Datatype"))
                    )
        table(directory / "tensor-formats.csv", formats)
    ctx = engine.create_execution_context()
    tensors = {}
    stream = torch.cuda.current_stream()
    inputs = [engine.get_tensor_name(i) for i in range(engine.num_io_tensors)]
    for name in inputs:
        if engine.get_tensor_mode(name) == trt.TensorIOMode.INPUT:
            if -1 in engine.get_tensor_shape(name):
                if not ctx.set_input_shape(name, (1, 3, 640, 640)):
                    raise ValueError("입력 차원 오류")
    for name in inputs:
        shape = tuple(ctx.get_tensor_shape(name))
        dtype = trt.nptype(engine.get_tensor_dtype(name))
        import numpy as np

        arr = np.zeros(shape, dtype=dtype)
        if engine.get_tensor_mode(name) == trt.TensorIOMode.INPUT:
            if shape != (1, 3, 640, 640):
                raise ValueError(f"입력 크기 확인 필요 {shape}")
            file = sorted((WORK / "food/eval/images").glob("*.jpg"))[0]
            image = cv2.resize(cv2.imread(str(file)), (640, 640))[:, :, ::-1]
            arr[0] = image.transpose(2, 0, 1) / 255.0
        tensors[name] = torch.from_numpy(arr).cuda()
        if not ctx.set_tensor_address(name, tensors[name].data_ptr()):
            raise ValueError("입출력 버퍼 연결 실패")

    def execute():
        if not ctx.execute_async_v3(stream.cuda_stream):
            raise RuntimeError("TensorRT 실행 실패")

    for _ in range(a.warmup):
        execute()
    stream.synchronize()
    all_rows = []
    for trial in range(a.trials):
        pairs = []
        for _ in range(a.n):
            t0, t1 = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
            t0.record(stream)
            execute()
            t1.record(stream)
            pairs.append((t0, t1))
        stream.synchronize()
        for first, last in pairs:
            all_rows.append(dict(trial=trial + 1, gpu_ms=first.elapsed_time(last)))
    return all_rows


def measure(prec, path, a, root):
    from ultralytics import YOLO
    import torch

    d = root / prec
    d.mkdir()
    files = sorted((WORK / "food/eval/images").glob("*.jpg"))
    model = YOLO(str(path), task="detect")
    metrics = model.val(
        data=str(WORK / "food_eval.yaml"),
        imgsz=640,
        batch=1,
        device=0,
        workers=0,
        rect=False,
        plots=False,
        project=str(d),
        name="val",
        verbose=False,
    )
    result = dict(
        precision=prec,
        n_images=len(files),
        map50=float(metrics.box.map50),
        map50_95=float(metrics.box.map),
        mib=round(path.stat().st_size / 2**20, 2),
        sha256=digest(path),
    )
    for i, c in enumerate(metrics.box.ap_class_index):
        result["AP50_" + model.names[int(c)]] = float(metrics.box.ap50[i])
    if len([k for k in result if k.startswith("AP50_")]) != 5:
        raise ValueError("음식 5종의 검출 지표가 필요합니다.")
    del model, metrics
    gc.collect()
    torch.cuda.empty_cache()
    model = YOLO(str(path), task="detect")

    def predict(i):
        return model.predict(
            str(files[i % len(files)]), imgsz=640, rect=False, device=0, verbose=False, save=False
        )[0]

    for i in range(max(1, a.warmup)):
        predict(i)
    torch.cuda.synchronize()
    times = []
    with telemetry(d):
        for trial in range(a.trials):
            for i in range(a.n):
                t0 = time.perf_counter()
                sample = predict(i)
                torch.cuda.synchronize()
                times.append(
                    dict(
                        trial=trial + 1,
                        image_ms=(time.perf_counter() - t0) * 1000,
                        infer_ms=sample.speed["inference"],
                    )
                )
    table(d / "images.csv", times)
    result["fps"] = len(times) * 1000 / sum(t["image_ms"] for t in times)
    del model, sample
    gc.collect()
    torch.cuda.empty_cache()
    for key in ("image_ms", "infer_ms"):
        result.update({key + "_" + k: v for k, v in stats(r[key] for r in times).items()})
    if prec != "PT":
        events = engine_times(path, a, d)
        table(d / "cuda.csv", events)
        result.update({"cuda_ms_" + k: v for k, v in stats(r["gpu_ms"] for r in events).items()})
    resources = read(d / "resources.json")
    result.update(ram_peak_mb=resources["ram_mb"].get("max"), power_mean_mw=resources["board_mw"].get("mean"))
    write(d / "summary.json", result)
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--build", nargs="+", choices=CONFIGS[1:])
    p.add_argument("--measure", nargs="+", choices=CONFIGS)
    p.add_argument("--n", type=int, default=200)
    p.add_argument("--trials", type=int, default=3)
    p.add_argument("--warmup", type=int, default=100)
    a = p.parse_args()
    if min(a.n, a.trials, a.warmup) < 1:
        p.error("양수만 지정하세요.")
    prepare()
    if not (a.build or a.measure):
        return
    os.chdir(WORK)
    os.environ.update(BOODI_YOLO_WORK=str(WORK), YOLO_CONFIG_DIR=str(WORK / "config"), YOLO_OFFLINE="true")
    if a.build:
        # Use the team's calibration recipe but keep all exports, caches and engines in vision/.
        configure_tf32("0")
        import subprocess

        subprocess.run([sys.executable, str(TEAM / "jetson/yolo/export_engines.py"), *a.build], check=True)
        for k in a.build:
            engine = WORK / f"yolo26n_{k.lower()}.engine"
            engine.with_suffix(".tf32-off").write_text(digest(engine))
    if not a.measure:
        return
    modes = {tf32_mode(WORK / f"yolo26n_{k.lower()}.engine") for k in a.measure if k != "PT"}
    if len(modes) > 1:
        p.error("기존 FP16과 새로 만든 엔진의 TF32 설정이 달라요. --build FP16도 실행하세요.")
    mode = next(iter(modes), "0")
    configure_tf32(mode)
    import torch
    import ultralytics
    import tensorrt

    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    paths = {k: WORK / ("yolo26n.pt" if k == "PT" else f"yolo26n_{k.lower()}.engine") for k in a.measure}
    for path in paths.values():
        if not path.is_file():
            raise FileNotFoundError(path)
    builds = {}
    for k, path in paths.items():
        manifest = WORK / "build4" / (k + ".json")
        if k != "PT" and manifest.exists():
            info = read(manifest)
            if info["engine_sha256"] == digest(path):
                builds[k] = info
    root = start("yolo", "precision")
    write(
        root / "config.json",
        dict(
            **vars(a),
            tf32_override=mode,
            builds=builds,
            torch_tf32=False,
            imgsz=640,
            batch=1,
            rect=False,
            torch=torch.__version__,
            trt=tensorrt.__version__,
            ultralytics=ultralytics.__version__,
            inputs=read(WORK / "inputs.json"),
        ),
    )
    runs = []
    for name, path in paths.items():
        runs.append(measure(name, path, a, root))
        table(root / "metrics.csv", runs)
        print(name, runs[-1]["map50_95"], runs[-1]["image_ms_p95"], flush=True)
    for result, win in zip(runs, frontier(runs, "image_ms_p95", "map50_95")):
        result["pareto"] = win
    table(root / "metrics.csv", runs)
    if len(runs) > 1:
        import matplotlib

        matplotlib.use("Agg")
        from matplotlib import pyplot as plt

        fig, ax = plt.subplots(figsize=(8, 5), layout="constrained")
        for r in runs:
            ax.scatter(
                r["image_ms_p95"],
                r["map50_95"],
                s=110,
                label=r["precision"],
                marker="o" if r["pareto"] else "x",
            )
        ax.set(xlabel="Image p95 (ms)", ylabel="mAP50-95", title="YOLO26n   /   batch 1   /   640 px")
        ax.legend()
        fig.savefig(root / "pareto.png", dpi=180)
    print(root)


if __name__ == "__main__":
    main()
