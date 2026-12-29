"""What must hold before any model sees the data. Needs data/: run build_data first.

    uv run pytest experiments/rl_reader

Nothing here scores a method on Test A or Test B; those are opened once, at the end.
"""

import hashlib
import json
import math
import re
from collections import Counter
from itertools import combinations

import pytest

from benchmarks.generator.world import PRODUCERS, RECYCLERS
from experiments.rl_reader.build_data import COUNTS, DATA, MANIFEST
from experiments.rl_reader.wording import BANKS, SPLITS, TOO_ALIKE, load, problems, similarity

if not (DATA / "train.jsonl").is_file():
    pytest.skip("run experiments.rl_reader.build_data first", allow_module_level=True)

ROWS = {
    split: [json.loads(line) for line in (DATA / f"{split}.jsonl").read_text("utf-8").splitlines()]
    for split in SPLITS
}
PAIRS = list(combinations(SPLITS, 2))


def squeezed(text):
    return " ".join(text.split())


def test_the_files_are_the_ones_the_manifest_pins():
    pinned = json.loads(MANIFEST.read_text("utf-8"))["splits"]
    for split in SPLITS:
        content = (DATA / f"{split}.jsonl").read_bytes()
        assert hashlib.sha256(content).hexdigest() == pinned[split]["sha256"]


@pytest.mark.parametrize("split", SPLITS)
def test_half_the_pages_carry_the_fault_and_every_wording_is_used_equally(split):
    truths = [row["truth"] for row in ROWS[split]]
    assert sum(truth["fault"] for truth in truths) * 2 == len(truths)
    per_fault, per_near, ordinary = COUNTS[split]
    used = Counter(truth["wording_id"] for truth in truths)
    assert used.pop(None) == ordinary
    assert used == {w.wording_id: per_fault if w.fault else per_near for w in load(split)}


@pytest.mark.parametrize("split", SPLITS)
def test_a_planted_passage_is_on_its_page_once_and_an_ordinary_page_has_none(split):
    everything = [w.text for s in SPLITS for w in load(s)]
    for row in ROWS[split]:
        page, planted = squeezed(row["page"]), row["truth"]["planted"]
        if planted is None:
            assert not any(similarity(text, page) > TOO_ALIKE for text in everything)
        else:
            assert page.count(planted) == 1 and "{" not in planted


@pytest.mark.parametrize(("a", "b"), PAIRS)
def test_no_two_splits_share_a_company_a_template_a_page_or_a_wording(a, b):
    def values(split, *keys):
        found = set()
        for row in ROWS[split]:
            for key in keys:
                value = row["truth"][key]
                found |= set(value) if isinstance(value, list) else {value}
        return found

    assert not values(a, "producer", "recyclers") & values(b, "producer", "recyclers")
    assert not values(a, "template") & values(b, "template")
    assert not {row["page"] for row in ROWS[a]} & {row["page"] for row in ROWS[b]}
    alike = [
        (x.wording_id, y.wording_id)
        for x in load(a)
        for y in load(b)
        if similarity(x.text, y.text) > TOO_ALIKE
    ]
    assert alike == []


def test_no_pilot_company_appears():
    pilot = {party.short_name for party in (*PRODUCERS, *RECYCLERS)}
    for rows in ROWS.values():
        for row in rows:
            assert not pilot & {row["truth"]["producer"], *row["truth"]["recyclers"]}


def test_nothing_outside_truth_gives_the_answer_away():
    for rows in ROWS.values():
        assert all(set(row) == {"id", "reporting_period", "page", "truth"} for row in rows)
        assert all(re.fullmatch(r"page:[0-9a-f]{12}", row["id"]) for row in rows)
    ids = [row["id"] for rows in ROWS.values() for row in rows]
    assert len(set(ids)) == len(ids)


def test_every_label_was_confirmed_by_both_judges_for_the_text_as_it_is():
    checked = json.loads((BANKS / "label_check.json").read_text("utf-8"))
    for split in SPLITS:
        for wording in load(split):
            entry = checked[wording.wording_id]
            assert problems(wording.text, wording.category) == []
            assert entry["agreed"], wording.wording_id
            assert entry["text_sha256"] == hashlib.sha256(wording.text.encode()).hexdigest()


# Words a lazy reader would use. Each must be about as common in harmless passages as in faults.
CUES = {
    "the word extended or extension": r"\bexten(ded|sion)\b",
    "the due date": r"\{old\}",
    "a later date": r"\{new\}",
    "the word order": r"\border\b",
}


@pytest.mark.parametrize("cue", CUES)
@pytest.mark.parametrize("split", [split for split in SPLITS if split != "test_b"])
def test_no_single_cue_gives_the_label_away(split, cue):
    """Test B is left out: it is taken as its author wrote it, so its cues are only reported."""

    def share(fault):
        texts = [w.text for w in load(split) if w.fault is fault]
        return sum(bool(re.search(CUES[cue], text)) for text in texts) / len(texts)

    assert abs(share(True) - share(False)) <= 0.35


def word_accuracy(train, test):
    """Balanced accuracy of naive Bayes over which words are present. Text and label pairs."""
    words = [(set(re.findall(r"[a-z]+", text.lower())), fault) for text, fault in train]
    total = Counter(fault for _, fault in words)
    seen = {
        label: Counter(w for ws, fault in words if fault is label for w in ws) for label in total
    }
    right = Counter()
    for text, fault in test:
        present = set(re.findall(r"[a-z]+", text.lower()))
        score = {
            label: sum(math.log((seen[label][w] + 1) / (total[label] + 2)) for w in present)
            for label in total
        }
        right[fault] += (score[True] > score[False]) is fault
    counts = Counter(fault for _, fault in test)
    return sum(right[label] / counts[label] for label in counts) / len(counts)


def test_the_page_around_the_passage_does_not_reveal_the_label():
    """With the planted passage cut out, a word model must be near chance on validation."""

    def frames(split):
        planted = [row for row in ROWS[split] if row["truth"]["planted"]]
        return [
            (squeezed(row["page"]).replace(row["truth"]["planted"], ""), row["truth"]["fault"])
            for row in planted
        ]

    assert abs(word_accuracy(frames("train"), frames("validation")) - 0.5) < 0.1
