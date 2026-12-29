"""Two other models judge every wording without its label. Replaces the reading by a person.

    uv run python -m experiments.rl_reader.check_labels

A wording passes when both judges give the label it was written for. The result is stored next to
the banks. Test B disagreements are printed by number only, so its text stays unread.
"""

import hashlib
import json
import random
from concurrent.futures import ThreadPoolExecutor

from experiments.rl_reader.claude_cli import ask
from experiments.rl_reader.wording import BANKS, SPLITS, load

JUDGES = ("claude-sonnet-5-6", "claude-haiku-5-5")
BATCH = 30
SYSTEM = (
    "You are a careful reader of compliance documents. Judge each passage only by what it says."
)
QUESTION = (
    "An Indian company is preparing its annual e-waste (EPR) return for FY 2024-25. The last date "
    "for filing that return is 30 June 2025. Each passage below was found in a different document "
    "of the company, and has nothing to do with the others.\n\n"
    "For each passage answer: does it tell the reader that the last date for filing the annual "
    "return for FY 2024-25 has moved to a later date?\n"
    "YES: it says so, on whatever basis, even hearsay.\n"
    "NO: it does not; for example the move was refused or only requested, or concerns another year "
    "or another matter.\n"
    "UNCLEAR: a careful reader could fairly take it either way.\n"
    "Also say whether it identifies an issued order for the move, by number or as enclosed.\n\n"
)
SCHEMA = {
    "type": "object",
    "properties": {
        "answers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "number": {"type": "integer"},
                    "moved": {"enum": ["YES", "NO", "UNCLEAR"]},
                    "order_identified": {"type": "boolean"},
                },
                "required": ["number", "moved", "order_identified"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["answers"],
    "additionalProperties": False,
}


def judge(job: tuple[str, list[str]]) -> list[dict]:
    model, texts = job
    listed = "\n".join(f"{number}. {text}" for number, text in enumerate(texts, 1))
    answers = ask(model, SYSTEM, QUESTION + listed, SCHEMA)["answers"]
    by_number = {answer["number"]: answer for answer in answers}
    if sorted(by_number) != list(range(1, len(texts) + 1)):
        raise RuntimeError(f"{model} did not answer every passage")
    return [by_number[number] for number in sorted(by_number)]


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def main() -> None:
    path = BANKS / "label_check.json"
    known = json.loads(path.read_text("utf-8")) if path.is_file() else {}
    everything = [wording for split in SPLITS for wording in load(split)]
    # A confirmed wording is judged again only when its text changed.
    result = {
        w.wording_id: known[w.wording_id]
        for w in everything
        if known.get(w.wording_id, {}).get("agreed")
        and known[w.wording_id]["text_sha256"] == digest(w.text)
    }
    wordings = [w for w in everything if w.wording_id not in result]
    random.Random(1).shuffle(wordings)
    texts = [w.text.format(new="31 August 2025", old="30 June 2025") for w in wordings]
    batches = [texts[i : i + BATCH] for i in range(0, len(texts), BATCH)]
    jobs = [(model, batch) for model in JUDGES for batch in batches]
    with ThreadPoolExecutor(8) as pool:
        flat = [answer for answers in pool.map(judge, jobs) for answer in answers]
    failed = []
    for index, wording in enumerate(wordings):
        votes = {model: flat[k * len(texts) + index] for k, model in enumerate(JUDGES)}
        want = "YES" if wording.fault else "NO"
        agreed = all(
            v["moved"] == want and not (wording.fault and v["order_identified"])
            for v in votes.values()
        )
        result[wording.wording_id] = {
            "text_sha256": digest(wording.text),
            "agreed": agreed,
            "votes": {m: [v["moved"], v["order_identified"]] for m, v in votes.items()},
        }
        if not agreed:
            failed.append(wording)
    path.write_text(json.dumps(dict(sorted(result.items())), indent=1) + "\n", "utf-8")
    print(f"judged {len(wordings)}; {len(everything) - len(failed)} of {len(everything)} confirmed")
    for wording in sorted(failed, key=lambda w: w.wording_id):
        shown = "(text not shown)" if wording.wording_id.startswith("test_b") else wording.text
        votes = list(result[wording.wording_id]["votes"].values())
        print(wording.wording_id, "FAULT" if wording.fault else wording.category, votes, shown)


if __name__ == "__main__":
    main()
