"""Stage 5: does GRPO run on a T4 at all, how fast, and does it survive being killed?

    python -m experiments.rl_reader.smoke run <train.jsonl> <validation pages> <out> [--fast <dir>]
    python -m experiments.rl_reader.smoke generate <validation pages> <out.json> <repo> <revision> \
        --precision fp16

`run` starts every check as its own process, so one crash costs one check, and writes a line per
check to results.jsonl. It never trains long enough to say anything about quality.
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from experiments.rl_reader import prompt
from experiments.rl_reader.replies import read_rows

SMALL = ("Qwen/Qwen3.5-0.8B", "2fc06364715b967f1860aea9cf38778875588b17")
MAIN = ("Qwen/Qwen3.5-2B", "15852e8c16360a2fea060d615a32b45270f8a8fc")
MODULE = "experiments.rl_reader"
OUT_OF_MEMORY = "out of memory"


def generate(options: argparse.Namespace) -> None:
    """Is a padded batch the same model as one page at a time, and what does batching save?"""
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(
        options.repo, revision=options.revision, padding_side="left"
    )
    dtype = torch.float16 if options.precision == "fp16" else torch.float32
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = AutoModelForCausalLM.from_pretrained(
        options.repo, revision=options.revision, dtype=dtype
    )
    model = model.to(device).eval()
    end = tokenizer.convert_tokens_to_ids("<|im_end|>")
    rows = read_rows(options.pages)[: options.count]

    def ask(chosen: list[dict], **how) -> tuple[list[str], float, int]:
        texts = [prompt.raw(row) for row in chosen]
        inputs = tokenizer(texts, return_tensors="pt", padding=True, add_special_tokens=False)
        started = time.time()
        with torch.inference_mode():
            found = model.generate(
                **inputs.to(device),
                max_new_tokens=options.new_tokens,
                eos_token_id=end,
                pad_token_id=tokenizer.pad_token_id,
                **how,
            )[:, inputs["input_ids"].shape[1] :]
        return (
            tokenizer.batch_decode(found, skip_special_tokens=True),
            round(time.time() - started, 1),
            found.shape[1],
        )

    alone = [ask([row], do_sample=False)[0][0] for row in rows]
    together = ask(rows, do_sample=False)[0]

    # The same page with and without padding in front: how far apart are the next-token odds?
    # The first row of the batch is a short page, so it is the one that gets padding.
    short = min(rows, key=lambda row: len(row["page"]))
    long = max(rows, key=lambda row: len(row["page"]))
    pair = tokenizer(
        [prompt.raw(short), prompt.raw(long)],
        return_tensors="pt",
        padding=True,
        add_special_tokens=False,
    ).to(device)
    single = tokenizer(prompt.raw(short), return_tensors="pt", add_special_tokens=False).to(device)
    with torch.inference_mode():
        padded = model(**pair).logits[0, -1].float().log_softmax(-1)
        plain = model(**single).logits[0, -1].float().log_softmax(-1)
    likely = plain.topk(20).indices

    sampling = {"do_sample": True, "temperature": 1.0, "top_p": 1.0, "top_k": 0}
    speeds = []
    for pages in (1, 2, 4):
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()
        torch.manual_seed(0)
        try:
            _, seconds, length = ask(rows[:pages], **sampling, num_return_sequences=8)
        except torch.OutOfMemoryError:
            speeds.append({"replies": 8 * pages, "error": OUT_OF_MEMORY})
            break
        peak = torch.cuda.max_memory_allocated() / 2**30 if torch.cuda.is_available() else 0
        speeds.append(
            {
                "replies": 8 * pages,
                "seconds": seconds,
                "longest": length,
                "peak_gib": round(peak, 2),
            }
        )
    record = {
        "same_replies": sum(a == b for a, b in zip(alone, together, strict=True)),
        "of": len(rows),
        "padding_tokens": int((pair["attention_mask"][0] == 0).sum()),
        "largest_logprob_change_top20": round((padded - plain)[likely].abs().max().item(), 5),
        "finite": bool(torch.isfinite(plain).all()),
        "speeds": speeds,
        "alone": alone,
        "together": together,
    }
    options.out.write_text(json.dumps(record, indent=1) + "\n", "utf-8")


class Smoke:
    def __init__(self, options: argparse.Namespace):
        self.options, self.out = options, options.out
        self.results = self.out / "results.jsonl"
        self.out.mkdir(parents=True, exist_ok=True)

    def note(self, name: str, **facts) -> None:
        line = {"check": name, **facts}
        with self.results.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(line) + "\n")
        print(json.dumps(line)[:600], flush=True)

    def start(self, name: str, command: list, fast: bool) -> tuple[subprocess.Popen, Path]:
        environment = dict(os.environ)
        if fast:
            environment["PYTHONPATH"] = os.pathsep.join(
                [str(self.options.fast), environment.get("PYTHONPATH", "")]
            )
        log = self.out / f"{name}.log"
        with log.open("ab") as stream:
            process = subprocess.Popen(
                [sys.executable, "-m", *map(str, command)],
                stdout=stream,
                stderr=subprocess.STDOUT,
                env=environment,
            )
        return process, log

    def wait(self, process: subprocess.Popen, minutes: float) -> int | str:
        try:
            return process.wait(minutes * 60)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            return "stopped at the time limit"

    def generation(self, name: str, model: tuple, precision: str, fast: bool = False) -> None:
        target = self.out / f"{name}.json"
        command = [f"{MODULE}.smoke", "generate", self.options.pages, target, *model]
        process, log = self.start(name, [*command, "--precision", precision], fast)
        code = self.wait(process, 25)
        facts = json.loads(target.read_text("utf-8")) if target.is_file() else {}
        facts = {k: v for k, v in facts.items() if k not in {"alone", "together"}}
        self.note(name, exit=code, **facts, **({} if code == 0 else {"log": tail(log)}))

    def training(
        self,
        name: str,
        model: tuple,
        precision: str,
        steps: int,
        *,
        kill_at: int | None = None,
        fast: bool = False,
    ) -> None:
        """Train a few steps, in smaller parts if memory runs out; optionally kill and resume.

        Checkpoints come every kill_at // 2 steps: use an odd kill_at, so none is half written.
        """
        for micro in (8, 4, 2):
            folder = self.out / f"{name}-micro{micro}"
            command = [
                f"{MODULE}.train_grpo",
                self.options.train,
                folder,
                *model,
                *("--precision", precision),
                *("--steps", steps),
                *("--micro-batch", micro),
                *("--save-every", max(1, (kill_at or steps) // 2)),
            ]
            process, log = self.start(folder.name, command, fast)
            if kill_at:
                self.kill_after(process, folder / "steps.jsonl", kill_at)
            code = self.wait(process, 45)
            lines = steps_of(folder)
            if code not in (0, -signal.SIGKILL) and OUT_OF_MEMORY in tail(log, 20000).lower():
                self.note(folder.name, exit=code, problem=OUT_OF_MEMORY, steps=len(lines))
                continue
            before = len(lines)
            if kill_at and code == -signal.SIGKILL:
                process, log = self.start(folder.name, [*command, "--resume"], fast)
                code = self.wait(process, 45)
                lines = steps_of(folder)
            timed = [line["seconds"] for line in lines[1:]] or [0]
            self.note(
                folder.name,
                exit=code,
                steps=[line["step"] for line in lines],
                lines_before_the_kill=before if kill_at else None,
                seconds_per_step=round(sorted(timed)[len(timed) // 2], 1),
                peak_gib=max((line.get("peak_gib", 0) for line in lines), default=0),
                not_finite=[
                    [line["step"], key]
                    for line in lines
                    for key, value in line.items()
                    if value in ("nan", "inf", "-inf")
                ],
                rewards=[round(line["reward"], 2) for line in lines if "reward" in line],
                **({} if code == 0 else {"log": tail(log)}),
            )
            return

    def kill_after(self, process: subprocess.Popen, path: Path, step: int) -> None:
        limit = time.time() + 45 * 60
        while process.poll() is None and time.time() < limit:
            if path.is_file() and path.read_text("utf-8").count("\n") >= step:
                process.kill()
                return
            time.sleep(1)


def steps_of(folder: Path) -> list[dict]:
    path = folder / "steps.jsonl"
    lines = read_rows(path) if path.is_file() else []
    return [line for line in lines if "reward" in line]  # the last log of a run is its summary


def tail(log: Path, characters: int = 1500) -> str:
    return log.read_text(errors="replace")[-characters:]


def run(options: argparse.Namespace) -> None:
    smoke = Smoke(options)
    smoke.generation("generate-2b-fp32", MAIN, "fp32")
    smoke.generation("generate-2b-fp16", MAIN, "fp16")
    if options.fast:
        smoke.generation("generate-2b-fp32-fast", MAIN, "fp32", fast=True)
        smoke.generation("generate-2b-fp16-fast", MAIN, "fp16", fast=True)
    smoke.training("train-0.8b-fp16", SMALL, "fp16", 20)
    smoke.training("train-2b-fp16", MAIN, "fp16", 20, kill_at=13)
    smoke.training("train-2b-fp32", MAIN, "fp32", 10)
    if options.fast:
        smoke.training("train-2b-fp16-fast", MAIN, "fp16", 10, fast=True)
    smoke.training("train-0.8b-fp32", SMALL, "fp32", 10)
    print("smoke run finished", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="action", required=True)
    whole = actions.add_parser("run")
    whole.add_argument("train", type=Path)
    whole.add_argument("pages", type=Path)
    whole.add_argument("out", type=Path)
    whole.add_argument("--fast", type=Path, help="folder holding the optional fast kernels")
    one = actions.add_parser("generate")
    one.add_argument("pages", type=Path)
    one.add_argument("out", type=Path)
    one.add_argument("repo")
    one.add_argument("revision")
    one.add_argument("--precision", choices=("fp16", "fp32"), required=True)
    one.add_argument("--count", type=int, default=8)
    one.add_argument("--new-tokens", type=int, default=prompt.MAX_NEW_TOKENS)
    options = parser.parse_args()
    {"run": run, "generate": generate}[options.action](options)


if __name__ == "__main__":
    main()
