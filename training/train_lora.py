"""Colab LoRA 학습. 모델마다 함수 호출 형식이 달라 각 모델의 chat template에 맡긴다.

pip install -U transformers datasets peft trl accelerate
python -m training.train_lora --model Qwen/Qwen3-0.6B --limit 40      # 먼저 30~50건으로 완주
python -m training.train_lora --model google/functiongemma-270m-it --limit 40
"""
import argparse
import json

from edge.llm.context import messages
from edge.llm.functions import TOOLS


def to_messages(row):
    call = row["target"]
    answer = {"role": "assistant", "content": "" if call else "그랬구나, 내가 옆에 있을게."}
    if call:
        answer["tool_calls"] = [{"type": "function", "function": {"name": call["name"], "arguments": call["args"]}}]
    return messages(row["input"]) + [answer]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--data", default="training/data/draft.jsonl")
    p.add_argument("--limit", type=int)
    p.add_argument("--epochs", type=float, default=3)
    p.add_argument("--out", default="runs/lora")
    p.add_argument("--allow-unreviewed", action="store_true", help="검수 전 데이터로 시험 학습")
    a = p.parse_args()

    import random
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from trl import SFTConfig, SFTTrainer

    with open(a.data, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    if not a.allow_unreviewed:
        rows = [r for r in rows if r["reviewed"]]
    tok = AutoTokenizer.from_pretrained(a.model)

    def dataset(split, limit=None):
        chosen = [r for r in rows if r["split"] == split]
        random.Random(0).shuffle(chosen)
        out = []
        for r in chosen[:limit]:
            msgs, kw = to_messages(r), {"tools": TOOLS, "tokenize": False, "enable_thinking": False}
            prompt = tok.apply_chat_template(msgs[:-1], add_generation_prompt=True, **kw)
            full = tok.apply_chat_template(msgs, **kw)
            if not full.startswith(prompt):
                raise SystemExit("chat template의 프롬프트와 전체 문장이 이어지지 않음: 형식을 확인할 것")
            out.append({"prompt": prompt, "completion": full[len(prompt):]})
        if not out:
            raise SystemExit(f"{split} 데이터가 없음: 먼저 검수하거나 --allow-unreviewed 사용")
        return Dataset.from_list(out)

    trainer = SFTTrainer(
        model=AutoModelForCausalLM.from_pretrained(a.model, torch_dtype="auto"),
        processing_class=tok, train_dataset=dataset("train", a.limit), eval_dataset=dataset("validation"),
        peft_config=LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM", target_modules="all-linear"),
        args=SFTConfig(output_dir=a.out, num_train_epochs=a.epochs, per_device_train_batch_size=4, learning_rate=2e-4,
                       eval_strategy="epoch", logging_steps=10, report_to="none", max_length=2048))
    trainer.train()
    merged = trainer.model.merge_and_unload()
    merged.save_pretrained(a.out + "/merged")
    tok.save_pretrained(a.out + "/merged")


if __name__ == "__main__":
    main()
