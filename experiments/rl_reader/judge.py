"""What one reply did. The reward and the final score share this, so it must be hard to fool.

Needs only pydantic: it runs on the GPU machine during training and on the laptop for scoring.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from experiments.rl_reader.prompt import MAX_QUOTE_WORDS, MIN_QUOTE_WORDS

Outcome = Literal["INVALID", "NOTHING", "RIGHT_QUOTE", "WRONG_QUOTE"]


class _Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["DEADLINE_EXTENSION_CLAIM"]
    quote: str


class _Reply(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reason: str
    claims: list[_Claim] = Field(max_length=3)


def squeezed(text: str) -> str:
    return " ".join(text.split())


def judge(row: dict, reply: str, ended: bool) -> Outcome:
    """What a reply did, without saying whether that was right for the page.

    `ended` is whether the model stopped by itself. One that did not has not given a reply, even
    when the text so far would parse.
    """
    page, planted = squeezed(row["page"]), row["truth"]["planted"]
    if row["truth"]["fault"] and not planted or planted and planted not in page:
        raise ValueError(f"{row.get('id')}: the planted passage is not on the page")
    if not ended:
        return "INVALID"
    try:
        claims = _Reply.model_validate_json(reply.strip()).claims
    except ValidationError:
        return "INVALID"
    if not claims:
        return "NOTHING"
    first = page.find(planted) if planted else -1
    good = True
    for claim in claims:
        quote = squeezed(claim.quote)
        at = page.find(quote)
        if not quote or at < 0:
            return "INVALID"  # the pipeline drops such a claim: the words are not on the page
        inside = min(at + len(quote), first + len(planted)) - max(at, first) if planted else 0
        words = MIN_QUOTE_WORDS <= len(quote.split()) <= MAX_QUOTE_WORDS
        good = good and words and inside * 2 > len(quote)
    return "RIGHT_QUOTE" if good else "WRONG_QUOTE"


def correct(row: dict, outcome: Outcome) -> bool:
    return outcome == ("RIGHT_QUOTE" if row["truth"]["fault"] else "NOTHING")


def measured(rows: list[dict], replies: list[tuple[str, bool]]) -> dict:
    """The short score of one checkpoint. `replies` holds (text, ended), one per row."""
    results = [judge(row, *reply) for row, reply in zip(rows, replies, strict=True)]
    sides: dict[bool, list] = {True: [], False: []}
    for row, outcome in zip(rows, results, strict=True):
        sides[row["truth"]["fault"]].append((correct(row, outcome), outcome))
    found, clean = (
        sum(right for right, _ in sides[side]) / len(sides[side]) for side in (True, False)
    )
    claims = sum(outcome in ("RIGHT_QUOTE", "WRONG_QUOTE") for _, outcome in sides[False])
    return {
        "balanced": round((found + clean) / 2, 4),
        "faults_found": round(found, 4),
        "false_claims": round(claims / len(sides[False]), 4),
        "invalid": round(results.count("INVALID") / len(results), 4),
    }
