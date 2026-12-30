# RL1: can reinforcement learning make a small model useful here?

Status: **started 2026-12-29. Stage 0 done** (log entry 17 in `../mg2/EXPERIMENT_LOG.md`).
**Stage 1 done** (log entry 18). **Stage 2 done** (`experiments/rl_reader/`).
**Stage 3 done** (log entry 19). **Stage 4 done** (`reward.py`). On 2026-12-30 Abhishek chose to do
both: first let the 9B read every page (**part 1**), then GRPO on the 2B (**stages 5 to 9**). **Part 1
done: pass mark met** (log entry 20). **Stage 5 done** (log entry 21). On 2026-12-30
Abhishek approved stages 6 and 7 in one Kaggle session of about 7.5 hours; it is next.

## Question

Can a small model (Qwen3.5-2B), trained with GRPO, read a dossier page and flag an unverified
deadline extension (fault F12) more reliably than the same model untrained, on wording it has
never seen?

A "no" is a valid result and is reported as one.

## What we found first

Checked on the 24 development dossiers with the real extractors, at commit `f4ecb3d`.

1. **The Retriever never saw any PDF text.** `text_units` (`src/recycleguard/agents/passages.py`)
   reads `raw_fields`. The PDF extractor stores page text in `parsed_fields["text"]`; `raw_fields`
   holds only the page number and character count. Of 158 PDF pages, 0 were offered as passages.
   The T4 records agree: across all 320 Retriever trials, no model finding cites a PDF page.
2. **Most faults were unreachable.** Of 22 planted texts, 4 could be reached (F16 in a ledger or
   portal remark). No F07, F11, F12 or F14 text could be.
3. **The field fix is not enough.** Passages are cut at 1,200 characters. Every memo plant starts
   after character 1,750, so only 7 of the 18 PDF plants would start inside the cut, and 5 would be
   shown whole. The longest page has 2,814 (first written here as 4,349; corrected in stage 0).
4. **The unit tests could not catch this.** Their fixture puts prose directly in `raw_fields`.
5. **Each text fault has one fixed wording**, shared by the development and held-out splits.
   Training on it would teach a string. It also flatters the rules: on nine sentences written for
   this check, the F12 rule found 1 of 4 reworded extensions and wrongly fired on 4 of 5 harmless
   ones, such as "Requests for extension of time will not be entertained". Nine sentences
   illustrate the problem; they do not measure it.

### What this changes

- **Affected:** log entries 12 to 15 for the arms that use the Retriever (M1, M2), and the reading
  that prompting this model further would not help. That was never properly tested.
- **Not affected:** v7, the Classifier alone and the controls, including the held-out run, because
  none of them uses the Retriever. Their scores stand, with the shared-wording limit in point 5.

## Design

| Choice | Decision | Why |
| --- | --- | --- |
| Fault | F12, unverified deadline extension | One page is enough to judge it, harmless look-alikes are natural, and the rule is weak on new wording |
| Task | One page in, one JSON reply out | Single-turn: the simplest form of GRPO. No tool loop to debug at the same time |
| Reply | `reason` (short), then `claims` with `kind` and an exact `quote` | Same claim shape and quote check the pipeline already uses |
| Model | Qwen3.5-2B; 0.8B for smoke tests | Apache-2.0, open download. Unsloth lists about 5 GB for 2B LoRA training |
| Method | LoRA with TRL `GRPOTrainer` | The training loop stays visible, which suits learning |
| Compute | Kaggle T4; the Mac for data, rewards and scoring | Same route as MG2 |
| Location | `experiments/rl_reader/`, own `pyproject.toml` | Keeps torch and TRL out of the application |

**F12 counts as present** when a page says the filing deadline for this reporting period has moved
and gives no issued order. Pages that claim an order is enclosed are left out of version 1, because
the right answer is debatable.

## Stages

Each stage ends with a check. Do not start the next one until it passes.

### 0. Fix the reader and correct the record (done)
- Read `parsed_fields["text"]` for PDF pages. Raise the cut so a full page fits, after checking the
  model's context budget. List pages by document type; their first words are only the letterhead.
