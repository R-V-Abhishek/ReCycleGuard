"""One short line per pipeline trial, taken from its sealed bundle. No truth is used here.

    uv run python -m experiments.rl_reader.trial_records <trial output folder> <records.jsonl>

Runs on the GPU machine after the queue. A bundle holds a trial's whole audit root (megabytes), so
only these lines are downloaded: which pages were read, what was found and where it was cited.
"""

import json
import sys
import zipfile
from pathlib import Path

from recycleguard.agents.models import AgentRecord

F12 = "F12_UNSEEN_NOTICE_LEAD"


def _documents(bundle: Path) -> tuple[AgentRecord | None, dict[str, str]]:
    """The agent record, and "file, page n" of every observation the case holds on a PDF page."""
    record, names, places = None, {}, {}
    with zipfile.ZipFile(bundle) as archive:
        for member in archive.namelist():
            if not member.startswith("objects/"):
                continue
            body = archive.read(member)
            if b'"observation_type":"PDF_PAGE_TEXT"' in body:
                for line in body.splitlines():
                    item = json.loads(line)
                    # Other records quote observations; an extraction's lines are observations.
                    if item.get("observation_type") == "PDF_PAGE_TEXT":
                        page = item["locator"]["page_index_1based"]
                        places[item["observation_id"]] = (item["artifact_revision_id"], page)
            elif body.startswith(b'{"corpus_snapshot"') and b'"original_filename"' in body:
                for original in json.loads(body)["originals"]:
                    names[original["artifact_revision_id"]] = original["original_filename"]
            elif b'"retriever_turns"' in body and b'"verified_claims"' in body:
                record = AgentRecord.model_validate_json(body)
    return record, {
        ref: f"{names[revision]}, page {page}"
        for ref, (revision, page) in places.items()
        if revision in names
    }


def records(output: Path) -> list[dict]:
    lines = []
    for raw in (output / "ledger.jsonl").read_text("utf-8").splitlines():
        row = json.loads(raw)
        if row["status"] == "STARTED":
            continue
        line = {"trial_id": row["trial_id"], "status": row["status"]}
        if row.get("result_digest") and row.get("bundle_digest"):
            result = json.loads((output / f"results/{row['result_digest']}.json").read_text())
            record, places = _documents(output / f"bundles/{row['bundle_digest']}.zip")
            findings = (result["report"] or {"findings": []})["findings"]
            f12 = [item for item in findings if item["issue_type"] == F12]
            read = record.coverage if record else None
            line |= {
                "case_id": result["case_id"],
                "stop_reason": result["stop_reason"],
                "report": result["report"] is not None,
                "families": sorted({item["issue_type"] for item in findings}),
                "f12": [
                    {
                        "from_model": {"source": "MODEL_PROPOSAL"} in item["evidence_assessments"],
                        "cited": sorted(
                            {places.get(ref["ref_id"], ref["ref_id"]) for ref in item["fact_refs"]}
                        ),
                    }
                    for item in f12
                ],
                "pages": sorted(places.values()),
                "read": sorted(places.get(ref, ref) for ref in read.read_observation_ids)
                if read
                else None,
                "claims_dropped": len(read.claims_dropped) if read else None,
                "model_calls": result["budget"]["model_calls"],
            }
        lines.append(line)
    return lines


def main() -> None:
    lines = records(Path(sys.argv[1]))
    Path(sys.argv[2]).write_text("".join(json.dumps(line) + "\n" for line in lines), "utf-8")
    print(f"{sys.argv[2]}: {len(lines)} trials")


if __name__ == "__main__":
    main()
