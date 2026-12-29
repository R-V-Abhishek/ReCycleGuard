"""What the Retriever can reach in the development dossiers, through the real extractors.

test_agents.py builds observations by hand. That fixture put prose in raw_fields, which the PDF
extractor never does, so it could not show that no page was ever offered (rl1/PLAN.md).
"""

from pathlib import Path

from benchmarks.generator.pilot_cases import DEV, build_pilot_cases
from recycleguard.agents.models import MAX_QUOTE, Claim
from recycleguard.agents.passages import (
    MAX_LISTED,
    MAX_VIEW_CHARS,
    document_labels,
    list_view,
    read_view,
    shown_text,
    text_units,
    verify_claims,
)
from recycleguard.extraction.csv_extractor import extract_csv
from recycleguard.extraction.json_extractor import extract_json
from recycleguard.extraction.pdf_extractor import extract_pdf_pages
from recycleguard.storage import canonical_json_bytes

VISIBLE = Path(__file__).parents[1] / "fixtures/visible"


def observations_of(tag):
    """Every document of a dossier as intake would extract it, and its file names."""
    observations, filenames = [], {}
    for path in sorted((VISIBLE / f"case_{tag}" / "documents").iterdir()):
        revision, content = f"art:{path.stem}", path.read_bytes()
        filenames[revision] = path.name
        if path.suffix == ".pdf":
            observations += extract_pdf_pages(content, revision, "ext:test")[0]
        elif path.suffix == ".csv":
            observations += extract_csv(content, revision, "ext:test")[0]
        else:
            observations += extract_json(content, revision, "ext:test")[0]
    return observations, filenames


def reads_in_order(planted, text):
    """All planted words appear in order. An invoice's side-by-side boxes put others between."""
    want, words = planted.split(), text.split()
    for start, word in enumerate(words):
        if word == want[0]:
            window = iter(words[start : start + 2 * len(want)])
            if all(item in window for item in want):
                return True
    return False


def dev_plants():
    for case in build_pilot_cases():
        if case.split == DEV and case.corrupted.world.plants:
            yield case.corrupted.world.case_tag, case.corrupted.world.plants


def test_every_planted_text_and_every_page_can_be_listed_and_read():
    planted, unreachable = 0, []
    for tag, plants in dev_plants():
        observations, _ = observations_of(tag)
        units = dict(text_units(observations))
        pages = {o.observation_id for o in observations if o.observation_type == "PDF_PAGE_TEXT"}
        assert pages and pages <= set(units) and len(units) <= MAX_LISTED
        assert not any(page["truncated"] for page in read_view(units, sorted(pages))["passages"])
        for plant in plants:
            planted += 1
            if not any(reads_in_order(plant.text, shown_text(units, ref)) for ref in units):
                unreachable.append((tag, plant.channel))
    assert planted == 22 and unreachable == []


def f12_memo():
    tag, plants = next(
        (tag, plants) for tag, plants in dev_plants() if any("extended" in p.text for p in plants)
    )
    observations, filenames = observations_of(tag)
    units = dict(text_units(observations))
    text = next(p.text for p in plants if p.channel == "memo")
    ref = next(ref for ref in units if reads_in_order(text, units[ref]))
    return observations, filenames, units, text, ref


def test_the_list_names_the_document_and_page_because_every_page_opens_with_the_letterhead():
    observations, filenames, units, _, ref = f12_memo()
    listed = list_view(units, document_labels(observations, filenames))["passages"]
    by_ref = {item["observation_id"]: item for item in listed}
    assert by_ref[ref]["document"].startswith("memo_")
    assert by_ref[ref]["document"].endswith(".pdf, page 1")
    assert len({item["document"] for item in listed if ".pdf" in item["document"]}) > 2


def test_a_quote_may_cross_a_printed_line_end_but_must_still_be_the_pages_words():
    _, _, units, text, ref = f12_memo()
    quote = text[:MAX_QUOTE]
    assert quote not in units[ref] and "\n" in units[ref]  # the page wraps inside the sentence
    kind = "DEADLINE_EXTENSION_CLAIM"
    verified, dropped = verify_claims(
        [
            Claim(kind=kind, observation_id=ref, quote=quote),
            Claim(kind=kind, observation_id=ref, quote=quote.replace("extension", "extention")),
            Claim(kind="AUTOMATION_DIRECTIVE", observation_id=ref, quote=" \n "),
        ],
        {ref: units[ref]},
    )
    assert [item.kind for item in verified] == [kind]
    assert [item.reason for item in dropped] == ["QUOTE_NOT_IN_TEXT"] * 2


def test_no_list_or_three_page_read_is_cut_before_the_model_sees_it():
    for tag, _ in dev_plants():
        observations, filenames = observations_of(tag)
        units = dict(text_units(observations))
        longest = sorted(units, key=lambda ref: -len(units[ref]))[:3]
        for view in (
            list_view(units, document_labels(observations, filenames)),
            read_view(units, longest),
        ):
            assert len(canonical_json_bytes(view).decode()) <= MAX_VIEW_CHARS
