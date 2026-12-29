# RL1 reader: page data (stage 2)

One page in, one judgement out: does it say that the filing deadline for FY 2024-25 has moved, with
no issued order? The plan is `docs/checkpoints/rl1/PLAN.md`.

```sh
uv run python -m experiments.rl_reader.build_data           # about 15 s; writes data/ (not committed)
uv run python -m experiments.rl_reader.build_data --check   # rebuilds and compares with manifest.json
uv run pytest experiments/rl_reader
```

| Split | Wordings (fault / near miss) | Pages (fault / near miss / ordinary) | Written by |
| --- | --- | --- | --- |
| train | 60 / 60 | 480 / 360 / 120 | Claude Opus 5.6 |
| validation | 20 / 20 | 100 / 80 / 20 | Claude Opus 5.6 |
| test_a | 20 / 20 | 100 / 80 / 20 | Claude Opus 5.6 |
| test_b | 20 / 20 | 100 / 80 / 20 | Claude Opus 5.5, 40 isolated calls, a different persona each |

- **Near misses:** the extension is refused, only requested, for another year, or of something else.
- **Pages** come from the existing dossier generator and the application's PDF extractor. `truth` in
  each row is for the reward and the scorer only; it must never reach a prompt.
- **Nothing is shared** between splits: no company, dossier template, page or similar wording. No
  company or template of the pilot is used.
- **Labels** were judged blind by Claude Sonnet 5.6 and Claude Haiku 5.5 (`check_labels.py`). A
  wording is kept only when both give the label it was written for; unclear ones were rewritten.
- **Do not read `banks/test_b.json`** when changing training data, prompts or the reward.

## Limits

- No person wrote or read the wordings. Test B has another author, but one from the same model
  family, and so are the judges. It tests style less strictly than a human author would.
- Every page is for FY 2024-25 with a due date of 30 June 2025, and the text around the passage is the
  generator's own and the same in every split.
- The first training bank said "extended" in 39 of 60 near misses and 6 of 60 faults, which would
  have taught the wrong lesson. It was rebalanced before any model saw the data, and a test now
  checks four such cues. Test B's counts of that word were seen while finding this; its text was not.
