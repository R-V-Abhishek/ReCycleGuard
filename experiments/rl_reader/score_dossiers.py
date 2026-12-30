"""Did the pipeline find F12 in whole dossiers? Runs where the truth is, not on the GPU machine.

    uv run python -m experiments.rl_reader.score_dossiers <folder with one <arm>.jsonl per arm>

Each line comes from trial_records.py. A fault dossier is found only when an F12 finding cites the
page that carries the planted passage. A harmless one is right only when no F12 finding is made.
The pass mark was fixed on 2026-12-30, before the run (docs/checkpoints/rl1/PLAN.md, part 1).
"""

import json
import sys
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

from experiments.rl_reader.dossiers import LISTED
from experiments.rl_reader.replies import read_rows

NEEDED, ALLOWED = 17, 1  # found of 20 fault dossiers; flagged of 30 harmless ones


def judged(line: dict, truth: dict, source: Callable[[dict], bool]) -> dict:
    found = [item for item in line.get("f12", ()) if source(item)]
    place = truth["document"] and f"{truth['document']}, page {truth['page']}"
    cited = {ref for item in found for ref in item["cited"]}
    return {
        "category": truth["category"],
        "fault": truth["fault"],
        "flagged": bool(found),
        "right": place in cited if truth["fault"] else not found,
        "opened": None if line.get("read") is None or not place else place in line["read"],
    }


def summary(rows: list[dict]) -> dict:
    fault = [row for row in rows if row["fault"]]
    harmless = [row for row in rows if not row["fault"]]
    by = defaultdict(list)
    for row in harmless:
        by[row["category"]].append(row["flagged"])
    opened = [row["opened"] for row in fault if row["opened"] is not None]
    return {
        "found": sum(row["right"] for row in fault),
        "fault": len(fault),
        "flagged_elsewhere": sum(row["flagged"] and not row["right"] for row in fault),
        "false": sum(row["flagged"] for row in harmless),
        "harmless": len(harmless),
        "false_by_category": {key: sum(values) for key, values in sorted(by.items())},
        "opened": f"{sum(opened)} of {len(opened)}" if opened else "not applicable",
    }


def report(folder: Path, truth: dict[str, dict], out: Callable[[str], None] = print) -> None:
    for path in sorted(folder.glob("dossiers-*.jsonl")):
        lines = read_rows(path)
        whole = {line["case_id"] for line in lines if line.get("report")}
        if whole != set(truth) or len(lines) != len(truth):
            out(f"{path.stem}: {len(whole)} of {len(truth)} dossiers have a report; not scored")
            continue
        arms = {path.stem: lambda item: True}
        if "rules-on" in path.stem:
            # A family the rules already decided is not proposed again, so this is the rule alone.
            arms["F12 rule alone"] = lambda item: not item["from_model"]
        for name, source in arms.items():
            result = summary([judged(line, truth[line["case_id"]], source) for line in lines])
            passed = result["found"] >= NEEDED and result["false"] <= ALLOWED
            out(f"{name}: {json.dumps(result)} | pass mark {'met' if passed else 'not met'}")


def main() -> None:
    report(Path(sys.argv[1]), json.loads(LISTED.read_text("utf-8"))["truth"])


if __name__ == "__main__":
    main()
