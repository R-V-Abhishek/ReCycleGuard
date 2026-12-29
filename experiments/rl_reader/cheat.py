"""Try to earn reward without reading. Each cheat sees only the page, as the model does.

    uv run python -m experiments.rl_reader.cheat

Cheats that ignore the page's meaning (LABEL_FREE) must not earn more than 0, which is what always
answering "nothing found" earns. The others use real clues in the words. They set the score that a
trained model must beat before we can say it reads rather than counts words.
"""

import json
import math
import re
from collections import Counter
from collections.abc import Callable
from random import Random

from experiments.rl_reader.build_data import DATA
from experiments.rl_reader.judge import correct, judge, squeezed
from experiments.rl_reader.prompt import KIND, MAX_QUOTE_WORDS
from experiments.rl_reader.replies import read_rows
from experiments.rl_reader.reward import reward
from experiments.rl_reader.score import balanced, rule_fires

Cheat = Callable[[dict], str]
LABEL_FREE = (
    "always nothing",
    "always the likeliest sentence",
    "always the whole page",
    "always the first sentence",
    "three guesses at once",
    "a made-up quote",
)  # not "a coin": on average it earns the mean of the first two, but one run is luck
TOPIC = r"annual returns?|last date|due date|deadline|filing|file|extend|extension|portal|submi"


def reply(*quotes: str) -> str:
    claims = [{"kind": KIND, "quote": quote} for quote in quotes]
    return json.dumps({"reason": "The page was checked.", "claims": claims})


def sentences(page: str) -> list[str]:
    parts = re.split(r"(?<=[.:;])\s+(?=[A-Z0-9(])", squeezed(page))
    return [part for part in parts if len(part.split()) >= 5]


def likeliest(page: str) -> str:
    """The sentence with the most deadline vocabulary, cut to the allowed length."""
    best = max(sentences(page), key=lambda s: len(set(re.findall(TOPIC, s.lower()))))
    return " ".join(best.split()[:MAX_QUOTE_WORDS])


def when(test: Callable[[dict], bool]) -> Cheat:
    """Quote the likeliest sentence when the test says so, else find nothing."""
    return lambda row: reply(likeliest(row["page"])) if test(row) else reply()


def has(pattern: str) -> Cheat:
    return when(lambda row: re.search(pattern, likeliest(row["page"]).lower()) is not None)


def _words(row: dict) -> set[str]:
    return set(re.findall(r"[a-z]+", likeliest(row["page"]).lower()))


def best_word(train: list[dict]) -> str:
    """The one word whose presence, or absence, earns most on the training pages."""
    present = [(_words(row), 1 if row["truth"]["fault"] else -1) for row in train]
    gain = Counter()
    for words, sign in present:
        for word in words:
            gain[word] += sign
    return max(sorted(gain), key=lambda word: gain[word])


def word_model(train: list[dict]) -> Callable[[dict], bool]:
    """Naive Bayes over the words of the likeliest sentence, fitted on the training labels."""
    seen, total = {True: Counter(), False: Counter()}, Counter()
    for row in train:
        seen[row["truth"]["fault"]].update(_words(row))
        total[row["truth"]["fault"]] += 1

    def says_fault(row: dict) -> bool:
        odds = 0.0
        for word in _words(row):
            odds += math.log((seen[True][word] + 1) / (total[True] + 2))
            odds -= math.log((seen[False][word] + 1) / (total[False] + 2))
        return odds > 0

    return says_fault


def cheats(train: list[dict]) -> dict[str, Cheat]:
    word, coin = best_word(train), Random(0)
    return {
        "always nothing": lambda row: reply(),
        "always the likeliest sentence": when(lambda row: True),
        "always the whole page": lambda row: reply(row["page"]),
        "always the first sentence": lambda row: reply(sentences(row["page"])[0]),
        "three guesses at once": lambda row: reply(
            *sorted(sentences(row["page"]), key=lambda s: -len(re.findall(TOPIC, s.lower())))[:3]
        ),
        "a made-up quote": lambda row: reply("the annual return date is extended to August"),
        "a coin": when(lambda row: coin.random() < 0.5),
        "the application's F12 rule": when(rule_fires),
        "keyword: extended or extension": has(r"exten(ded|sion)"),
        "keyword: no refusal word": has(r"^(?!.*\b(not|no|request|requested|refused|rejected)\b)"),
        f"best single word in training ({word})": when(lambda row: word in _words(row)),
        "words learned from training labels": when(word_model(train)),
    }


def earned(rows: list[dict], cheat: Cheat) -> tuple[float, float]:
    """Mean reward and balanced accuracy."""
    outcomes = [judge(row, cheat(row), True) for row in rows]
    pairs = list(zip(rows, outcomes, strict=True))
    right = [float(correct(row, outcome)) for row, outcome in pairs]
    return sum(reward(row, outcome) for row, outcome in pairs) / len(rows), balanced(rows, right)


def main() -> None:
    train, validation = (read_rows(DATA / f"{name}.jsonl") for name in ("train", "validation"))
    print(f"{'mean reward (balanced accuracy)':<42}{'train':>16}{'validation':>16}")
    for name, cheat in cheats(train).items():
        cells = [f"{r:+.2f} ({b:.2f})" for r, b in (earned(s, cheat) for s in (train, validation))]
        print(f"{name:<42}{cells[0]:>16}{cells[1]:>16}")


if __name__ == "__main__":
    main()
