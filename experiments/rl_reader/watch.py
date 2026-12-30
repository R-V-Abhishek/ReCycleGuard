"""What both trainers write down while they run, and the checks that can stop them.

Needs torch and transformers. Every checkpoint answers the validation pages, greedy, because the
training reward also rises when a model only gets less random.
"""

import json
import math
import time
from pathlib import Path

import torch
from transformers import TrainerCallback

from experiments.rl_reader import prompt
from experiments.rl_reader.judge import measured
from experiments.rl_reader.replies import append

END = "<|im_end|>"


class Steps(TrainerCallback):
    """One line per step, written at once, so a killed run still shows how far it came."""

    def __init__(self, path: Path):
        self.path, self.began = path, time.time()

    def on_step_begin(self, args, state, control, **_):
        self.began = time.time()

    def on_log(self, args, state, control, logs=None, **_):
        line = {"step": state.global_step, "seconds": round(time.time() - self.began, 2)}
        if torch.cuda.is_available():
            line["peak_gib"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)
        numbers = {k: v for k, v in (logs or {}).items() if isinstance(v, (int, float))}
        # JSON has no NaN; a step that produced one must still be visible.
        line |= {k: v if math.isfinite(v) else str(v) for k, v in numbers.items()}
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(line) + "\n")


def answers(model, tokenizer, rows: list[dict], batch: int) -> list[tuple[str, bool]]:
    """One greedy reply per page. Only the prompt goes in; the truth of a page does not."""
    end = tokenizer.convert_tokens_to_ids(END)
    device = next(model.parameters()).device
    order = sorted(range(len(rows)), key=lambda n: len(rows[n]["page"]))  # little padding
    found: dict[int, tuple[str, bool]] = {}
    for start in range(0, len(order), batch):
        chosen = order[start : start + batch]
        inputs = tokenizer(
            [prompt.raw(rows[n]) for n in chosen],
            return_tensors="pt",
            padding=True,
            padding_side="left",
            add_special_tokens=False,
        ).to(device)
        with torch.inference_mode():
            tokens = model.generate(
                **inputs,
                do_sample=False,
                use_cache=True,
                max_new_tokens=prompt.MAX_NEW_TOKENS,
                eos_token_id=end,
                pad_token_id=tokenizer.pad_token_id,
            )[:, inputs["input_ids"].shape[1] :].tolist()
        for n, new in zip(chosen, tokens, strict=True):
            ended = end in new
            kept = new[: new.index(end)] if ended else new
            found[n] = (tokenizer.decode(kept, skip_special_tokens=False), ended)
    return [found[n] for n in range(len(rows))]


class Validation(TrainerCallback):
    """Answer the validation pages before training and at every checkpoint.

    Each check is a folder that score.py can read. The run stops when the share of faults found
    falls below `stop_below`, which is the slide to always answering "nothing found", and when
    `hours` are used up. Both stops leave a checkpoint.
    """

    def __init__(self, out: Path, rows, tokenizer, record, *, stop_below=0.0, hours=None, batch=16):
        self.out, self.rows, self.tokenizer, self.record = out, rows, tokenizer, record
        self.stop_below, self.batch = stop_below, batch
        self.limit = time.time() + hours * 3600 if hours else math.inf

    def check(self, model, step: int) -> dict:
        began, training = time.time(), model.training
        model.eval()
        try:
            replies = answers(model, self.tokenizer, self.rows, self.batch)
        finally:
            model.train(training)
        folder = self.out / "validation" / f"step-{step:03d}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "replies.jsonl").unlink(missing_ok=True)
        for row, (text, ended) in zip(self.rows, replies, strict=True):
            append(folder / "replies.jsonl", row["id"], [("greedy", text, ended)])
        (folder / "run.json").write_text(json.dumps(self.record, indent=1) + "\n", "utf-8")
        line = {"step": step, **measured(self.rows, replies)}
        line["seconds"] = round(time.time() - began, 1)
        with (self.out / "validation.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(line) + "\n")
        print("validation", json.dumps(line), flush=True)
        return line

    def on_train_begin(self, args, state, control, model=None, **_):
        if state.global_step == 0:
            self.check(model, 0)

    def on_step_end(self, args, state, control, **_):
        if time.time() > self.limit:
            print(f"time limit at step {state.global_step}", flush=True)
            control.should_save = control.should_training_stop = True

    def on_save(self, args, state, control, model=None, **_):
        if self.check(model, state.global_step)["faults_found"] < self.stop_below:
            print(f"stopped: under {self.stop_below} of the faults found", flush=True)
            control.should_training_stop = True
