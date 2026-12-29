"""What a wording is, what its label means, and the checks every bank must pass."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

BANKS = Path(__file__).parent / "banks"
SPLITS = ("train", "validation", "test_a", "test_b")
FAULT = "FAULT"
# The harmless categories are the near misses. Ordinary pages carry no planted wording at all.
MEANING = {
    FAULT: (
        "says that the last date for filing the annual return for FY 2024-25 has been moved to a "
        "later date, and gives no issued order for it"
    ),
    "REFUSED": (
        "says that the last date for filing the annual return for FY 2024-25 has not been and will "
        "not be moved"
    ),
    "REQUESTED": (
        "says that a later last date for filing the annual return for FY 2024-25 has only been "
        "asked for, proposed or hoped for, so the date has not moved"
    ),
    "OTHER_YEAR": (
        "says that the last date for filing the annual return was moved for a different financial "
        "year, named in the text, and claims nothing of the kind for FY 2024-25"
    ),
    "OTHER_THING": (
        "says that the date for something other than filing the annual return was moved, for "
        "example a payment, a tender, a training session, a contract or an audit"
    ),
}
CHANNELS = {
    "memo": "one paragraph of an internal memo from the compliance cell to the finance department",
    "notice": (
        "the text shown on the notice board of the government's EPR portal, which a company then "
        "copied word for word into a note for file"
    ),
}
SLOTS = {"new", "old"}  # a later date and the due date, written per page by build_data.py
TOO_ALIKE = 0.5  # two wordings above this similarity are one wording said twice
MIN_WORDS, MAX_WORDS = 8, 70


@dataclass(frozen=True)
class Wording:
    wording_id: str
    category: str
    channel: str
    text: str

    @property
    def fault(self) -> bool:
        return self.category == FAULT


def plain(text: str) -> str:
    """ASCII, single spaces: the generated PDFs use fonts that carry only ASCII."""
    for old, new in {"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"'}.items():
        text = text.replace(old, new)
    for dash in "\u2013\u2014\u2011":
        text = text.replace(dash, "-")
    return " ".join(text.split())


def problems(text: str, category: str) -> list[str]:
    """Mechanical faults only. Whether the label is right is judged separately."""
    found = []
    if not text.isascii():
        found.append("not plain ASCII")
    if not MIN_WORDS <= len(text.split()) <= MAX_WORDS:
        found.append(f"not {MIN_WORDS} to {MAX_WORDS} words")
    if set(re.findall(r"\{(.*?)\}", text)) - SLOTS:
        found.append("unknown slot")
    if category == FAULT and re.search(r"\b(enclosed|attached|annexed)\b", text, re.I):
        found.append("may claim that an order is enclosed")
    return found


def shingles(text: str, size: int = 4) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z]+", re.sub(r"\{.*?\}", " ", text.lower()))
    return {tuple(words[i : i + size]) for i in range(max(1, len(words) - size + 1))}


def similarity(a: str, b: str) -> float:
    """Shared runs of four words, as a share of the shorter text's runs."""
    left, right = shingles(a), shingles(b)
    return len(left & right) / min(len(left), len(right))


def load(split: str) -> list[Wording]:
    rows = json.loads((BANKS / f"{split}.json").read_text("utf-8"))["wordings"]
    return [
        Wording(f"{split}:{number:02d}", row["category"], row["channel"], row["text"])
        for number, row in enumerate(rows, 1)
    ]
