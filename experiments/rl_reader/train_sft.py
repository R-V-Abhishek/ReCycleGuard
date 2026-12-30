"""Stage 6: train the same small model on right answers, the obvious cheaper method than GRPO.

    python -m experiments.rl_reader.train_sft <answers.jsonl> <validation.jsonl> <out> <repo> \
        <revision> --precision fp16

The model reads the same prompt as everywhere else, and learns only the tokens of the answer. LoRA
has the same size as in GRPO, so the two differ in the method, not in what may change.
"""

import argparse
import json
from pathlib import Path

import torch
import transformers
from peft import LoraConfig, get_peft_model
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    DataCollatorForSeq2Seq,
    Trainer,
    TrainingArguments,
)

from experiments.rl_reader import prompt
from experiments.rl_reader.replies import read_rows
from experiments.rl_reader.watch import END, Steps, Validation

IGNORED = -100  # the loss skips these places


def example(tokenizer, row: dict) -> dict:
    """The prompt is shown but not learned; the answer and its end token are learned."""
    asked = tokenizer(prompt.raw(row), add_special_tokens=False)["input_ids"]
    told = tokenizer(row["answer"] + END, add_special_tokens=False)["input_ids"]
    return {
        "input_ids": asked + told,
        "attention_mask": [1] * (len(asked) + len(told)),
        "labels": [IGNORED] * len(asked) + told,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("answers", type=Path)
    parser.add_argument("validation", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("repo")
    parser.add_argument("revision")
    parser.add_argument("--precision", choices=("fp16", "fp32"), required=True)
    parser.add_argument("--epochs", type=float, default=3)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--micro-batch", type=int, default=2)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--save-every", type=int, default=60)
    parser.add_argument("--seed", type=int, default=0)
    options = parser.parse_args()
    if options.out.exists() and any(options.out.iterdir()):
        raise SystemExit(f"{options.out} already holds a run; use another folder")
    if options.batch % options.micro_batch:
        raise SystemExit("--micro-batch must divide --batch")
    options.out.mkdir(parents=True, exist_ok=True)
    transformers.set_seed(options.seed)
    half, cuda = options.precision == "fp16", torch.cuda.is_available()
    tokenizer = AutoTokenizer.from_pretrained(options.repo, revision=options.revision)
    model = AutoModelForCausalLM.from_pretrained(
        options.repo, revision=options.revision, dtype=torch.float16 if half else torch.float32
    )
    model = get_peft_model(
        model,
        LoraConfig(
            r=options.rank,
            lora_alpha=2 * options.rank,
            target_modules="all-linear",
            task_type="CAUSAL_LM",
        ),
    )
    record = {
        **{key: str(value) for key, value in vars(options).items()},
        "model": options.repo,
        "method": "SFT",
        "prompt_sha256": prompt.digest(),
        "transformers": transformers.__version__,
        "torch": torch.__version__,
        "device": torch.cuda.get_device_name() if cuda else "cpu",
        "trainable": sum(p.numel() for p in model.parameters() if p.requires_grad),
    }
    (options.out / "run.json").write_text(json.dumps(record, indent=1) + "\n", "utf-8")
    work = Trainer(
        model=model,
        args=TrainingArguments(
            output_dir=str(options.out),
            # Small parts: the model scores the whole vocabulary at every place, which takes memory.
            per_device_train_batch_size=options.micro_batch,
            gradient_accumulation_steps=options.batch // options.micro_batch,
            num_train_epochs=options.epochs,
            learning_rate=options.learning_rate,
            max_grad_norm=1.0,
            bf16=False,
            fp16=half,
            gradient_checkpointing=True,
            gradient_checkpointing_kwargs={"use_reentrant": False},
            logging_steps=1,
            save_steps=options.save_every,
            seed=options.seed,
            report_to="none",
            use_cpu=not cuda,
            dataloader_pin_memory=cuda,
        ),
        train_dataset=[example(tokenizer, row) for row in read_rows(options.answers)],
        data_collator=DataCollatorForSeq2Seq(tokenizer, label_pad_token_id=IGNORED),
        callbacks=[
            Steps(options.out / "steps.jsonl"),
            Validation(options.out, read_rows(options.validation), tokenizer, record),
        ],
    )
    work.train()
    print(f"finished {work.state.global_step} steps", flush=True)


if __name__ == "__main__":
    main()
