"""Train a small model with GRPO on the training pages. Used by the smoke run and by stage 7.

    python -m experiments.rl_reader.train_grpo <train.jsonl> <out> <repo> <revision> [options]

Runs on the GPU machine: torch, transformers, trl and peft. One step is: draw some pages, let the
model answer each 8 times, reward every reply, and make the better-than-average replies likelier.
Writes checkpoints, steps.jsonl (one line per step) and run.json. With --validation, also greedy
replies to those pages at every checkpoint. Run again with --resume to go on from the last one.
"""

import argparse
import json
from pathlib import Path

import torch
import transformers
import trl
from datasets import Dataset
from peft import LoraConfig
from transformers import AutoTokenizer
from trl import GRPOConfig, GRPOTrainer

from experiments.rl_reader import prompt
from experiments.rl_reader.replies import read_rows
from experiments.rl_reader.reward import trl_reward
from experiments.rl_reader.watch import END, Steps, Validation


def dataset(rows: list[dict]) -> Dataset:
    """The model is given `prompt` only. `page` and `truth` go to the reward."""
    return Dataset.from_list(
        [{"prompt": prompt.raw(row), "page": row["page"], "truth": row["truth"]} for row in rows]
    )


def configuration(options: argparse.Namespace) -> GRPOConfig:
    replies = options.pages_per_step * options.generations
    if replies % options.micro_batch:
        raise SystemExit("--micro-batch must divide pages per step times generations")
    half = options.precision == "fp16"
    return GRPOConfig(
        output_dir=str(options.out),
        # TRL draws micro_batch * accumulation replies at once, then trains on them in parts.
        per_device_train_batch_size=options.micro_batch,
        gradient_accumulation_steps=replies // options.micro_batch,
        num_generations=options.generations,
        max_completion_length=prompt.MAX_NEW_TOKENS,
        temperature=1.0,
        max_steps=options.steps,
        learning_rate=options.learning_rate,
        lr_scheduler_type="constant",
        max_grad_norm=1.0,
        # A T4 has no bf16, and TRL turns bf16 on unless it is told not to.
        bf16=False,
        fp16=half,
        model_init_kwargs={
            "revision": options.revision,
            "dtype": torch.float16 if half else torch.float32,
        },
        gradient_checkpointing=True,
        logging_steps=1,
        save_steps=options.save_every,
        save_total_limit=None,
        seed=options.seed,
        report_to="none",
        use_cpu=not torch.cuda.is_available(),
        dataloader_pin_memory=torch.cuda.is_available(),
    )


def trainer(options: argparse.Namespace, rows: list[dict], record: dict) -> GRPOTrainer:
    tokenizer = AutoTokenizer.from_pretrained(options.repo, revision=options.revision)
    end = tokenizer.convert_tokens_to_ids(END)
    if tokenizer.eos_token_id != end:
        raise SystemExit(f"TRL would stop at {tokenizer.eos_token!r}, not at {END}")
    callbacks = [Steps(options.out / "steps.jsonl")]
    if options.validation:
        callbacks.append(
            Validation(
                options.out,
                read_rows(options.validation),
                tokenizer,
                record,
                stop_below=options.stop_below,
                hours=options.hours,
            )
        )
    return GRPOTrainer(
        model=options.repo,
        reward_funcs=trl_reward(end, tokenizer.all_special_ids),
        args=configuration(options),
        train_dataset=dataset(rows),
        processing_class=tokenizer,
        peft_config=LoraConfig(
            r=options.rank,
            lora_alpha=2 * options.rank,
            target_modules="all-linear",
            task_type="CAUSAL_LM",
        ),
        callbacks=callbacks,
    )


def parsed(arguments: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("pages", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("repo")
    parser.add_argument("revision")
    parser.add_argument("--precision", choices=("fp16", "fp32"), required=True)
    parser.add_argument("--steps", type=int, required=True)
    parser.add_argument("--pages-per-step", type=int, default=4)
    parser.add_argument("--generations", type=int, default=8)
    parser.add_argument("--micro-batch", type=int, default=8)
    parser.add_argument("--learning-rate", type=float, default=5e-6)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--save-every", type=int, default=50)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--validation", type=Path, help="pages to answer at every checkpoint")
    parser.add_argument("--stop-below", type=float, default=0.0, help="least share of faults found")
    parser.add_argument("--hours", type=float, help="save and stop after this long")
    options = parser.parse_args(arguments)
    if not options.validation and (options.stop_below or options.hours):
        raise SystemExit("--stop-below and --hours need --validation")
    return options


def main() -> None:
    options = parsed()
    options.out.mkdir(parents=True, exist_ok=True)
    begun = any(options.out.glob("checkpoint-*"))
    if begun and not options.resume:
        raise SystemExit(f"{options.out} already holds a run; use --resume or another folder")
    transformers.set_seed(options.seed)
    record = {
        **{key: str(value) for key, value in vars(options).items()},
        "model": options.repo,
        "method": "GRPO",
        "prompt_sha256": prompt.digest(),
        "trl": trl.__version__,
        "transformers": transformers.__version__,
        "torch": torch.__version__,
        "device": torch.cuda.get_device_name() if torch.cuda.is_available() else "cpu",
    }
    work = trainer(options, read_rows(options.pages), record)
    record["trainable"] = sum(p.numel() for p in work.model.parameters() if p.requires_grad)
    (options.out / "run.json").write_text(json.dumps(record, indent=1) + "\n", "utf-8")
    work.train(resume_from_checkpoint=begun)
    work.save_model(str(options.out / "final"))
    print(f"finished {work.state.global_step} steps", flush=True)


if __name__ == "__main__":
    main()
