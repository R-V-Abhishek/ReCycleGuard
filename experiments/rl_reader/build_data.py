"""Build the page data: worlds from the existing generator, planted wordings from the banks.

    uv run python -m experiments.rl_reader.build_data           # write data/ and manifest.json
    uv run python -m experiments.rl_reader.build_data --check   # rebuild and compare digests

Each row of data/<split>.jsonl is one page as the PDF extractor reads it, plus a `truth` object
that only the reward and the scorer may use. data/ is not committed; the manifest pins it.
"""

import hashlib
import json
import random
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from datetime import date, timedelta
from importlib.metadata import version
from pathlib import Path

from benchmarks.generator.invariants import WorldInvariantError, check_world
from benchmarks.generator.pilot_cases import SHAPES, _shape_args, all_specs
from benchmarks.generator.render import _Case
from benchmarks.generator.s05_cases import Draft
from benchmarks.generator.s06_cases import _finish
from benchmarks.generator.world import S06_FRAGMENTS, Plant, World, opaque
from experiments.rl_reader.parties import PARTIES
from experiments.rl_reader.wording import BANKS, SPLITS, Wording, load
from recycleguard.extraction.pdf_extractor import extract_pdf_pages

HERE = Path(__file__).parent
DATA, MANIFEST = HERE / "data", HERE / "manifest.json"
DATASET = "rl1-reader-0.1"
PERIOD, DUE = "2024-25", date(2025, 6, 30)
# Pages per fault wording, pages per near miss, ordinary pages. Half the pages carry the fault.
COUNTS = {"train": (8, 6, 120)} | {split: (5, 4, 20) for split in SPLITS[1:]}
ORDINARY = ("memo", "annexure", "notice", "invoice")
DATE_FORMATS = ("{d:02d}.{m:02d}.{y}", "{d:02d}-{m:02d}-{y}", "{d} {name} {y}", "{name} {d}, {y}")
SEEDS_PER_PAGE = 20


@dataclass(frozen=True)
class Job:
    split: str
    number: int
    wording: Wording | None  # None: an ordinary page
    kind: str  # the document to take the page from


def _templates() -> dict[str, list[tuple[str, tuple]]]:
    """Dossier shapes per split. No two splits share one, and none is a pilot shape."""
    metals = ("CU", "AL", "FE")
    shapes = [
        ("tranches", (metal, n, band, channel))
        for metal in metals
        for n in (1, 2, 3)
        for band in ("small", "mid", "large")
        for channel in ("ledger", "portal")
    ]
    shapes += [("two_years", (metal, band)) for metal in metals for band in ("small", "mid")]
    shapes += [("two_metals", (a, b)) for a in metals for b in metals if a != b]
    shapes += [("gold", (metal, band)) for metal in metals for band in ("small", "mid")]
    pilot = {(spec.shape, tuple(spec.params)) for spec in all_specs()}
    free = [shape for shape in shapes if shape not in pilot]
    random.Random("rl1-templates").shuffle(free)
    sixth = len(free) // 6
    cuts = {split: free[i * sixth : (i + 1) * sixth] for i, split in enumerate(SPLITS[1:])}
    return {"train": free[3 * sixth :]} | cuts


TEMPLATES = _templates()


def _written(day: date, form: str) -> str:
    return form.format(d=day.day, m=day.month, y=day.year, name=day.strftime("%B"))


def _filled(wording: Wording, rng: random.Random) -> str:
    form = rng.choice(DATE_FORMATS)
    later = DUE + timedelta(days=rng.randint(10, 180))
    return wording.text.format(new=_written(later, form), old=_written(DUE, form))


def _world(split: str, seed: str, rng: random.Random) -> tuple[World, str]:
    shape, params = rng.choice(TEMPLATES[split])
    key = f"{shape}." + ".".join(map(str, params))
    draft = Draft(
        key,
        seed,
        "tl:rl1",
        rng.choice(PARTIES[split]["PRODUCER"]),
        rng.sample(PARTIES[split]["RECYCLER"], 2),
        dataset_version=DATASET,
        forbid=S06_FRAGMENTS,
    )
    buckets = SHAPES[shape](draft, *_shape_args(shape, params))
    return _finish(draft, *buckets), key


