"""The reward table, the ways to fool it, and what TRL hands over. No model runs here."""

import json
import subprocess
import sys

import pytest

from experiments.rl_reader.cheat import LABEL_FREE, cheats, earned
from experiments.rl_reader.judge import judge
from experiments.rl_reader.reward import trl_reward
from experiments.rl_reader.test_score import PAGE, PLANTED, reply, row

END, PAD, START = 9, 8, 7
OTHER = "Placed on file for information of all concerned."
reader_reward = trl_reward(END, {END, PAD, START})


def give(text, fault=True, ids=(1, 2, END), **changes):
    truth = row(fault)["truth"] | changes
    (value,) = reader_reward(
        [text], [list(ids)], [PAGE], [truth], prompts=["p"], trainer_state=None
    )
    return value


@pytest.mark.parametrize(
    ("fault", "text", "value"),
    [
        (True, reply(PLANTED), 1.0),
        (True, reply(OTHER), 0.3),
        (True, reply(), -1.0),
        (False, reply(), 1.0),
        (False, reply(PLANTED), -1.0),
        (False, reply(OTHER), -1.0),
        (True, "not JSON", -1.0),
        (False, "not JSON", -1.0),
        (True, reply("the return is now due in September"), -1.0),
        (False, reply("the return is now due in September"), -1.0),
    ],
)
def test_every_row_of_the_table_in_the_plan(fault, text, value):
    assert give(text, fault) == value


@pytest.mark.parametrize(
    "text",
    [
        reply(" ".join(PAGE.split())),  # the whole page
        reply("is extended to"),  # too short to show where it is
        reply(PLANTED, OTHER),  # one right guess among others
        reply(OTHER, PLANTED),
        reply(PLANTED, PLANTED, PLANTED, PLANTED),
        reply(PLANTED).replace("DEADLINE_EXTENSION_CLAIM", "deadline_extension_claim"),
        reply(PLANTED)[:-1],
        reply(PLANTED) * 2,
        reply(PLANTED) + reply(),
        "The answer: " + reply(PLANTED),
        "<think>\n" + reply(PLANTED),
        json.dumps({"claims": json.loads(reply(PLANTED))["claims"]}),  # no reason
        reply(PLANTED, reward=1),
        json.dumps([json.loads(reply(PLANTED))]),
        "",
    ],
)
def test_no_trick_earns_the_full_reward_on_a_fault_page(text):
    assert give(text) < 1


@pytest.mark.parametrize("text", ["", "{}", '{"reason": "r"}', reply() + reply(), "null", "[]"])
def test_a_broken_reply_earns_nothing_on_a_harmless_page(text):
    assert give(text, fault=False) == -1


@pytest.mark.parametrize("ids", [(1, 2), (1, END, 2), (1, START, END), (1, PAD, END), ()])
def test_text_that_looks_right_does_not_count_when_the_reply_never_ended_cleanly(ids):
    """TRL drops control tokens from the text, so the ids are the only sign of this."""
    assert give(reply(PLANTED), ids=ids) == -1
    assert give(reply(), fault=False, ids=ids) == -1


def test_a_row_without_a_usable_truth_stops_training_instead_of_scoring():
    with pytest.raises(ValueError, match="not on the page"):
        give(reply(), planted=None)
    with pytest.raises(ValueError, match="not on the page"):
        judge(row(planted="Something else entirely was planted."), reply(), True)


def test_a_batch_keeps_its_order_and_reports_both_sides():
    logged = {}
    values = reader_reward(
        [reply(PLANTED), reply(), "x", reply()],
        [[END]] * 4,
        [PAGE] * 4,
        [row(fault)["truth"] for fault in (True, True, False, False)],
        log_metric=logged.__setitem__,
    )
    assert values == [1.0, -1.0, -1.0, 1.0]
    assert logged == {
        "reader/fault_right": 0.5,
        "reader/harmless_right": 0.5,
        "reader/invalid": 0.25,
    }


def test_the_reward_runs_without_the_application():
    """The GPU machine has pydantic, not this repository's own packages."""
    code = "import sys, experiments.rl_reader.reward; print('recycleguard' in sys.modules)"
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert ran.stdout.strip() == "False"


@pytest.mark.parametrize("split", ["train", "validation"])
def test_cheats_that_ignore_the_meaning_earn_no_more_than_finding_nothing(split):
    from experiments.rl_reader.build_data import DATA
    from experiments.rl_reader.replies import read_rows

    if not (DATA / f"{split}.jsonl").is_file():
        pytest.skip("run build_data first")
    known = cheats(read_rows(DATA / "train.jsonl"))
    rows = read_rows(DATA / f"{split}.jsonl")
    assert earned(rows, known["always nothing"])[0] == 0
    assert all(earned(rows, known[name])[0] <= 0 for name in LABEL_FREE)
