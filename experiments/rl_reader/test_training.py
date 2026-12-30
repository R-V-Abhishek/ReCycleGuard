"""What the supervised baseline learns and how a checkpoint is scored. No model runs here."""

from pathlib import Path

import pytest

from experiments.rl_reader.build_data import DATA
from experiments.rl_reader.judge import correct, judge, measured
from experiments.rl_reader.replies import read_rows
from experiments.rl_reader.score import balanced
from experiments.rl_reader.sft_answers import answer, from_label
from experiments.rl_reader.sft_answers import build as answers
from experiments.rl_reader.test_score import PLANTED, reply, row

OTHER = "Placed on file for information of all concerned."
RUNS = Path(__file__).resolve().parents[2] / "docs/checkpoints/rl1/runs"


@pytest.mark.parametrize("fault", [True, False])
def test_the_label_answers_only_where_the_9b_is_wrong(fault):
    right, wrong = (reply(PLANTED), reply()) if fault else (reply(), reply(PLANTED))
    page = row(fault)
    assert answer(page, {"reply": right, "ended": True}) == (right, "9B")
    assert answer(page, {"reply": wrong, "ended": True}) == (from_label(page), "label")
    assert answer(page, {"reply": right, "ended": False}) == (from_label(page), "label")


def test_a_reply_file_for_other_pages_is_refused():
    with pytest.raises(SystemExit, match="one to one"):
        answers([row(True)], [{"id": "page:other", "reply": reply(), "ended": True}])


def test_the_short_score_agrees_with_the_full_one():
    rows = [row(True), row(True), row(False), row(False)]
    replies = [(reply(PLANTED), True), (reply(OTHER), True), (reply(), True), ("no", True)]
    found = measured(rows, replies)
    right = [float(correct(r, judge(r, *said))) for r, said in zip(rows, replies, strict=True)]
    assert found["balanced"] == balanced(rows, right) == 0.5
    assert (found["faults_found"], found["false_claims"], found["invalid"]) == (0.5, 0.0, 0.25)


@pytest.mark.skipif(not (DATA / "validation.jsonl").is_file(), reason="the pages are not built")
def test_the_short_score_repeats_the_untrained_result_in_the_log():
    rows = read_rows(DATA / "validation.jsonl")
    said = {
        line["id"]: (line["reply"], line["ended"])
        for line in read_rows(RUNS / "stage3/qwen3.5-2b/replies.jsonl")
        if line["sample"] == "greedy"
    }
    found = measured(rows, [said[r["id"]] for r in rows])
    assert (found["balanced"], found["faults_found"]) == (0.815, 0.85)
