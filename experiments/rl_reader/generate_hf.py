"""Ask a Hugging Face model about every page: one greedy reply, then sampled ones.

    python -m experiments.rl_reader.generate_hf <pages.jsonl> <out> <repo> <revision> [--samples 8]

Runs on the GPU machine and needs only torch and transformers. One page at a time, so no padding
can change a reply. Sampling is plain (temperature 1, nothing cut), as GRPO's own will be.
"""

import argparse
import json
import time
from pathlib import Path

import torch
import transformers
from transformers import AutoModelForCausalLM, AutoTokenizer

from experiments.rl_reader import prompt
from experiments.rl_reader.replies import append, finished, read_rows


def generate(model, tokenizer, row: dict, samples: int) -> list[tuple[str, str, bool]]:
    text = prompt.raw(row)
    inputs = tokenizer(text, return_tensors="pt", add_special_tokens=False).to(model.device)
    start = inputs["input_ids"].shape[1]
    end = tokenizer.convert_tokens_to_ids("<|im_end|>")
    fixed = {
        "max_new_tokens": prompt.MAX_NEW_TOKENS,
        "eos_token_id": end,
        "pad_token_id": tokenizer.pad_token_id,
    }
    found = []
    with torch.inference_mode():
        batches = [model.generate(**inputs, **fixed, do_sample=False)]
        if samples:
            # A seed per page, so a resumed run gives the replies an unbroken one would.
            torch.manual_seed(int(row["id"].split(":")[1], 16) % 2**31)
            batches.append(
                model.generate(
                    **inputs,
                    **fixed,
                    do_sample=True,
                    temperature=1.0,
                    top_p=1.0,
                    top_k=0,
                    num_return_sequences=samples,
                )
            )
    names = ["greedy", *(f"sample_{n}" for n in range(samples))]
    for name, tokens in zip(names, (t for batch in batches for t in batch), strict=True):
        new = tokens[start:].tolist()
        ended = end in new
        kept = new[: new.index(end)] if ended else new
        found.append((name, tokenizer.decode(kept, skip_special_tokens=False), ended))
    return found


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("pages", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("repo")
    parser.add_argument("revision")
    parser.add_argument("--samples", type=int, default=8)
    options = parser.parse_args()
    options.out.mkdir(parents=True, exist_ok=True)
    path = options.out / "replies.jsonl"
    tokenizer = AutoTokenizer.from_pretrained(options.repo, revision=options.revision)
    # float32: a T4 has no bf16, and fp16 can overflow to NaN in this model family.
    model = AutoModelForCausalLM.from_pretrained(
        options.repo, revision=options.revision, dtype=torch.float32
    )
    model = model.to("cuda" if torch.cuda.is_available() else "cpu").eval()
    rows = read_rows(options.pages)
    done = finished(path, options.samples + 1)
    record = {
        "model": options.repo,
        "revision": options.revision,
        "engine": f"transformers {transformers.__version__}, torch {torch.__version__}",
        "precision": "float32",
        "device": torch.cuda.get_device_name() if torch.cuda.is_available() else "cpu",
        "samples": options.samples,
        "prompt_sha256": prompt.digest(),
    }
    (options.out / "run.json").write_text(json.dumps(record, indent=1) + "\n", "utf-8")
    print(record, f"{len(done)} of {len(rows)} pages already done", flush=True)
    started, count = time.time(), 0
    for row in rows:
        if row["id"] in done:
            continue
        append(path, row["id"], generate(model, tokenizer, row, options.samples))
        count += 1
        if count in (1, 5) or count % 20 == 0:
            pace = (time.time() - started) / count
            left = (len(rows) - len(done) - count) * pace / 60
            print(f"{options.repo}: {count} pages, {pace:.1f} s each, {left:.0f} min left")
            print("", end="", flush=True)
    print(f"{options.repo}: finished", flush=True)


if __name__ == "__main__":
    main()
