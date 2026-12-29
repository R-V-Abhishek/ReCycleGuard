"""Ask the pinned llama-server (the pipeline's own 9B) about every page. Standard library only.

python -m experiments.rl_reader.generate_server <pages.jsonl> <out> [--url ...] [--slots 3]
"""

import argparse
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from experiments.rl_reader import prompt
from experiments.rl_reader.replies import append, finished, read_rows


def call(url: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.load(response)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("pages", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:8766")
    parser.add_argument("--slots", type=int, default=3)
    options = parser.parse_args()
    options.out.mkdir(parents=True, exist_ok=True)
    path = options.out / "replies.jsonl"
    served = call(f"{options.url}/v1/models")["data"][0]["id"]
    record = {
        "model": served,
        "engine": "llama-server",
        "samples": 0,
        "prompt_sha256": prompt.digest(),
    }
    (options.out / "run.json").write_text(json.dumps(record, indent=1) + "\n", "utf-8")
    done = finished(path, 1)
    rows = [row for row in read_rows(options.pages) if row["id"] not in done]

    def ask(row: dict) -> tuple[str, str, bool]:
        body = {
            "model": served,
            "prompt": prompt.raw(row),
            "max_tokens": prompt.MAX_NEW_TOKENS,
            "temperature": 0.0,
            "seed": 0,
            "cache_prompt": False,
            "stop": ["<|im_end|>"],
        }
        choice = call(f"{options.url}/v1/completions", body)["choices"][0]
        return "greedy", choice["text"], choice["finish_reason"] == "stop"

    started = time.time()
    with ThreadPoolExecutor(options.slots) as pool:
        for count, (row, reply) in enumerate(zip(rows, pool.map(ask, rows), strict=True), 1):
            append(path, row["id"], [reply])
            if count % 20 == 0:
                print(f"9B: {count} of {len(rows)}, {time.time() - started:.0f} s", flush=True)
    print("9B: finished", flush=True)


if __name__ == "__main__":
    main()