- Add a test that goes through the real PDF extractor and fails on the old code.
- Append log entry 17, citing entries 12 to 15. Earlier entries are never edited.
- Found while doing it: tool results were cut again at 6,000 characters before the prompt, and a
  quote across a printed line end was rejected. Both are fixed (log entry 17).
- **Check:** 22 of 22 planted texts reachable; full test suite passes. **Both met.**
- **You learn:** why a fixture that copies an assumption cannot test it.

### 1. Rerun the untrained 9B (done)
- M1 and M2 with prompt v1, ablated and rules on. This has the same number of trials as
  `mg2-t4-core` (224), which took about 2 h 05 min on a T4. Longer passages may slow it down.
- **Check:** all trials scored, and the result logged whatever it is.
- **Why:** it is the honest baseline. Stages 2 to 4 can proceed while it runs.
- **Result:** with the rules on, M2 went from 10 to 24 of 32 cases and from 38 to 10 false positives;
  M1 is similar. Neither passes the gate. F12 was missed because the model opens about 3 of 26
  passages and never opened that page. This supports reading every page in stage 8.

### 2. Build the data (done)
- Worlds come from the existing generator, with new producers and seeds. The planted sentence comes
  from a wording bank instead of the fixed string.
- Half the pages have the fault. The rest are near misses (extension refused, only requested, for
  another year, or of something else) and ordinary clean pages.

  | Split | Wordings (fault / harmless) | Pages | Written by |
  | --- | --- | --- | --- |
  | Train | 60 / 60 | 960 | Claude Opus 5.6 |
  | Validation | 20 / 20 | 200 | Claude Opus 5.6 |
  | Test A | 20 / 20 | 200 | Claude Opus 5.6 |
  | Test B | 20 / 20 | 200 | Claude Opus 5.5, one isolated call and persona per wording |

- Splits share no wording, producer or template. Nothing from `pilot-0.1` is used for training.
- Test B matters most: it shows whether the model learned the idea or one author's style.
- **Changed on 2026-12-29:** Abhishek chose to do no manual writing or reading. Test B was to be
  written, and every label read, by a person. Opus 5.5 writes it instead, and two other models judge
  every label blind. Author and judges are all Claude models, so Test B is a weaker test of style
  than planned, and the write-up must say so.
- **Check:** no overlap between splits, every label confirmed by both judges, test files hashed and
  frozen. **Met:** 240 of 240 labels; the page around the passage gives the label away no better than
  chance (0.49 balanced accuracy on validation).
- **First sign of difficulty (validation):** the F12 rule's condition fires on 36 of 100 fault pages
  and 31 of 100 harmless ones. A word-count model trained on the training pages reaches 0.58.
- **You learn:** leakage, hard negatives, and why the wording is the real sample size.

### 3. Baselines, before any training (done)
- Always "nothing found", always "found", the current F12 rule, and untrained 0.8B, 2B and 9B.
- For 2B, also sample 8 replies per validation page. GRPO learns only where some replies are right
  and others wrong.
- **Check, which decides the route:**

  | Untrained 2B on validation | Then |
  | --- | --- |
  | Mixed replies on at least 30% of pages | Continue |
  | Almost always wrong | Warm up with a little supervised training first |
  | Above 90% balanced accuracy | F12 is too easy. Move to F07 (paid, but credit not transferred) |

- **Result (validation, greedy):** 0.8B 0.550, 2B 0.815, 9B 0.955 with no false claim. 88% of pages
  have both right and wrong 2B samples, so the route is GRPO. The bar for a trained 2B is now the
  untrained 9B. Judge on greedy replies: the samples score only 0.612, so less randomness alone
  would raise the reward.

### 4. Reward function (done)
Start with this, and change it only with a logged reason:

| Page | Reply | Reward |
| --- | --- | --- |
| Fault | Correct kind, quote from the planted sentence | +1 |
| Fault | Correct kind, wrong quote | +0.3 |
| Fault | Nothing found | -1 |
| Harmless | Nothing found | +1 |
| Harmless | Any claim | -1 |
| Either | Invalid JSON, or a quote not on the page | -1 |