def _pages(world: World, kind: str) -> list[str]:
    """The text of each page of one document, through the extractor the application uses."""
    check_world(world)
    with tempfile.TemporaryDirectory() as folder:
        case = _Case(world, Path(folder))
        (case.case_dir / "documents").mkdir(parents=True)
        case.files = {}
        case.ledger()  # the memo prints its rows
        {"notice": case.notice_pdf, "invoice": case.invoice_pdfs}.get(kind, case.memo_pdf)()
        name = sorted(name for name in case.files if name.endswith(".pdf"))[0]
        observations = extract_pdf_pages(case.files[name], "art:rl1", "ext:rl1")[0]
    return [observation.parsed_fields["text"] for observation in observations]


def _squeezed(text: str) -> str:
    return " ".join(text.split())


def build(job: Job) -> dict:
    """One page. A planted passage that a page break splits is tried again on another world."""
    for attempt in range(SEEDS_PER_PAGE):
        seed = f"{DATASET}|{job.split}|{job.number}|{attempt}"
        rng = random.Random(seed)
        world, template = _world(job.split, seed, rng)
        planted = None if job.wording is None else _filled(job.wording, rng)
        if planted:
            world = replace(world, plants=(Plant(job.kind, None, planted),))
        try:
            pages = _pages(world, job.kind)
        except WorldInvariantError as error:
            if not str(error).startswith("REFS_UNIQUE"):
                raise
            continue  # two random references came out the same; draw another world
        if planted:
            holding = [page for page in pages if _squeezed(page).count(planted) == 1]
        else:
            holding = [rng.choice(pages[1:])] if job.kind == "annexure" else pages[:1]
        if holding:
            return {
                "id": "page:" + opaque(seed, 12),
                "reporting_period": PERIOD,
                "page": holding[0],
                "truth": {
                    "fault": job.wording is not None and job.wording.fault,
                    "category": "ORDINARY" if job.wording is None else job.wording.category,
                    "wording_id": None if job.wording is None else job.wording.wording_id,
                    "planted": planted,
                    "kind": job.kind,
                    "producer": world.producer.short_name,
                    "recyclers": [party.short_name for party in world.recyclers],
                    "template": template,
                },
            }
    raise RuntimeError(f"no usable page for {job}")


def jobs(split: str) -> list[Job]:
    per_fault, per_near, ordinary = COUNTS[split]
    wanted: list[tuple[Wording | None, str]] = []
    for wording in load(split):
        wanted += [(wording, wording.channel)] * (per_fault if wording.fault else per_near)
    wanted += [(None, ORDINARY[n % len(ORDINARY)]) for n in range(ordinary)]
    random.Random(f"{DATASET}|order|{split}").shuffle(wanted)
    return [Job(split, number, *item) for number, item in enumerate(wanted)]


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def build_all() -> tuple[dict[str, bytes], dict]:
    files, splits = {}, {}
    with ProcessPoolExecutor() as pool:
        for split in SPLITS:
            rows = list(pool.map(build, jobs(split), chunksize=8))
            files[split] = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows).encode()
            splits[split] = {
                "pages": len(rows),
                "fault_pages": sum(row["truth"]["fault"] for row in rows),
                "sha256": _sha(files[split]),
                "bank_sha256": _sha((BANKS / f"{split}.json").read_bytes()),
            }
    return files, {
        "dataset": DATASET,
        "pdfplumber": version("pdfplumber"),
        "splits": splits,
    }


def main() -> None:
    files, manifest = build_all()
    if "--check" in sys.argv:
        if manifest != json.loads(MANIFEST.read_text("utf-8")):
            raise SystemExit("the rebuilt data differs from manifest.json")
        print("rebuilt data matches manifest.json")
        return
    DATA.mkdir(exist_ok=True)
    for split, content in files.items():
        (DATA / f"{split}.jsonl").write_bytes(content)
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", "utf-8")
    print(json.dumps(manifest["splits"], indent=1))


if __name__ == "__main__":
    main()
