"""메모리가 작은 Jetson에서 exp04의 일반 LoRA를 텐서 단위로 합친다."""
import argparse
import json
from pathlib import Path
import shutil

import torch
from safetensors import safe_open
from safetensors.torch import save_file

from models import digest


def merge(root: Path) -> None:
    base = root / "base"
    weights = base / "model.safetensors"
    adapter = root / "adapter" / "adapter_model.safetensors"
    cfg = json.loads((adapter.parent / "adapter_config.json").read_text())
    if (digest(weights) != "f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b"
            or digest(adapter) != "e78348a6449ee407a6cd7214eac2b3c86bd5e4cac8898f037a3406cbbbcbba83"
            or cfg["r"] != 16 or cfg["lora_alpha"] != 32):
        raise ValueError("Qwen3-0.6B 원본 또는 epoch 4 어댑터 불일치")
    output = root / "merged"
    output.mkdir(exist_ok=False)
    for filename in ("config.json", "tokenizer.json", "tokenizer_config.json", "vocab.json",
                     "merges.txt", "generation_config.json"):
        shutil.copyfile(base / filename, output / filename)
    torch.set_num_threads(2)
    mapping, used, size = {}, set(), 0
    scale = cfg["lora_alpha"] / cfg["r"]
    with safe_open(weights, framework="pt") as model, safe_open(adapter, framework="pt") as lora:
        keys = [k for k in model.keys() if k != "lm_head.weight"]
        # Qwen3-0.6B는 임베딩과 출력 가중치를 공유한다.
        if not torch.equal(model.get_tensor("lm_head.weight"), model.get_tensor("model.embed_tokens.weight")):
            raise ValueError("공유 가중치 확인 필요")
        for i, key in enumerate(keys, 1):
            value = model.get_tensor(key)
            a, b = ["base_model.model." + key.replace(".weight", f".lora_{side}.weight") for side in "AB"]
            if a in lora.keys():
                value = value.float() + (lora.get_tensor(b).float() @ lora.get_tensor(a).float()) * scale
                used.update((a, b))
                if not torch.isfinite(value).all():
                    raise ValueError(key)
            name = f"model-{i:05d}-of-{len(keys):05d}.safetensors"
            save_file({key: value}, output / name, metadata={"format": "pt"})
            size += value.numel() * value.element_size()
            mapping[key] = name
        if len(used) != 392 or used != set(lora.keys()):
            raise ValueError("어댑터 적용 대상 불일치")
    (output / "model.safetensors.index.json").write_text(json.dumps(
        {"metadata": {"total_size": size}, "weight_map": mapping}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    merge(parser.parse_args().root)
