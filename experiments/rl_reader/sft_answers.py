"""The answers the supervised baseline learns: the 9B's own where they are right.

    python -m experiments.rl_reader.sft_answers <train.jsonl> <9B replies.jsonl> <out.jsonl>

Where the 9B is wrong, the answer comes from the label. Needs only pydantic.
"""

import json
import sys
from collections import Counter
from pathlib import Path

from experiments.rl_reader.judge import correct, judge, squeezed
from experiments.rl_reader.prompt import KIND, MAX_QUOTE_WORDS
from experiments.rl_reader.replies import read_rows

REASONS = {
    "FAULT": "The page says the last date for this return has moved later and gives no order.",
    "OTHER_YEAR": "The later date on the page is for another year.",
    "OTHER_THING": "The later date on the page is for something else than the annual return.",
    "REFUSED": "The later date on the page was refused.",
    "REQUESTED": "The later date on the page was only requested.",
    "ORDINARY": "The page does not mention a later date for this return.",
}


def from_label(row: dict) -> str:
    truth, claims = row["truth"], []
    if truth["fault"]:
        quote = " ".join(squeezed(truth["planted"]).split()[:MAX_QUOTE_WORDS])
        claims = [{"kind": KIND, "quote": quote}]
    return json.dumps({"reason": REASONS[truth["category"]], "claims": claims}, ensure_ascii=False)


def answer(row: dict, reply: dict) -> tuple[str, str]:
    """The answer and where it came from."""
    text, source = reply["reply"].strip(), "9B"
    if not correct(row, judge(row, text, reply["ended"])):
        text, source = from_label(row), "label"
    if not correct(row, judge(row, text, True)):
        raise ValueError(f"{row['id']}: the answer to learn is itself wrong")
    return text, source


def build(rows: list[dict], replies: list[dict]) -> list[dict]:
    by_id = {reply["id"]: reply for reply in replies}
    if len(by_id) != len(replies) or set(by_id) != {row["id"] for row in rows}:
        raise SystemExit("the replies do not match the training pages one to one")
    found = []
    for row in rows:
        text, source = answer(row, by_id[row["id"]])
        kept = {key: row[key] for key in ("id", "reporting_period", "page")}
        found.append({**kept, "answer": text, "source": source})
    return found


def main() -> None:
    train, replies, out = map(Path, sys.argv[1:4])
    found = build(read_rows(train), read_rows(replies))
    out.write_text("".join(json.dumps(line) + "\n" for line in found), "utf-8")
    print(f"{out}: {len(found)} answers, {dict(Counter(line['source'] for line in found))}")


if __name__ == "__main__":
    main()
