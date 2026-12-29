"""Write the pages a GPU machine needs, without their truth: pages_validation.jsonl (committed).

uv run python -m experiments.rl_reader.write_pages
"""

import json
from pathlib import Path

from experiments.rl_reader.build_data import DATA
from experiments.rl_reader.replies import read_rows

PAGES = Path(__file__).parent / "pages_validation.jsonl"
FIELDS = ("id", "reporting_period", "page")


def content() -> str:
    rows = read_rows(DATA / "validation.jsonl")
    return "".join(json.dumps({key: row[key] for key in FIELDS}) + "\n" for row in rows)


if __name__ == "__main__":
    PAGES.write_text(content(), "utf-8")
    print(f"wrote {PAGES.name}")