- With half the pages faulty, always answering "nothing found" averages 0, so it does not pay.
- **Check:** unit tests for every row. Then try to cheat it by hand (constant answers, the whole
  page as a quote, keyword matching). No cheat may beat the untrained 2B.
- **Result:** no cheat that ignores the meaning earns more than 0. Counting words, learned from the
  training labels, earns +0.38 and 0.69 balanced accuracy on validation. That is a new baseline: a
  trained model that does not beat it has not shown that it reads. The untrained 2B earns +0.63
  greedy and +0.23 sampled, so word counts beat its samples but not its greedy replies.
- **Added:** a reply that does not stop by itself is invalid, in the reward and in the score.
- **You learn:** reward design and reward hacking, before spending GPU time.

### Part 1. The 9B reads every page, in the pipeline (done)
- **Question:** does the pipeline find F12 once the model no longer chooses what to open?
- **Change:** a new variant, `PAGE_READER`. Code gives the model every PDF page in turn, one call
  each, with the exact stage 3 prompt; a test compares the two. The quote check, the fixed lookup and
  the finding gate are the old ones. It has twice the model-call budget; no other variant changed.
- **Cases:** the 16 tuning cases hold one F12, which proves nothing. So 50 new dossiers: one for each
  of the 20 fault and 20 near-miss validation wordings, and 10 ordinary (`dossiers.py`).
- **Arms:** new dossiers, deterministic findings off: page reader, and the Retriever (M1) for
  comparison. New dossiers, rules on: page reader, which also shows the F12 rule alone. Tuning cases,
  rules off and on, two repeats: page reader. 214 trials (`queue-t4-pages.json`).
- **Pass mark, fixed before the run:** the page reader finds at least 17 of 20 faults, citing the
  right page; flags at most 1 of 30 harmless dossiers; and adds no false F12 on the tuning cases.
- **Limits:** F12 only, and the 9B was already scored on these wordings. It tests the pipeline, not
  new language.
- **Found while building it:** the pipeline writes the period as "2024-2025" and every RL1 page says
  "2024-25". The page reader now uses the short form, so the model gets the question it was scored on.
- **Result: met.** 19 of 20 faults, 0 of 30 harmless dossiers, no false finding on the tuning cases.
  The Retriever found 2 and the F12 rule 8. With the rules on, the rule's own 7 false flags remain.

### 5a. GRPO by hand (done)
- One update worked out by hand on a tiny random Qwen3.5, next to TRL's (`grpo_by_hand.py`).
- **Check:** the same advantages and loss, and the same weights afterwards. **Met:** the weights
  moved by up to 2.4e-3 and differ from TRL's by at most 4e-9.
- **You learn:** a reply is pushed up only for beating its own group's average, and a group whose
  replies all earn the same teaches nothing.

### 5b. Smoke run (done)
- 0.8B, 20 steps, then 2B, 20 steps, on a T4, in fp16 and in float32 (`smoke.py`).
- Also: whether a padded batch gives the same replies as one page at a time; how long 8, 16 and 32
  replies take; and whether the optional fast kernels work on a T4. Without them transformers falls
  back to a slower path, which stage 3 used.
- **Check:** no NaN values, memory fits, checkpoints survive a restart, and seconds per step is
  measured. That number sets the budget for stage 7. The restart is tested by killing a run.
- **Known risk:** the T4 does not support bf16, and fp16 can produce NaN values. Unsloth advises
  against 4-bit training for Qwen3.5. If fp16 fails, try 0.8B in full precision, then other compute.
- **Result:** the 2B trains in fp16 at 79 s per step and 9.7 GiB, and resumes after a kill. In float32
  it does not fit. **"No NaN" was not met as written:** fp16 loses about 4 early updates to loss
  scaling, then runs normally. 300 steps take about 6.6 hours; two GPUs cost the quota of one.
- **Found:** the 0.8B learned to answer "nothing found" everywhere within 20 steps, where every reply
  earns the same and learning stops. The 2B may drift the same way.

