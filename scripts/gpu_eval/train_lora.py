"""Train the same LoRA voice adapter on a Nebius AI Cloud GPU, from the same
JSONL Chief sends to Token Factory (fallback if the Token Factory checkpoint
can't be downloaded).

  python -m app.voice.finetune  # (or the Voice tab) produces train.jsonl via export_jsonl
  /opt/voice/bin/python train_lora.py --data train.jsonl --base Qwen/Qwen3-8B --out /opt/chief/adapter
"""
import argparse

from datasets import load_dataset
from peft import LoraConfig
from trl import SFTConfig, SFTTrainer


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--base", default="Qwen/Qwen3-8B")
    ap.add_argument("--out", default="/opt/chief/adapter")
    ap.add_argument("--epochs", type=int, default=3)
    args = ap.parse_args()
    data = load_dataset("json", data_files=args.data, split="train")
    trainer = SFTTrainer(
        model=args.base,
        train_dataset=data,
        peft_config=LoraConfig(r=16, lora_alpha=16, lora_dropout=0.05, target_modules="all-linear", task_type="CAUSAL_LM"),
        args=SFTConfig(output_dir=args.out, num_train_epochs=args.epochs, per_device_train_batch_size=4,
                       gradient_accumulation_steps=2, learning_rate=1e-4, bf16=True, logging_steps=10,
                       save_strategy="no", assistant_only_loss=True, max_length=4096),
    )
    trainer.train()
    trainer.save_model(args.out)
    print("adapter saved to", args.out)


if __name__ == "__main__":
    main()
