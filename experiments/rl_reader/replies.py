"""Reply files: one line per reply, appended, so a stopped run continues. Standard library only."""

import json
from pathlib import Path


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def finished(path: Path, per_page: int) -> set[str]:
    """Ids whose replies are all there. A torn or partial page at the end is cut off."""
    if not path.is_file():
        return set()
    pages: dict[str, list[str]] = {}
    for line in path.read_text("utf-8").splitlines(keepends=True):
        try:
            pages.setdefault(json.loads(line)["id"], []).append(line)
        except ValueError:
            break  # only the last line of a killed run can be torn
    whole = {page: lines for page, lines in pages.items() if len(lines) == per_page}
    path.write_text("".join(line for lines in whole.values() for line in lines), "utf-8")
    return set(whole)


def append(path: Path, page: str, replies: list[tuple[str, str, bool]]) -> None:
    """Each reply is (sample name, text, whether it ended by itself)."""
    with path.open("a", encoding="utf-8") as stream:
        for sample, text, ended in replies:
            line = {"id": page, "sample": sample, "reply": text, "ended": ended}
            stream.write(json.dumps(line) + "\n")