### 6. Supervised baseline
- Train the same 2B on the same pages with the correct answers (SFT). The answers are the 9B's own
  replies on the 960 training pages where the judge accepts them (908), and label-based ones
  elsewhere (52).
- **Run (`train_sft.py`):** same prompt and LoRA size as GRPO, 3 epochs in batches of 8 (360 steps),
  learning rate 1e-4, a checkpoint every 60 steps. The best checkpoint on validation is kept.
- **Why:** the labels are known, so this is the obvious cheaper method. Without it, we could not
  say that RL itself helped. **SFT may win. If so, we say so.**

### 7. GRPO
- First run: 8 replies per page, LoRA rank 16, learning rate 5e-6, about 300 steps, a checkpoint
  every 50, and at most 10 hours. Free quota: 30 GPU hours a week. The Hugging
  Face exercise says 150 to 200 steps may pass before improvement; Unsloth says at least 300.
- Watch reward, share of pages with no reward variation, reply length, false claims on harmless
  pages, and **20 real replies at every checkpoint**. A rising reward with worse replies is hacking.
- **Stop rule, fixed before the run:** stop early when the faults found on validation (greedy, untrained
  0.85) fall below 0.60 at a checkpoint. That is the slide to "nothing found".
- Greedy accuracy decides, not the reward. If it has not improved by step 300, change one thing and
  try once more; after that, report that it did not work.
- Every checkpoint, and the untrained model, answers all 200 validation pages in the same setting:
  greedy, fp16, padded batches of 16. Compare with that step 0, not with stage 3's float32 score.
- The second GPU is free once stage 6 ends, so it starts the same GRPO with seed 1 for the rest of the
  session. It costs no quota and shows how much two runs differ by chance.
- Change one thing per run. Choose on validation only. Repeat the chosen setup with 3 seeds.
- **You learn:** reading a GRPO run, and telling learning from noise.

### 8. Final test, once
- Write the comparison down before opening the test sets. Then run every model on Test A and B.
- Measures: balanced accuracy, where a fault counts only with a correct quote, and the false-claim
  rate on harmless pages. Intervals resample wordings, not pages.
- **Success:** over both test sets together, GRPO beats the untrained 2B by at least 10 points, the
  95% interval excludes 0, and the false-claim rate is no higher. It must also improve on each set.
  (Changed on 2026-12-30, before any training and with both sets unopened. It asked for 10 points and
  the interval on each set, but 40 wordings a set are too few to show a real 10-point gain reliably.)
- Then put the best 2B in part 1's page reader.

### 9. Write it up
- Log entries, a model card and one chart: rule, untrained, SFT, GRPO.
- Agree credit with Sampreeth, Sushanth and Vedantha before anything is posted.

## Rules

- The 24 held-out dossiers are spent. They are not used for training, tuning or a new claim.
- Every run records the commit, data hash, library versions, seed and configuration.
- Every run gets a log entry, including failures: hypothesis, one change, result, decision.
- Labels never reach a prompt. The planted sentence is used only by the reward and the scorer.

## Main risks

| Risk | Response |
| --- | --- |
| The untrained 9B does well once it can read the page (stage 1) | Good news. The question becomes whether a trained 2B can match it at lower cost |
| F12 is too easy | Switch to F07 at stage 3, before training |
| T4 is too slow or runs out of memory | Fewer replies per page, then 0.8B |
| The model learns one author's style | Test B has another author (Opus 5.5), though from the same model family |
| Synthetic pages say little about real filings | State it; no real-world claim is made |

## Sources

- [TRL GRPO trainer](https://huggingface.co/docs/trl/main/en/grpo_trainer)
- [Hugging Face GRPO exercise](https://huggingface.co/learn/llm-course/en/chapter12/6)
- [Unsloth: Qwen3.5 fine-tuning](https://unsloth.ai/docs/models/qwen3.5/fine-tune)
- [Unsloth: RL guide](https://unsloth.ai/docs/get-started/reinforcement-learning-rl-guide)
