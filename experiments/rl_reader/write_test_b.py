"""Write the Test B wordings with Claude Opus 5.5, one isolated call per persona.

    uv run python -m experiments.rl_reader.write_test_b [--only 3,17]

Test B asks whether the trained model learned the idea or one author's style. The other banks were
written by Claude Opus 5.6, so this one has another author, and no persona sees another's sentence.
Nothing here prints a sentence: whoever builds the training data should not read Test B.
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor

from experiments.rl_reader.claude_cli import ask
from experiments.rl_reader.wording import (
    BANKS,
    CHANNELS,
    FAULT,
    MEANING,
    TOO_ALIKE,
    plain,
    problems,
    similarity,
)

MODEL = "claude-opus-5-5"
ATTEMPTS = 4
ROUNDS = 6
MEMO = (
    "a plant manager in Ludhiana who writes as he speaks, blunt and short",
    "a retired army officer now running administration, clipped and formal",
    "a junior compliance executive in her first job, over-careful and polite",
    "a chartered accountant who thinks in ledgers and hedges nothing",
    "a company secretary who drafts everything like a board resolution",
    "a sales head annoyed that compliance is taking his time",
    "an engineer who writes memos like bug reports",
    "a consultant billing by the hour, fond of long subordinate clauses",
    "a warehouse supervisor whose first language is Tamil, simple direct English",
    "an internal auditor who distrusts everything she has not seen on paper",
    "a sustainability head who came from an NGO, warm and explanatory",
    "a tax lawyer who defines every term before using it",
    "a start-up operations lead, casual, writes like a chat message",
    "a finance controller three weeks from retirement, old-fashioned office English",
    "a procurement officer who always reports what the vendor told him",
    "an executive assistant summarising a phone call for her boss",
    "a quality manager who writes in cause-and-effect sentences",
    "a former journalist in corporate communications, puts the news first",
    "a data analyst who mentions the date first and the reason later",
    "a family-business owner dictating to a typist",
)
NOTICE = (
    "a portal administrator who writes terse system banners",
    "a section officer in a ministry who has drafted circulars for thirty years",
    "a helpdesk agent answering the question everyone keeps phoning about",
    "a web developer posting a placeholder on behalf of the department",
    "a scientist at a pollution control board, precise and dry",
    "a public relations officer who wants to sound reassuring",
    "a data-entry operator who types in short fragments",
    "a legal officer who avoids committing to anything beyond the facts",
    "a regional office clerk relaying word from headquarters",
    "a translator whose English follows Hindi sentence order",
    "a trainer who runs webinars for producers and writes like a slide",
    "an IT contractor who announces maintenance windows",
    "a deputy director who writes in the passive voice throughout",
    "a young officer trying to use plain language guidelines",
    "a stickler for numbered, complete, slightly pompous sentences",
    "a grievance-cell officer replying to many representations at once",
    "an editor who cuts every sentence to the bone",
    "a communications intern who writes in an upbeat tone",
    "a records officer who always says what replaced what",
    "a programme manager who addresses 'all stakeholders'",
)
SYSTEM = (
    "You write short passages for realistic but fictional business documents. Stay fully in the "
    "voice of the person described. Return only the passage in the requested field."
)
SCHEMA = {
    "type": "object",
    "properties": {"passage": {"type": "string"}},
    "required": ["passage"],
    "additionalProperties": False,
}


def assignments() -> list[tuple[str, str, str]]:
    """(category, channel, persona): in each channel 10 faults, then 10 near misses in rotation."""
    near = [category for category in MEANING if category != FAULT]
    rows = []
    for offset, (channel, personas) in enumerate((("memo", MEMO), ("notice", NOTICE))):
        for number, persona in enumerate(personas):
            # Alternate, so neither label gets one half of the persona list.
            fault = number % 2 == 0
            category = FAULT if fault else near[(number // 2 + 2 * offset) % len(near)]
            rows.append((category, channel, persona))
    return rows


def request(category: str, channel: str, persona: str) -> str:
    return (
        "Setting: an Indian company that sells electrical goods must file an annual e-waste (EPR) "
        "return on a government portal. The return now being prepared is for FY 2024-25. Its last "
        "date for filing is 30 June 2025. It is April 2025.\n\n"
        f"You are {persona}. Write {CHANNELS[channel]}.\n\n"
        f"The passage must be one that {MEANING[category]}. A careful reader must be able to tell "
        "this from the passage alone.\n\n"
        "One or two sentences, 12 to 55 words. Name the year and any dates plainly. Do not give an "
        "order number, and do not say an order is enclosed, attached or issued. Use only plain "
        "ASCII characters. Do not name yourself, your role or any real person."
    )


def write(row: tuple[str, str, str]) -> dict:
    category, channel, persona = row
    for _ in range(ATTEMPTS):
        reply = ask(MODEL, SYSTEM, request(category, channel, persona), SCHEMA)
        text = plain(reply["passage"])
        if "{" not in text and not problems(text, category):
            return {"category": category, "channel": channel, "persona": persona, "text": text}
    raise RuntimeError(f"no clean passage after {ATTEMPTS} attempts: {channel}, {persona}")


def alike(texts: dict[int, str]) -> list[int]:
    """The later one of every pair that says the same thing in the same words."""
    numbers = sorted(texts)
    return [
        b
        for b in numbers
        if any(similarity(texts[a], texts[b]) > TOO_ALIKE for a in numbers if a < b)
    ]


def main() -> None:
    path, rows = BANKS / "test_b.json", assignments()
    only = range(1, len(rows) + 1)
    done = {}
    if "--only" in sys.argv:
        only = [int(n) for n in sys.argv[sys.argv.index("--only") + 1].split(",")]
        done = dict(enumerate(json.loads(path.read_text("utf-8"))["wordings"], 1))
    with ThreadPoolExecutor(8) as pool:
        for _ in range(ROUNDS):
            done |= zip(only, pool.map(write, [rows[n - 1] for n in only]), strict=True)
            only = alike({number: row["text"] for number, row in done.items()})
            if not only:
                break
            print(f"too alike, written again: {only}")
        else:
            raise SystemExit(f"still too alike after {ROUNDS} rounds: {only}")
    bank = {
        "author": MODEL,
        "method": "one isolated call per persona",
        "wordings": [done[n] for n in sorted(done)],
    }
    path.write_text(json.dumps(bank, indent=2) + "\n", "utf-8")
    print(f"{len(done)} wordings in {path.name}; none is shown")


if __name__ == "__main__":
    main()
