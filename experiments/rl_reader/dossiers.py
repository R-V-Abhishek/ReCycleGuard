"""Whole dossiers for the pipeline: one per validation wording, plus ordinary ones.

    uv run python -m experiments.rl_reader.dossiers           # build them; write dossiers.json
    uv run python -m experiments.rl_reader.dossiers --check   # rebuild the files and compare

Stage 3 gave a model one page. Here the application gets the whole dossier and has to find the
page itself. The wordings are the validation ones, so this tests the pipeline, not new language.
dossiers.json is committed: it pins every case and holds the truth that only the scorer reads.
"""

import hashlib
import json
import random
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

from benchmarks.generator.invariants import WorldInvariantError
from benchmarks.generator.render import render_case
from benchmarks.generator.world import Plant
from experiments.rl_reader.build_data import (
    DATA,
    DATASET,
    SEEDS_PER_PAGE,
    _filled,
    _squeezed,
    _world,
)
from experiments.rl_reader.wording import Wording, load
from recycleguard.extraction.pdf_extractor import extract_pdf_pages

LISTED = Path(__file__).parent / "dossiers.json"
VISIBLE = DATA / "dossiers"
ORDINARY = 10


def _holding(folder: Path, planted: str) -> list[tuple[str, int]]:
    """(file name, page) of every page that shows the whole passage."""
    found = []
    for path in sorted((folder / "documents").glob("*.pdf")):
        for item in extract_pdf_pages(path.read_bytes(), "art:rl1", "ext:rl1")[0]:
            if planted in _squeezed(item.parsed_fields["text"]):
                found.append((path.name, item.locator.page_index_1based))
    return found


def build(job: tuple[int, Wording | None]) -> tuple[str, dict]:
    """Render one dossier. Tried again when a page break splits the passage."""
    number, wording = job
    for attempt in range(SEEDS_PER_PAGE):
        seed = f"{DATASET}|dossier|{number}|{attempt}"
        rng = random.Random(seed)
        world, _ = _world("validation", seed, rng)
        planted = None if wording is None else _filled(wording, rng)
        if planted:
            world = replace(world, plants=(Plant(wording.channel, None, planted),))
        try:
            folder = render_case(world, VISIBLE).case_dir
        except WorldInvariantError as error:
            if not str(error).startswith("REFS_UNIQUE"):
                raise
            continue
        where = _holding(folder, planted) if planted else []
        if planted and len(where) != 1:
            shutil.rmtree(folder)
            continue
        manifest = (folder / "case_manifest.json").read_bytes()
        return folder.name, {
            "sha256": hashlib.sha256(manifest).hexdigest(),
            "fault": wording is not None and wording.fault,
            "category": "ORDINARY" if wording is None else wording.category,
            "wording_id": None if wording is None else wording.wording_id,
            "document": where[0][0] if where else None,
            "page": where[0][1] if where else None,
        }
    raise RuntimeError(f"no usable dossier for {job}")


def content() -> dict:
    jobs = list(enumerate([*load("validation"), *([None] * ORDINARY)]))
    with ProcessPoolExecutor() as pool:
        built = dict(pool.map(build, jobs))
    if len(built) != len(jobs):
        raise RuntimeError("two dossiers came out with the same id")
    return {
        "visible_root": VISIBLE.relative_to(LISTED.parents[2]).as_posix(),
        "build": "uv run python -m experiments.rl_reader.dossiers --check",
        "cases": {case: row.pop("sha256") for case, row in sorted(built.items())},
        "truth": {case: row for case, row in sorted(built.items())},
    }


def main() -> None:
    if VISIBLE.exists():
        shutil.rmtree(VISIBLE)  # only this script writes here
    found = content()
    if "--check" in sys.argv:
        if found != json.loads(LISTED.read_text("utf-8")):
            raise SystemExit("the rebuilt dossiers differ from dossiers.json")
        print(f"{len(found['cases'])} rebuilt dossiers match dossiers.json")
        return
    LISTED.write_text(json.dumps(found, indent=1) + "\n", "utf-8")
    print(f"wrote {len(found['cases'])} dossiers")


if __name__ == "__main__":
    main()
