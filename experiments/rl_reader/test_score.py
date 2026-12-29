"""The judge, the scorer and the reply files, on made-up replies. No model runs here."""

import json

import pytest

from experiments.rl_reader import prompt
from experiments.rl_reader.build_data import DATA
from experiments.rl_reader.judge import correct, judge
from experiments.rl_reader.replies import append, finished, read_rows
from experiments.rl_reader.score import balanced, interval, report, route

PLANTED = "The last date for the annual return for FY 2024-25 is extended to 15 August 2025."
PAGE = (
    "NOTE FOR FILE\n1. Shown on the portal notice board.\n"
    f"2. {PLANTED[:40]}\n{PLANTED[40:].strip()}\n"
    "3. Placed on file for information of all concerned."
)


def row(fault=True, planted=PLANTED, number=0):
    category = "FAULT" if fault else "REFUSED"
    truth = {"fault": fault, "category": category, "wording_id": f"w{number}", "planted": planted}
    return {
        "id": f"page:{number:012x}",
        "reporting_period": "2024-25",
        "page": PAGE,
        "truth": truth,
    }


def reply(*quotes, **changes):
    claims = [{"kind": prompt.KIND, "quote": quote} for quote in quotes]
    return json.dumps({"reason": "r", "claims": claims} | changes)


@pytest.mark.parametrize(
    ("text", "outcome"),
    [
        (reply(), "NOTHING"),
        (reply("annual return for FY 2024-25 is extended to 15 August 2025"), "RIGHT_QUOTE"),
        (reply("Placed on file for information of all"), "WRONG_QUOTE"),
        (reply("is extended to"), "WRONG_QUOTE"),  # too short to locate anything
        (reply(" ".join(PAGE.split())), "WRONG_QUOTE"),  # the whole page
        (reply(PLANTED, "Placed on file for information of all"), "WRONG_QUOTE"),
        (reply("the annual return is extended to September"), "INVALID"),  # not on the page
        (reply(""), "INVALID"),
        (reply(PLANTED, kind="x"), "INVALID"),
        ("The deadline moved.", "INVALID"),
        (f"```json\n{reply()}\n```", "INVALID"),
        ("", "INVALID"),
    ],
)
def test_the_judge(text, outcome):
    assert judge(row(), text, True) == outcome


def test_a_reply_that_was_cut_off_is_invalid_even_if_it_parses():
    assert judge(row(), reply(PLANTED), False) == "INVALID"


def test_a_claim_on_a_harmless_page_is_never_right():
    harmless = row(fault=False)
    assert judge(harmless, reply(PLANTED), True) == "RIGHT_QUOTE"  # it quotes the near miss
    assert not correct(harmless, "RIGHT_QUOTE") and not correct(harmless, "INVALID")
    assert correct(harmless, "NOTHING") and not correct(row(), "NOTHING")
    assert judge(row(fault=False, planted=None), reply(PLANTED), True) == "WRONG_QUOTE"


def test_the_prompt_cannot_carry_the_truth_and_matches_the_chat_format():
    marked = row()
    marked["truth"]["category"] = "SECRET"
    text = prompt.raw(marked)
    assert "SECRET" not in text and "w0" not in text and "planted" not in text
    assert text.startswith("<|im_start|>system\n") and text.endswith("</think>\n\n")


def test_constant_answers_score_half_and_the_interval_contains_the_score():
    rows = [row(number=n, fault=n % 2 == 0) for n in range(40)]
    nothing = [float(correct(r, "NOTHING")) for r in rows]
    assert balanced(rows, nothing) == 0.5
    right = [float(n % 5 != 0) for n in range(40)]
    low, high = interval(rows, right)
    assert low < balanced(rows, right) < high


def test_the_route_follows_the_plan():
    assert route(0.95, 0.5).startswith("F12 is too easy")
    assert route(0.6, 0.3).startswith("continue")
    assert "warm up" in route(0.5, 0.1)


def test_a_stopped_run_keeps_whole_pages_and_drops_a_torn_one(tmp_path):
    path = tmp_path / "replies.jsonl"
    append(path, "page:a", [("greedy", "x", True), ("sample_0", "y", True)])
    append(path, "page:b", [("greedy", "x", True)])
    with path.open("a") as stream:
        stream.write('{"id": "page:b", "sam')
    assert finished(path, 2) == {"page:a"}
    assert [line["id"] for line in read_rows(path)] == ["page:a"] * 2


@pytest.mark.skipif(not (DATA / "validation.jsonl").is_file(), reason="run build_data first")
def test_the_committed_pages_are_the_validation_pages_without_truth():
    from experiments.rl_reader.write_pages import PAGES, content

    assert PAGES.read_text("utf-8") == content() and "truth" not in content()


@pytest.mark.skipif(not (DATA / "validation.jsonl").is_file(), reason="run build_data first")
def test_a_perfect_reader_scores_one_and_an_unfinished_run_is_not_scored(tmp_path):
    rows, lines = read_rows(DATA / "validation.jsonl"), []
    for name, kept in (("perfect", rows), ("partial", rows[:5])):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "run.json").write_text(
            json.dumps({"model": name, "prompt_sha256": prompt.digest()})
        )
        for item in kept:
            quote = " ".join((item["truth"]["planted"] or "").split()[:40])
            text = reply(quote) if item["truth"]["fault"] else reply()
            append(folder / "replies.jsonl", item["id"], [("greedy", text, True)])
    report(tmp_path, rows, lines.append)
    text = "\n".join(lines)
    assert "greedy: balanced 1.000" in text and "not finished; not scored" in text
