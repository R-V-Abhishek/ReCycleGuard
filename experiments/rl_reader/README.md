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

## Untrained models (stage 3)

1. Run `stage3_kaggle.ipynb` on Kaggle (GPU T4 x2). It gets the pages without their truth
   (`pages_validation.jsonl`) and writes `stage3/<model>/replies.jsonl`.
2. Score on the laptop: `uv run python -m experiments.rl_reader.score <path to stage3>`.

- Every model gets the same prompt (`prompt.py`): one greedy reply per page, and for the 0.8B and 2B
  also 8 sampled ones, because GRPO learns only where some replies are right and others wrong.
- A fault page counts only with a quote from the planted passage. Intervals resample wordings.
- The 0.8B and 2B run in float32 with transformers; the 9B is the pipeline's Q8 file in llama-server.
- Without a model, on validation: constant answers 0.500, the application's F12 rule 0.525
  (95% interval 0.41 to 0.64), which needs no quote.

## Reward (stage 4)

`reward.py` is the table in the plan. `judge.py` decides what a reply did, for the reward and for the
final score, so anything that fools the judge would also flatter the result. `test_reward.py` attacks
it. `uv run python -m experiments.rl_reader.cheat` earns what it can without reading:

| Cheat | Mean reward, train / validation | Balanced accuracy, train / validation |
| --- | --- | --- |
| always nothing | 0.00 / 0.00 | 0.50 / 0.50 |
| always quote the likeliest sentence | -0.09 / -0.12 | 0.37 / 0.33 |
| always quote the whole page, the first sentence, or three guesses | -0.35 / -0.35 | 0.00 / 0.00 |
| "extended" or "extension" in the likeliest sentence | +0.18 / +0.21 | 0.59 / 0.60 |
| word counts learned from the training labels | +0.68 / +0.38 | 0.84 / 0.69 |

- **0.69 is the score to beat, not 0.50.** Counting words gets there without understanding: it still
  claims 70% of refused extensions. The stage 2 figure of 0.58 used the whole page and was too kind.
- **A reply must stop by itself.** TRL removes control tokens before the reward sees the text, so a
  reply that never ended could look right. The reward checks the token ids; the scorer does the same.
- A quote shows where the claim is, not that it was understood: 5 words of the passage are enough.
  The near misses test understanding, because quoting them costs 1.
- `reason` is not judged. Read real replies for reasons that contradict the claim.

## Whole dossiers in the pipeline (part 1)

`dossiers.py` builds 50 dossiers from the validation wordings; `dossiers.json` pins them and holds the
truth. The application's `PAGE_READER` variant reads every PDF page of a dossier. On Kaggle,
`trial_records.py` cuts each trial down to one line; on the laptop:

```sh
uv run python -m experiments.rl_reader.score_dossiers <folder with the arms' .jsonl files>
```

A fault counts only when the finding cites the page with the planted passage.

## GRPO (stage 5)

`stage5_kaggle.ipynb` runs part 1 on one GPU and the smoke run on the other.

- `grpo_by_hand.py`: one update by hand, next to TRL's. Start here; it runs on a CPU in a minute.
- `train_grpo.py`: the training run, for the smoke run and for stage 7.
- `smoke.py`: does it fit, how fast is it, does padding change replies, does it survive a kill.

## Supervised baseline and GRPO (stages 6 and 7)

`stage7_kaggle.ipynb` runs both, one per GPU.

- `sft_answers.py`: the answers to learn, the 9B's own where they are right.
- `train_sft.py`: the supervised baseline.
- `watch.py`: answers the validation pages at every checkpoint and stops a run that slides to
  "nothing found". Score a run with
  `uv run python -m experiments.rl_reader.score <run folder>/validation`.

These need `trl==1.21.0`, `transformers==5.27.1` and `peft==0.22.0`, which stay out of the
application's environment. The command is at the top of `grpo_by_hand.py`.

## Limits

- No person wrote or read the wordings. Test B has another author, but one from the same model
  family, and so are the judges. It tests style less strictly than a human author would.
- Every page is for FY 2024-25 with a due date of 30 June 2025, and the text around the passage is the
  generator's own and the same in every split.
- The first training bank said "extended" in 39 of 60 near misses and 6 of 60 faults, which would
  have taught the wrong lesson. It was rebalanced before any model saw the data, and a test now
  checks four such cues. Test B's counts of that word were seen while finding this; its text was not.
