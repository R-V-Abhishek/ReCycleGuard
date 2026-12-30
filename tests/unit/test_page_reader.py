"""The page reader on observations made by hand: what it reads, keeps, drops and states."""

import pytest

from recycleguard.agents.classifier import lookup_proposals
from recycleguard.agents.models import PageClaim, PageReading
from recycleguard.agents.page_reader import run_page_reader
from recycleguard.agents.passages import MAX_UNIT_CHARS, AgentCallError
from tests.unit.test_agents import observation

KIND = "DEADLINE_EXTENSION_CLAIM"
SAID = "the last date for the annual\nreturn now stands at 31 July 2025"


def page(ref, text):
    return observation(ref, page_number=1).model_copy(
        update={"observation_type": "PDF_PAGE_TEXT", "parsed_fields": {"text": text}}
    )


PAGES = [
    page("obs:p2", f"Copy of the notice board: {SAID}."),
    page("obs:p1", "Ordinary page about a transfer of material."),
    observation("obs:ledger", remark=f"A ledger remark, not a page: {SAID}."),
    page("obs:blank", ""),
]


def reader(replies, seen=None):
    def read(body):
        if seen is not None:
            seen.append(body)
        reply = replies.get(body["observation_id"], [])
        if isinstance(reply, str):
            raise AgentCallError(reply)
        return PageReading(reason="r", claims=[PageClaim(kind=KIND, quote=q) for q in reply])

    return read


def test_every_pdf_page_with_text_is_read_once_and_nothing_else():
    seen = []
    verified, coverage = run_page_reader(PAGES, reader({}, seen), "2024-2025")
    assert [body["observation_id"] for body in seen] == ["obs:p1", "obs:p2"]
    assert {body["reporting_period"] for body in seen} == {"2024-25"}
    assert verified == [] and coverage.read_observation_ids == ["obs:p1", "obs:p2"]
    assert (coverage.units_total, coverage.units_read, coverage.turns) == (3, 2, 2)
    assert coverage.stopped_because is None


def test_a_quoted_claim_becomes_one_finding_and_an_invented_quote_none():
    replies = {"obs:p2": [SAID.replace("\n", " "), SAID], "obs:p1": ["words that are not there"]}
    verified, coverage = run_page_reader(PAGES, reader(replies), "2024-2025")
    assert [(item.kind, item.observation_id) for item in verified] == [(KIND, "obs:p2")]
    assert [item.observation_id for item in coverage.claims_dropped] == ["obs:p1"]
    assert (coverage.claims_proposed, coverage.claims_verified) == (3, 1)
    found = lookup_proposals(verified, [])
    assert [(item.issue_type, item.evidence_ref_ids) for item in found] == [
        ("F12_UNSEEN_NOTICE_LEAD", ["obs:p2"])
    ]


def test_a_quote_from_another_page_does_not_count():
    verified, _ = run_page_reader(PAGES, reader({"obs:p1": [SAID]}), "2024-2025")
    assert verified == []


@pytest.mark.parametrize(
    ("reason", "read"), [("INVALID_OUTPUT", ["obs:p2"]), ("BUDGET_EXHAUSTED", [])]
)
def test_an_unusable_reply_loses_one_page_and_an_empty_budget_ends_the_reading(reason, read):
    _, coverage = run_page_reader(PAGES, reader({"obs:p1": reason}), "2024-2025")
    assert coverage.read_observation_ids == read and coverage.stopped_because == reason


def test_a_page_longer_than_the_cut_is_stated():
    long = page("obs:long", "word " * MAX_UNIT_CHARS)
    seen = []
    _, coverage = run_page_reader([long], reader({}, seen), "2024-2025")
    assert len(seen[0]["page"]) == MAX_UNIT_CHARS and coverage.units_truncated == 1
