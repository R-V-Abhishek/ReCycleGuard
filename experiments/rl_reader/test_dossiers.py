"""The 50 dossiers, the scorer that reads them, and the trial runner's guard on them."""

import importlib.util
import json
from collections import Counter
from pathlib import Path

import pytest

from experiments.rl_reader import dossiers
from experiments.rl_reader.score_dossiers import judged, summary
from experiments.rl_reader.wording import load

ROOT = Path(__file__).resolve().parents[2]
LISTED = json.loads(dossiers.LISTED.read_text("utf-8"))
PROTOCOLS = ROOT / "docs/checkpoints/rl1/protocols"


def test_each_validation_wording_has_one_dossier_and_no_test_wording_is_used():
    used = Counter(row["wording_id"] for row in LISTED["truth"].values())
    assert used.pop(None) == dossiers.ORDINARY
    assert used == Counter(wording.wording_id for wording in load("validation"))
    assert sum(row["fault"] for row in LISTED["truth"].values()) == 20
    assert set(LISTED["cases"]) == set(LISTED["truth"])


def test_a_planted_dossier_names_the_one_page_that_shows_the_passage():
    for row in LISTED["truth"].values():
        planted = row["wording_id"] is not None
        assert planted == bool(row["document"]) == bool(row["page"])


@pytest.mark.parametrize("path", sorted(PROTOCOLS.glob("dossiers-*.json")), ids=lambda p: p.stem)
def test_the_protocols_run_exactly_the_listed_dossiers(path):
    protocol = json.loads(path.read_text("utf-8"))
    assert protocol["case_ids"] == sorted(LISTED["cases"])
    assert (ROOT / protocol["dossiers"]).samefile(dossiers.LISTED)


FAULT = {"category": "FAULT", "fault": True, "document": "memo_a.pdf", "page": 1}
NEAR = {"category": "REFUSED", "fault": False, "document": "memo_a.pdf", "page": 1}


def line(*cited, read=("memo_a.pdf, page 1",)):
    return {"f12": [{"from_model": True, "cited": list(cited)}] if cited else [], "read": read}


@pytest.mark.parametrize(
    ("truth", "found", "right"),
    [
        (FAULT, line("memo_a.pdf, page 1"), True),
        (FAULT, line("memo_a.pdf, page 2"), False),  # an F12 finding for the wrong reason
        (FAULT, line("memo_a.pdf, page 2", "memo_a.pdf, page 1"), True),
        (FAULT, line(), False),
        (NEAR, line(), True),
        (NEAR, line("memo_a.pdf, page 1"), False),
    ],
)
def test_a_dossier_counts_only_with_the_right_page(truth, found, right):
    assert judged(found, truth, lambda item: True)["right"] is right


def test_the_summary_counts_both_sides():
    rows = [
        judged(line("memo_a.pdf, page 1"), FAULT, lambda item: True),
        judged(line("memo_a.pdf, page 2", read=()), FAULT, lambda item: True),
        judged(line("memo_a.pdf, page 1"), NEAR, lambda item: True),
        judged(line("memo_a.pdf, page 1"), NEAR, lambda item: not item["from_model"]),
    ]
    found = summary(rows)
    assert (found["found"], found["fault"], found["flagged_elsewhere"]) == (1, 2, 1)
    assert (found["false"], found["harmless"], found["opened"]) == (1, 2, "1 of 2")


@pytest.fixture
def run_trials(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("run_trials", ROOT / "scripts/run_trials.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_trial_runner_takes_only_dossiers_whose_files_match_the_list(run_trials, tmp_path):
    base = {"visible_root": str(tmp_path / "v"), "build": "build them", "cases": {"case_x": "0"}}
    listed = tmp_path / "listed.json"
    listed.write_text(json.dumps(base))
    with pytest.raises(SystemExit, match="not built: build them"):
        run_trials.declared_dossiers(listed)
    (tmp_path / "v/case_x").mkdir(parents=True)
    (tmp_path / "v/case_x/case_manifest.json").write_text("{}")
    with pytest.raises(SystemExit, match="differs"):
        run_trials.declared_dossiers(listed)
    good = "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"  # of "{}"
    listed.write_text(json.dumps(base | {"cases": {"case_x": good}}))
    root, cases = run_trials.declared_dossiers(listed)
    assert root == (tmp_path / "v").resolve() and cases == {"case_x"}
    held_out = sorted(run_trials.held_out_case_ids())[0]
    (tmp_path / "v" / held_out).mkdir()
    (tmp_path / "v" / held_out / "case_manifest.json").write_text("{}")
    listed.write_text(json.dumps(base | {"cases": {held_out: good}}))
    with pytest.raises(SystemExit, match="held-out"):
        run_trials.declared_dossiers(listed)
