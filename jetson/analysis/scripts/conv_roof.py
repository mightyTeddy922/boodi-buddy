"""FP16 합성곱의 연산 수와 텐서 바이트를 추정한다. DRAM 실측과 구분한다."""
import argparse
import csv
import json
import re
from pathlib import Path

from common import read, table
from models import digest
from yolo import SOURCE, bare_engine, configure_tf32, tf32_mode


def tensor_bytes(tensor):
    n, c, h, w = tensor["Dimensions"]
    fmt = tensor["Format/Datatype"]
    if fmt == "Row major linear FP16 format":
        block = 1
    else:
        match = re.fullmatch(r"Channel major FP16 format where channel % (4|8) == 0", fmt)
        if not match:
            raise ValueError(fmt)
        block = int(match[1])
    padded_c = (c + block - 1) // block * block
    return n * padded_c * h * w * 2


def estimate(layer, profile):
    out, = layer["Outputs"]
    n, _, h, w = out["Dimensions"]
    work = 2 * layer["Weights"]["Count"] * n * h * w
    storage = sum(tensor_bytes(t) for t in layer["Inputs"] + [out])
    for key in ("Weights", "Bias"):
        storage += layer[key]["Count"] * {"Half": 2, "Float": 4}[layer[key]["Type"]]
    return dict(name=layer["Name"], flops=work, tensor_bytes=storage, average_ms=float(profile["averageMs"]),
                share_pct=float(profile["percentage"]), nominal_gflops=work/(float(profile["averageMs"])*1e6),
                flops_per_byte=work/storage)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("profile", type=Path, help="directory with engine.json and layers.csv")
    ap.add_argument("--engine", type=Path, default=SOURCE / "yolo26n_selected.engine")
    args = ap.parse_args()
    if digest(args.engine) != read(args.profile / "engine.json")["sha256"]:
        raise ValueError("engine SHA mismatch")
    configure_tf32(tf32_mode(args.engine))
    import tensorrt as trt
    runtime = trt.Runtime(trt.Logger(trt.Logger.ERROR))
    engine = runtime.deserialize_cuda_engine(bare_engine(args.engine))
    inspector = engine.create_engine_inspector()
    info = json.loads(inspector.get_engine_information(trt.LayerInformationFormat.JSON))
    with (args.profile / "layers.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    profiles = {row["name"]: row for row in rows}
    layers = [x for x in info["Layers"] if x.get("ParameterType") == "Convolution"]
    if not layers or len(profiles) != len(rows) or len({x["Name"] for x in layers}) != len(layers):
        raise ValueError("need unique names and detailed TensorRT inspector output")
    table(args.profile / "conv.csv", [estimate(x, profiles[x["Name"]]) for x in layers])


if __name__ == "__main__":
    main()
