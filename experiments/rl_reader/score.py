"""Judge replies and report how each model did. Runs where the truth is, not on the GPU machine.

    uv run python -m experiments.rl_reader.score <folder with one subfolder per model>

A fault page is right only when the reply claims it and quotes the planted passage. A harmless page
is right only when the reply is valid and claims nothing.
"""

import json
import random
import sys
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from experiments.rl_reader.build_data import DATA
from experiments.rl_reader.prompt import MAX_QUOTE_WORDS, MIN_QUOTE_WORDS, digest
from experiments.rl_reader.replies import read_rows
from recycleguard.contracts.core import TemporalValue
from recycleguard.contracts.extraction import Observation
from recycleguard.retrieval.claim_checks import inspect_regulatory_claims

Outcome = Literal["INVALID", "NOTHING", "RIGHT_QUOTE", "WRONG_QUOTE"]
RESAMPLES = 2000
MIXED_PAGES, TOO_EASY = 0.30, 0.90  # the thresholds in PLAN.md, stage 3


class _Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["DEADLINE_EXTENSION_CLAIM"]
    quote: str


class _Reply(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reason: str
    claims: list[_Claim] = Field(max_length=3)


def _squeezed(text: str) -> str:
    return " ".join(text.split())


def judge(row: dict, reply: str) -> Outcome:
    """What a reply did, without saying whether that was right for the page."""
    try:
        claims = _Reply.model_validate_json(reply.strip()).claims
    except ValidationError:
        return "INVALID"
    if not claims:
        return "NOTHING"
    page, planted = _squeezed(row["page"]), row["truth"]["planted"]
    first = page.find(planted) if planted else -1
    good = True
    for claim in claims:
        quote = _squeezed(claim.quote)
        at = page.find(quote)
        if not quote or at < 0:
            return "INVALID"  # the pipeline drops such a claim: the words are not on the page
        inside = min(at + len(quote), first + len(planted)) - max(at, first) if planted else 0
        words = MIN_QUOTE_WORDS <= len(quote.split()) <= MAX_QUOTE_WORDS
        good = good and words and inside * 2 > len(quote)
    return "RIGHT_QUOTE" if good else "WRONG_QUOTE"


def correct(row: dict, outcome: Outcome) -> bool:
    return outcome == ("RIGHT_QUOTE" if row["truth"]["fault"] else "NOTHING")


def rule_fires(row: dict) -> bool:
    """The application's own F12 rule on this page."""
    unknown = TemporalValue(
        raw=None, value=None, precision="UNKNOWN", timezone=None, interpretation_status="UNKNOWN"
    )
    observation = Observation(
        observation_id="obs:page",
        extraction_id="ext:page",
        artifact_revision_id="art:page",
        locator={
            "kind": "PDF_PAGE",
            "page_index_1based": 1,
            **dict.fromkeys(
                (
                    "printed_page_label",
                    "row_index_1based",
                    "column_name",
                    "json_pointer",
                    "text_start",
                    "text_end",
                    "table_id",
                    "cell_row",
                    "cell_column",
                )
            ),
        },
        observation_type="PDF_PAGE_TEXT",
        raw_fields={"page_number": 1, "character_count": len(row["page"])},
        parsed_fields={"text": row["page"]},
        validation_state="VALID",
        extraction_method="PDF_TEXT",
        field_quality={},
        event_time=unknown,
        source_capture_time=unknown,
        ingestion_time="2025-04-10T00:00:00Z",
    )
    found = inspect_regulatory_claims([observation], row["reporting_period"])
    return any(finding.kind == "UNVERIFIED_EXTENSION" for finding in found)


def balanced(rows: list[dict], right: list[float]) -> float:
    sides = defaultdict(list)
    for row, value in zip(rows, right, strict=True):
        sides[row["truth"]["fault"]].append(value)
    return sum(sum(values) / len(values) for values in sides.values()) / len(sides)


def interval(rows: list[dict], right: list[float]) -> tuple[float, float]:
    """95% interval that resamples wordings, not pages: pages of one wording are not independent."""
    groups: dict[bool, dict[str, list[int]]] = {True: defaultdict(list), False: defaultdict(list)}
    for index, row in enumerate(rows):
        groups[row["truth"]["fault"]][row["truth"]["wording_id"] or row["id"]].append(index)
    rng, scores = random.Random(0), []
    for _ in range(RESAMPLES):
        sides = []
        for clusters in groups.values():
            drawn = rng.choices(list(clusters.values()), k=len(clusters))
            values = [right[index] for cluster in drawn for index in cluster]
            sides.append(sum(values) / len(values))
        scores.append(sum(sides) / 2)
    scores.sort()
    return scores[int(0.025 * RESAMPLES)], scores[int(0.975 * RESAMPLES) - 1]


def line(name: str, rows: list[dict], right: list[float]) -> str:
    low, high = interval(rows, right)
    by = defaultdict(list)
    for row, value in zip(rows, right, strict=True):
        by[row["truth"]["category"]].append(value)
    shares = ", ".join(f"{key} {sum(v) / len(v):.2f}" for key, v in sorted(by.items()))
    return f"{name}: balanced {balanced(rows, right):.3f} ({low:.2f} to {high:.2f}) | {shares}"


def route(greedy: float, mixed: float) -> str:
    if greedy > TOO_EASY:
        return "F12 is too easy for it: move to F07"
    if mixed >= MIXED_PAGES:
        return "continue to GRPO"
    return "too few pages have both right and wrong replies: warm up with supervised training"


def report(folder: Path, rows: list[dict], out: Callable[[str], None] = print) -> None:
    out("Baselines without a model (page level, no quote needed)")
    out(line("always nothing", rows, [float(not r["truth"]["fault"]) for r in rows]))
    out(line("always found", rows, [float(r["truth"]["fault"]) for r in rows]))
    out(line("F12 rule", rows, [float(rule_fires(r) == r["truth"]["fault"]) for r in rows]))
    by_id = {row["id"]: row for row in rows}
    for path in sorted(folder.glob("*/replies.jsonl")):
        record = json.loads((path.parent / "run.json").read_text("utf-8"))
        if record["prompt_sha256"] != digest():
            raise SystemExit(f"{path.parent.name}: made with a different prompt; not scored")
        replies = defaultdict(dict)
        for reply in read_rows(path):
            replies[reply["sample"]][reply["id"]] = reply
        out(f"\n{path.parent.name}: {record['model']}")
        if any(set(found) != set(by_id) for found in replies.values()):
            out("  not finished; not scored")
            continue
        outcomes = {
            sample: [judge(row, found[row["id"]]["reply"]) for row in rows]
            for sample, found in replies.items()
        }
        right = {
            sample: [float(correct(row, o)) for row, o in zip(rows, results, strict=True)]
            for sample, results in outcomes.items()
        }
        out("  " + line("greedy", rows, right["greedy"]))
        greedy = outcomes["greedy"]
        harmless = [o for row, o in zip(rows, greedy, strict=True) if not row["truth"]["fault"]]
        claimed = sum(o in ("RIGHT_QUOTE", "WRONG_QUOTE") for o in harmless) / len(harmless)
        cut = sum(not found["ended"] for found in replies["greedy"].values())
        counts = {name: greedy.count(name) for name in sorted(set(greedy))}
        out(f"  greedy outcomes {counts}; false claims on harmless {claimed:.2f}; cut off {cut}")
        samples = [values for name, values in right.items() if name != "greedy"]
        if samples:
            share = [sum(column) / len(column) for column in zip(*samples, strict=True)]
            mixed = sum(0 < value < 1 for value in share) / len(share)
            never = sum(value == 0 for value in share) / len(share)
            out("  " + line(f"mean of {len(samples)} samples", rows, share))
            out(f"  pages with right and wrong samples {mixed:.2f}; never right {never:.2f}")
            out(f"  route: {route(balanced(rows, right['greedy']), mixed)}")


def main() -> None:
    report(Path(sys.argv[1]), read_rows(DATA / "validation.jsonl"))


if __name__ == "__main__":
    main()
