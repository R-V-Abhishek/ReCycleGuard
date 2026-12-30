# Experiment log

Append-only. One entry per step: hypothesis, the one thing changed, the data used, the result
copied from the tables, the decision, and what it motivated. Never edit an earlier entry; a
correction is a new entry that cites it. This is the source for the report's progression chapter.
Entries 1 to 8 are carried from MG1 (`docs/checkpoints/mg1/FAILURE_ANALYSIS.md`,
`MODEL_ROLE_CHECKLIST.md`) so the story reads in order; their numbers are copied, not re-derived.

Data used is one of: **tuning-16** (16 development dossiers, tuned on), **checking-8** (8
development dossiers, looked at once and disclosed), **ablated** (tuning-16 with the deterministic
families off), **held-out** (24 sealed dossiers, never opened).

## MG1: from prompt tuning to a measured model contribution

### 1. Tune one prompt (v5 to v12) on tuning-16
- **Hypothesis.** A better prompt raises success on a 9B model.
- **Changed.** The single-agent prompt text (v8 to v12, each an ablation of v7).
- **Data.** tuning-16.
- **Result.** v7 stayed best at about 54% (69 of 128 trials across three sessions). Other versions
  traded one failure for another. The model contributed 3 findings in 128 trials.
- **Decision.** Stop tuning prompts; find why the same cases fail every time.
- **Motivated.** Entry 2.

### 2. Failure analysis of v7
- **Hypothesis.** The failures are not model noise.
- **Changed.** Nothing; each failing case was traced.
- **Data.** tuning-16, v7 runs.
- **Result.** Seven cases failed in every run, each for a deterministic cause: a check that did
  not exist (F02, F03, F04, F07, F10, F16, F01) or a gate that let a bad claim through.
- **Decision.** Fix the engine and the gate, not the prompt.
- **Motivated.** Entry 3.

### 3. Deterministic checks and a contradiction gate (`tuning16-v7-det1`)
- **Changed.** Added family checks, the `CONTRADICTED_BY_CALCULATION` rule and graceful
  degradation on invalid model output.
- **Data.** tuning-16, v7, 32 trials.
- **Result.** 30 of 32 (93.8%), against 53.9% before. The model proposed one finding, rejected.
  The gain is the engine, not the model.
- **Decision.** Fix the one remaining failure (`e8b5`).

### 4. `e8b5` fix, then checking-8 (`tuning16-v7-det2`, `checking8-v7`)
- **Result.** tuning-16 32 of 32. checking-8 14 of 16; `e64d` (F15 and F16) failed in both
  variants because preflight blocked on page loss and the scorer accepts a block only for F15 alone.
- **Disclosure.** checking-8 was looked at here. Nothing was tuned on its results, but the next
  step was prompted by it.

### 5. Model-free controls on checking-8 (`checking8-v7-controls`)
- **Hypothesis.** The model adds nothing the engine does not.
- **Result.** 7 of 8 for each of V0, SC, FIXED and ADAPTIVE. Model share of findings: 0.
- **Decision.** The model must be given a role where it can be measured against SC.

### 6. Improvement 1: page loss reported as F15, investigation continues
- **Changed.** Page loss becomes a deterministic F15 finding and the run continues.
- **Data.** tuning-16 and checking-8.
- **Result.** 32 of 32 on both, all REVIEWED. Model proposed no finding in either run.
- **Disclosure.** The change was prompted by checking-8; it is generic and was first checked on
  tuning-16 `c42a`.

### 7. Improvement 2: rule ablation, v7 against a thinking prompt
- **Hypothesis.** With the rules off, the model recovers faults the rules usually find.
- **Changed.** An evaluation-only setting that switches every family off, and a thinking prompt.
- **Data.** ablated (tuning-16).
- **Result.** SC 0 of 21. v7 0 of 21. Thinking 1 of 21 (F06, from a shown issue code) with 3 false
  F06 claims. None of the seven judgement families (F01, F03, F07, F11, F12, F14, F16) was found
  by any model variant. With the rules on, thinking scored 26 of 32 against v7's 32 of 32, doubled
  wall time and added 5 accepted false positives.
- **Decision.** v7 stays the baseline; the thinking prompt is not adopted. The gate accepts a
  model F06 the sweep found no sign of; logged as a known defect.
- **Motivated.** The model never saw document text, and it did not propose a finding even when an
  issue code was in front of it. Entry 8 and MG2.

### 8. Improvement 3: reviewer brief (implemented, not measured)
- **Changed.** An opt-in BRIEFING step, one audited model call per finding, gated by code.
- **Data.** None yet. The PC runs and the blind rubric are not done.

## MG2: retrieval and classification

### 9. First multi-agent attempt: chunked Reader, then Analyst (built, never run on the model)
- **Hypothesis.** A quarantined reader that sees text, plus an analyst that sees only kinds,
  recovers judgement families.
- **Changed.** Added phases READ and ANALYZE, a quote verifier and a claim-support filter. Branch
  `codex/multi-agent-mg2`, commits 86db5b2, ed203d4, 989eab5.
- **Data.** None. Scripted ports and the loopback fixture only; this is plumbing, not quality.
- **Finding on review.** The Analyst only maps each verified kind to its family through a fixed
  table, so the second call adds almost nothing, and the Reader is a classifier against a rubric
  the team wrote. Neither agent was given the problem it solves.
- **Decision.** Rebuild as a Retriever (agentic RAG with grading and re-query) and a Classifier
  that may use compute tools. Pre-register first.
- **Motivated.** `PREREGISTRATION.md` and entry 10.

### 10. Pre-registration and the queue (this commit)
- **Changed.** Wrote `PREREGISTRATION.md`; merged the MG1 integration branch into this branch
  (page loss, ablation, thinking, briefs); built the unattended queue.
- **Data.** None.

### 11. The Retriever and Classifier built (scripted ports only)
- **Hypothesis.** A retrieval loop that grades and re-queries, feeding a classifier that may run
  compute tools, recovers judgement families the single-agent loop and the first Reader never did.
  Not yet tested: no real model has run on it.
- **Changed.** Replaced the chunked Reader and Analyst with `agents/retriever.py` (bounded loop,
  tools `list_passages`, `read_passages`, `search_rules`, grade-then-change rule, verbatim quote
  check) and `agents/classifier.py` (at most three compute calls, then proposals). Both prompts are
  generated from `agents/registry.py` and each role is given only the problem and the definitions it
  needs. Added the arms `RETRIEVER_LOOKUP`, `RETRIEVER_CLASSIFIER` and `CLASSIFIER_ONLY`, prompt
  versions v1 to v3, per-arm protocols, and the queues. The ablation now reaches the agents' facts.
- **Data.** None. Unit tests and the loopback fixture server check plumbing, audit and the gate.
- **Decision.** Run the baselines first (they need none of this code), then the agent queue.
- **Next.** Entry 12 will be the baseline result, written when it exists.

### 11a. Harness defect found before any run: one-variant protocols (no data affected)
- **Found by.** A new read-only `run_queue.py --check`, run in the built `trials` image while
  writing the PC runbook. It was not found by the unit tests.
- **Defect.** `build_schedule` (`benchmarks/evaluation/trials.py`) required exactly two distinct
  variants, the shape of the MG1 pair. All ten MG2 per-arm protocols name one variant, so every
  session would have exited at start, been retried three times by the queue and marked `FAILED`.
- **Changed.** `build_schedule` accepts one or two distinct variants. Nothing else reads `variants`.
  The arms, protocols, prompts, controls and selection rule are unchanged. Added `--check` to
  `run_queue.py`, which validates a queue file and prints each session's trials, and a unit test for
  each change.
- **Data.** None. The 224 baseline and 784 agent trials counted by `--check` have not run.
- **Not covered.** On a laptop Docker host with 2 CPUs the per-trial container (`--cpus 8`) is
  refused, so a one-variant trial could not be run to the end against the fixture model there. The
  PC needs 8 CPUs visible to Docker; the runbook checks this first.
- **Decision.** Proceed with the registered design. The runbook was rewritten to be self-contained
  after team feedback that it did not work as intended and needed every command in order.

### 11b. A T4 series on free notebooks while the PC is unavailable (no data yet)
- **Why.** The PC cannot be reached for at least two days. The Retriever+Classifier arm has to run
  at least once before the review. Only free compute on our own accounts is available (one account
  per platform; Colab's FAQ disallows several accounts used to get around its limits).
- **Changed.** `run_queue.py --host` runs the same queue without Docker. Trials use the existing
  `--isolation-disclosed` backend, health is the server's `/health`, a restart runs the start
  script, and final or held-out jobs are refused. `RECYCLEGUARD_WORK` moves `/work` for a laptop dry
  run. `start_model.py` takes the binary path from `LLAMA_SERVER`. `scripts/cloud/` adds the
  bootstrap, a persist copy (ledgers last, a torn last line dropped) and `score.py`.
  `export-results.sh` copies from a local folder. `deploy/cloud/mg2_t4.ipynb` and
  `CLOUD_RUNBOOK.md` are the procedure. The three queues in `queue/t4/` hold the 18 PC sessions
  unchanged, at 3 slots: `mg2-t4-core` (v7 ADAPTIVE and Retriever+Classifier v1 in both arenas),
  `mg2-t4-ablated-rest` and `mg2-t4-rules-on-rest`.
- **Checked on the laptop, fixture model only (not evidence).** A host-mode queue of two shortened
  sessions ran, was scored and was exported. The v7 and SC trials ran through. The
  Retriever+Classifier trials ended in `PROVIDER_FAILURE` after one call, because the fixture model
  only answers v7-shaped prompts. Persist save and restore were tested with a torn ledger line.
- **Not checked.** Extracting the pinned llama.cpp binary on a notebook VM, VRAM headroom at 3 slots
  on a T4, and throughput.
- **Data.** None.
- **Decision.** Run `mg2-t4-core` on Kaggle and `mg2-t4-rules-on-rest` on Colab at the same time,
  then `mg2-t4-ablated-rest`. Label every result *T4, cooperative isolation, s3*. Never pool these
  results with PC runs. Entry 12 will be the first result.

### 12. First result: `mg2-t4-core` (T4, cooperative isolation, s3)
- **Hypothesis.** As entry 11: the Retriever+Classifier (M2, prompt `mg2_agents_v1`) recovers
  families in the ablated arena without a regression with the rules on.
- **Run.** Kaggle, Tesla T4 (driver 580.178.04), revision `7685b0c`, the pinned image's own
  llama-server (build 12033), 3 slots, 11,525 of 15,360 MiB used after the probe. 224 of 224 trials
  within about 2 h 05 min of the bootstrap start (03:25 to 05:30 UTC on 2026-11-10), one attempt
  per session, no restart and no `INFRA_FAILED`. Scored on the laptop (the notebook held no
  evaluator data; its own tables had 0 scored). Exported to `runs/t4/`, machine records in `runs/t4/mg2-t4-core/machine-kaggle-1/`.
- **Data.** ablated and rules on (tuning-16), 2 repeats per arm, SC and V0 controls per session.
- **Result, ablated (primary).** No arm succeeded on any case. v7 ADAPTIVE 0 of 32, proposed
  nothing, 39 of 39 expected findings missed. SC 0 of 16 cases and 0 of 21 findings, as in entry 7. Retriever+Classifier 0 of
  32: it proposed 60 findings, the gate accepted 42, and 1 was right (F16, 1 of 2) and 41 were false
  (F05 18, F07 11, F14 6, F16 4, F04 1, F11 1). Gate rejections: 12 `NO_VERIFIED_CLAIM`,
  3 `UNKNOWN_EVIDENCE_REF`, 2 `INVALID_ABSTENTION`, 1 `DUPLICATE_ISSUE_TYPE`. Schema-valid rate
  0.962, 5.4 model calls and 117 s per trial on average.
- **Result, rules on (gate).** v7 ADAPTIVE 31 of 32 (one `model-schema` failure), SC and V0 16 of
  16, no false positive. Retriever+Classifier 10 of 32 (95% CI 0.16 to 0.47; against SC −0.69, CI
  −0.84 to −0.53): every expected finding but one was found, by the rules, and the model added 38
  accepted false positives (F05 20, F14 11, F16 4, F03 2, F13 1). Repeats disagreed on 8 of 16 cases.
- **Decision.** M2 v1 fails the gate (false positives, below 32 of 32) and is not selected. In the
  ablated arena it is the only arm that proposes anything, but almost all of it is wrong. The
  gate accepted 79 model claims (41 + 38) across both arenas that the oracle marks false, most of
  them F05 and F14; why it accepted them has not been analysed yet and is the next step.
- **Not shown.** These are T4 runs with cooperative isolation and are not pooled with PC runs. M1,
  M2-nr and prompt versions v2 and v3 are in `mg2-t4-ablated-rest` and `mg2-t4-rules-on-rest`,
  still running or not yet run.

### 13. Ablated remainder: `mg2-t4-ablated-rest` (T4, cooperative isolation, s3)
- **Hypothesis.** As entry 11, for the other ablated arms: v7 FIXED, M2 with prompts v2 and v3,
  the Classifier alone (M2-nr, v1 and v3) and the Retriever with the deterministic lookup (M1, v1 and v2).
- **Run.** Kaggle, Tesla T4 (driver 580.178.04), revision `f792dc1`, the same llama-server build
  12033 from the pinned image, 3 slots, 11,525 of 15,360 MiB used after the probe. Started fresh
  (nothing restored). 336 of 336 trials; the first ledger line is at 08:11 and the last at 11:07
  UTC on 2026-11-10. One trial, `case_cab84413b4|CLASSIFIER_ONLY|r1` (classifier-only v3), ended
  `FAILED` after two `INFRA_FAILED` attempts with `child exit 1`; the same case also failed once
  under M2 v3 and passed on retry. The child log holds only the `wrapt` sitecustomize warning, so
  the cause is not known. Scored on the laptop; exported to `runs/t4/`, machine records in
  `runs/t4/mg2-t4-ablated-rest/machine-kaggle-2/`.
- **Data.** ablated (tuning-16), 2 repeats per arm, SC controls per session.
- **Result.** SC 0 of 16 cases and 0 of 21 findings in all seven sessions, as in entries 7 and 12.

  | Arm | Cases | True / false positives | Proposed / accepted | Calls, s per trial |
  | --- | --- | --- | --- | --- |
  | v7 FIXED | 0 of 32 | 0 / 1 (F07) | 2 / 1 | 6.1, 117 |
  | M2 v2 | 0 of 32 | 6 / 47 (F05 23, F14 12, F07 11, F04 1) | 65 / 53 | 5.7, 177 |
  | M2 v3 | 0 of 32 | 2 / 42 (F05 17, F07 11, F14 8, F16 6) | 55 / 44 | 5.7, 165 |
  | M2-nr v1 (Classifier alone) | 2 of 32 | 2 / 0 (found F10 2) | 39 / 2 | 1.1, 60 |
  | M2-nr v3 (Classifier alone) | 2 of 32 | 3 / 0 (found F10 2, F06 1) | 37 / 3 | 1.8, 71 |
  | M1 v1 (Retriever + lookup) | 1 of 32 | 6 / 36 (F05 17, F07 8, F14 7, F16 2, F11 1, F13 1) | 42 / 42 | 4.7, 120 |
  | M1 v2 (Retriever + lookup) | 0 of 32 | 3 / 28 (F05 14, F07 7, F14 6, F13 1) | 31 / 31 | 4.2, 101 |

  Most rejections of M2-nr claims were `NO_VERIFIED_CLAIM` (34 of 37 for v1, 33 of 34 for v3). The
  M2 gate rejected 12 (v2) and 11 (v3). M1 proposals were all accepted.
- **Reading (inference, not yet analysed).** Every arm that uses the Retriever produces the same
  false-positive families as M2 v1 in entry 12 (F05, F07, F14), and v2 and v3 do not reduce them.
  The Classifier alone makes no false positive because the gate rejects almost all of its claims.
  By the selection rule (fewest false positives, then ablated recall), M2-nr leads the ablated arena,
  with 2 of 32 cases (95% CI 0 to 0.19) and 2 of 42 (v1) or 3 of 40 (v3, one trial failed) findings. Neither can be selected
  without its rules-on gate result, which is in `mg2-t4-rules-on-rest`.
- **Not shown.** `mg2-t4-rules-on-rest` (Colab) ran but its records are not available. No
  `recycleguard-work` folder exists in the account's Drive, so the 10-minute copies did not reach
  it or went to another account. Not yet explained.

### 14. Rules-on remainder: `mg2-t4-rules-on-rest` (T4, cooperative isolation, s3)
- **Hypothesis.** As entry 11: the gate for every arm of entry 13, with the rules on.
- **Run.** Rerun on Kaggle in place of the lost Colab run (entry 13; none of its records are used).
  Tesla T4 (driver 580.178.04), revision `19cca05`, llama-server build 12033 from the pinned
  image, 3 slots, 11,525 of 15,360 MiB used after the probe. Started fresh. 448 of 448 trials, all
  `SUCCESS` on the first attempt, with ledger lines from 13:15 to 16:21 UTC on 2026-11-10. The
  10-minute copy stopped at 14:26: rsync exited 24 because a running trial's SQLite `-wal`/`-shm`
  file vanished mid-copy, and `persist.sh` runs under `set -e`. The notebook's final save copied
  everything, so nothing was lost here. `persist.sh` now accepts exit 24. The same failure would
  have stopped the Colab copies to Drive (inference: the Colab log was not kept). Scored on the
  laptop; machine records in `runs/t4/mg2-t4-rules-on-rest/machine-kaggle-3/`.
- **Data.** rules on (tuning-16), 2 repeats per arm, SC and V0 controls per session.
- **Result.** SC and V0 16 of 16 with no false positive in all seven sessions.

  | Arm | Cases (95% CI) | True / false positives | Proposed / accepted |
  | --- | --- | --- | --- |
  | v7 FIXED | 32 of 32 | 42 / 0 | 1 / 0 |
  | M2 v2 | 15 of 32 (0.31 to 0.63) | 42 / 25 (F05 16, F14 7, F16 2) | 38 / 25 |
  | M2 v3 | 12 of 32 (0.19 to 0.59) | 40 / 35 (F05 20, F16 7, F14 6, F08 1, F13 1) | 46 / 35 |
  | M2-nr v1 | 30 of 32 (0.81 to 1.00) | 42 / 2 (F03 2) | 26 / 2 |
  | M2-nr v3 | 31 of 32 (0.91 to 1.00) | 42 / 1 (F08 1) | 18 / 1 |
  | M1 v1 | 9 of 32 (0.13 to 0.47) | 41 / 37 (F05 22, F14 8, F16 5, F13 2) | 45 / 37 |
  | M1 v2 | 13 of 32 (0.25 to 0.59) | 41 / 31 (F05 19, F14 8, F16 3, F13 1) | 44 / 31 |

- **Decision (T4 series, entries 12 to 14).** No multi-agent arm passes the rules-on gate (32 of 32
  and no false positive), so none is selected and nothing is frozen. Only v7 FIXED passes, and it
  recovers nothing in the ablated arena (entry 13); v7 ADAPTIVE failed the gate at 31 of 32 (entry 12).
  M2-nr is the nearest: 1 or 2 accepted false positives with the rules on, none in the ablated arena,
  but only 2 of 32 ablated cases. Every arm with the Retriever has 25 to 37 accepted false
  positives with the rules on, mostly F05 and F14, as in the ablated arena.
- **Next.** Find out from the bundles why the gate accepts the Retriever's F05 and F14 claims, and
  M2-nr's F03 and F08 ones, before any v4 prompt; v4 must be logged before it runs.

### 15. Stop prompt iteration; declare the held-out run before it happens
- **Decision.** No v4 prompt is written and no MG2 arm is selected or frozen as a winner. Three
  prompt versions across the three multi-agent arms (entries 12 to 14) all fail the rules-on gate,
  and every arm that uses the Retriever produces the same accepted false-positive families (F05,
  F14, with F07 ablated and F16 with the rules on) whatever the prompt. The team accepts that prompting
  Qwen3.5-9B Q8_0 further is unlikely to change this. The gate analysis named in entry 14 is not
  done; it is reported as future work. Decided by Abhishek, with Sushanth's agreement.
- **Held-out run, declared here before it runs** (PREREGISTRATION.md held-out policy, with the
  deviations dated 2026-11-11):
  - Queue `queue/t4/queue-t4-heldout.json` (`mg2-t4-heldout`, 3 slots), rules on, the 24 sealed
    held-out cases (`held_out_case_ids()`), 2 repeats, V0 and SC controls in each session:
    - `heldout-baseline` with v7 (`u01_non_thinking_v7`): V1 FIXED_RETRIEVAL and V2 ADAPTIVE.
      This is the primary comparison of `docs/evaluation/PROTOCOL.md` (V2 vs V1).
    - `heldout-classifier-only` with `mg2_agents_v3`: M2-nr v3, the Classifier alone. By the
      selection rule it ranks first among the agent arms (0 ablated and 1 rules-on false
      positive, 3 ablated true positives, against 0, 2 and 2 for v1), but it failed the gate (31 of
      32), so it is reported **descriptively**, not as a selected arm.
  - 240 trials: 144 and 96 (`run_queue.py --check`).
  - R = 2, decided by Abhishek with Sushanth's agreement (PROTOCOL.md had proposed 3).
  - Where: a Kaggle T4, cooperative isolation (`--isolation-disclosed`), as in entries 12 to 14.
    The 24 visible dossiers go up once as a **private** Kaggle dataset, with the two freeze
    manifests; `benchmarks/hidden` (the answers) stays on the laptop, where the run is scored.
  - Freeze: one manifest per protocol (`benchmarks/heldout/freeze/`, untracked), built with
    `scripts/make_freeze.py` from a clean pushed commit. It pins that commit, the protocol, prompt
    and queue files, and the visible dossiers as a tree digest; the notebook checks out that commit
    and verifies both freezes before the queue starts.
- **Correction to entry 13.** Entry 13 first named the arms wrongly: it called the Classifier alone
  "M1" and the Retriever with the deterministic lookup "Lookup (Retriever only)". Commit `2a9c4ec`
  renamed them to the PREREGISTRATION names (M2-nr and M1). No number changed.
- **Expected.** Nothing is tuned after the freeze. The result is reported whatever it is,
  including a drop of the deterministic engine on cases it was not built from.

### 16. Held-out result: `mg2-t4-heldout` (T4, cooperative isolation, s3)
- **Hypothesis.** As declared in entry 15: the primary comparison V2 ADAPTIVE vs V1 FIXED with v7 on
  the 24 sealed cases, with V0 and SC; M2-nr v3 descriptively.
- **Run.** Kaggle, Tesla T4 (driver 580.178.04), the freeze commit `410ac92` checked out and both
  freezes verified (`--strict-commit`) before the queue started; llama-server build 12033 from the
  pinned image, 3 slots, 11,525 of 15,360 MiB used after the probe. Started fresh. 240 of 240
  trials, all `SUCCESS` on the first attempt, no restart, with ledger lines from 03:37 to 06:03 UTC
  on 2026-11-11. Downloaded to the laptop (72,337 files; 3 failed on a laptop DNS outage and were
  fetched again), scored there against `benchmarks/hidden`; machine records in
  `runs/t4/mg2-t4-heldout/machine-kaggle-heldout/`.
- **Data.** held-out (24 cases), rules on, 2 repeats, SC and V0 controls in each session.
- **Result.**

  | Arm | Cases (95% CI) | True / false positives | Proposed / accepted | Calls, s |
  | --- | --- | --- | --- | --- |
  | V1 FIXED (v7) | 48 of 48 | 64 / 0 | 3 / 0 | 6.1, 83 |
  | V2 ADAPTIVE (v7) | 48 of 48 | 64 / 0 | 3 / 0 | 2.4, 73 |
  | M2-nr v3 | 47 of 48 (0.94 to 1.00) | 64 / 1 (F03 1) | 31 / 1 | 1.1, 42 |
  | SC, V0 (both sessions) | 24 of 24 each | 32 / 0 | 0 / 0 | 2.0, 1.0 |

  - V2 minus V1: 0.00 (95% CI 0.00 to 0.00, 24 paired cases); V1 and V2 minus SC: 0.00.
  - The model's share of findings is 0 for V1 and V2: all six proposals were rejected by the gate
    (contradicted by a calculation 3, unknown evidence reference 2, duplicate 1).
  - M2-nr's one false positive is `case_9454ad1a05|CLASSIFIER_ONLY|r1` (F03 added to the expected
    F05); repeat r2 of the same case was clean. Of its 31 proposals, 28 were rejected for no
    verified claim and 2 for digits in text.
- **Reading.** The deterministic engine and gate carry over to cases they were not built from: the
  controls succeed on all 24, so the held-out set does not show a drop. The primary comparison
  cannot separate V2 from V1 on success (both at the ceiling); V2 reached it with fewer model calls
  (2.4 against 6.1) and less time. As in MG1, the model adds no accepted finding with the rules on.
  The intervals of 1.00 to 1.00 are case-level bootstrap intervals with no failure to resample, not
  certainty; with no failure in 24 cases, a per-case failure rate up to about 12% (3/24, the
  rule of three) cannot be excluded.
- **Decision.** This closes the experiment; nothing is tuned after it. The report states the
  held-out result as measured, with the ceiling effect as a limitation.

### 17. Correction to entries 12 to 15: the Retriever was never offered a PDF page (no new run)
- **Found by.** Checking, before planning RL1 (`docs/checkpoints/rl1/PLAN.md`), which planted texts
  the Retriever could reach in the 24 development dossiers with the real extractors.
- **Defects.**
  1. `text_units` read `raw_fields`. The PDF extractor stores page text in `parsed_fields["text"]`.
     0 of 158 PDF pages were offered as passages, and 4 of 22 planted texts (F16, in a ledger or
     portal remark) could be reached. No F07, F11, F12 or F14 text could be.
  2. A passage was cut at 1,200 characters. With defect 1 fixed alone, 9 of 22 texts are shown whole:
     every memo plant starts after character 1,750.
  3. `_outcome` cut every tool result at 6,000 characters of JSON. Full pages exceed it (three-page
     reads reach 6,526 and the longest list 6,232), and the quote check would still have counted
     the cut text as shown. The old views stayed below 3,300, so this did not affect entries 12 to 15.
  4. A quote had to match the page character for character, line ends included. A correct quote that
     crossed a printed line end would have been dropped.
- **Why the tests passed.** Their fixture put prose directly in `raw_fields`, which the PDF extractor
  never does.
- **Changed.** PDF pages are read from `parsed_fields["text"]`. The cut is 5,000 characters (the
  longest development page has 2,814) and the passage tools have their own 18,000-character limit.
  Line ends count as spaces in the quote check. The list names each passage's file and page, because
  every page opens with the same letterhead. Prompts v1 to v3 are unchanged, so they do not mention
  the new `document` field.
- **Checked.** 22 of 22 planted texts reachable and 158 of 158 pages offered. In two invoices the
  printed layout puts words of the totals column inside the planted sentence, so there only part of
  the sentence can be quoted. New tests use the real extractors and the real service, and each
  defect put back on its own makes one fail. No model was run.
- **What this changes.** Entries 12 to 14 stand as measurements of the system as it was, but for the
  arms that use the Retriever (M1, M2) they do not measure how well the model reads a dossier. The
  reading in entry 15, that prompting this model further is unlikely to help, was not properly
  tested and is withdrawn. The false positives in those arms are still unexplained.
- **Not affected.** v7, the Classifier alone (M2-nr) and the controls, including the held-out result
  in entry 16: none of them uses the Retriever.
- **Next.** Rerun M1 and M2 with prompt v1 in both arenas (`docs/checkpoints/rl1/queue-t4-reader.json`,
  224 trials, tuning-16). Its result will be entry 18, whatever it is.

### 18. M1 and M2 once PDF pages can be read: `rl1-t4-reader` (T4, cooperative isolation, s3)
- **Hypothesis.** As entry 17: the false positives and misses of the Retriever arms came at least
  partly from never seeing a PDF page. Same model, prompt (`mg2_agents_v1`), cases and repeats as
  entries 12 to 14; the change is the four reader fixes of entry 17, together.
- **Run.** Kaggle, Tesla T4 (driver 580.178.04), revision `36fa039`, llama-server build 12033, 3
  slots, 11,525 of 15,360 MiB used after the probe. Started fresh. 224 of 224 trials `SUCCESS` on
  the first attempt, ledger lines from 12:03 to 14:19 UTC on 2026-12-29. Scored on the laptop;
  machine records in `runs/t4/rl1-t4-reader/machine-kaggle-4/`.
- **Data.** ablated and rules on (tuning-16), 2 repeats per arm, SC and V0 controls per session.
- **Result.** Controls as before: SC 0 of 16 ablated, SC and V0 16 of 16 with the rules on, no false
  positive. "Before" is the same arm in entries 12 to 14. Intervals resample the 16 cases.

  | Arm | Cases, before → now | True positives | False positives | Change in false positives per trial (95% CI) |
  | --- | --- | --- | --- | --- |
  | M1 v1, ablated | 1 → 1 of 32 | 6 → 4 | 36 → 24 | -0.38 (-0.84 to +0.03) |
  | M2 v1, ablated | 0 → 3 of 32 | 1 → 9 | 41 → 14 | -0.84 (-1.31 to -0.44) |
  | M1 v1, rules on | 9 → 23 of 32 | 41 → 41 | 37 → 9 | -0.88 (-1.22 to -0.56) |
  | M2 v1, rules on | 10 → 24 of 32 | 41 → 41 | 38 → 10 | -0.88 (-1.22 to -0.56) |

  Most of the drop is F05 and F14. Ablated, F07 is now the most common false positive (M1 9, M2 6),
  and M2 found F05 2, F14 2 and F04, F09, F10, F11 and F16 once each. With the rules on, repeats
  disagreed on 7 (M1) and 6 (M2) of 16 cases.
- **Decision.** Still not selected. The gate is 32 of 32 with no false positive, and with the rules on
  both arms add only errors: their true positives are the rules' own. Withdrawing the reading of
  entry 15 was right: the bug had made this model look much worse than it is.
- **Why F12 is still missed.** 0 of 2 in each ablated arm, which is one case. Its two pages that
  mention the extension were offered, but none of the 4 trials opened them. Over the 64 ablated
  trials the Retriever was offered 26 passages on average and opened 3; 8 trials opened none.
  So this run does not show whether the model can judge an F12 page, only that it rarely looks.
- **Not shown.** The four fixes ran together, so their separate effects are not known. The runs are
  seven weeks apart on the same kind of machine, and tuning-16 was used to develop these arms.
- **Next.** RL1 stage 3 asks the same 9B about one F12 page at a time, which removes the choice of
  page. In the pipeline, a reader should be given every PDF page instead of choosing.

### 19. RL1 stage 3: untrained models on one F12 page at a time (T4)
- **Question.** How well do untrained Qwen3.5 0.8B, 2B and 9B judge a single page, and does the 2B
  give both right and wrong replies often enough for GRPO (at least 30% of pages)?
- **Run.** Kaggle, Tesla T4, revision `36fa039`, finished on 2026-12-30. 0.8B and 2B: transformers
  5.27.1, torch 2.11.0, float32, one greedy reply and 8 at temperature 1 per page. 9B: the
  pipeline's Q8 file in llama-server, greedy only. One prompt for all (sha256 `2f37063d`). 3,800 of
  3,800 replies. The page data rebuilt to the same bytes on Linux. Replies:
  `docs/checkpoints/rl1/runs/stage3/`; scored on the laptop.
- **Data.** RL1 validation, 200 pages, 40 planted wordings. Test A and B not opened.
- **Result.** A fault counts only with a quote from the planted passage. Intervals resample wordings.

  | | Balanced accuracy (95% CI) | Faults found | False claims on harmless pages |
  | --- | --- | --- | --- |
  | F12 rule (no quote needed) | 0.525 (0.41 to 0.64) | 0.36 | 0.31 |
  | Word counts learned from training labels | 0.690 (0.55 to 0.82) | 0.60 | not measured |
  | 0.8B, greedy | 0.550 (0.44 to 0.67) | 0.54 | 0.34 |
  | 2B, greedy | 0.815 (0.72 to 0.90) | 0.85 | 0.22 |
  | 2B, mean of 8 samples | 0.612 (0.57 to 0.66) | 0.52 | 0.19 |
  | 9B, greedy | **0.955** (0.89 to 1.00) | 0.91 | **0.00** |

  9B against 2B: +0.14 (+0.05 to +0.23). 2B against word counts: +0.13 (0.00 to +0.25).
- **How the 2B fails.** Greedy replies are always valid, so its errors are reading errors: it claims
  65% of refused and 35% of requested extensions, sometimes while its own reason says there is none.
  Of the sampled replies 12% are invalid, mostly badly formed claims.
- **How the 9B fails.** 9 pages, two fault wordings. Its reasons treat hearsay or a pending circular
  as "not confirmed", though the prompt says hearsay counts.
- **Route.** By the plan, continue to GRPO: 88% of pages have both right and wrong samples (81%
  counting valid replies only), and greedy is below the 90% limit.
- **Stage 4's last check.** Mean reward of the untrained 2B: +0.63 greedy, +0.23 sampled. Cheats that
  ignore the meaning earn at most 0. Word counts learned from the labels earn +0.38: below greedy
  but above the sampled replies, so the check is met for greedy only.
- **Warning for GRPO.** Greedy is 20 points above the samples. Training can raise the sampled reward
  just by making the model less random. Progress must be judged on greedy accuracy.
- **What this means.** With entry 18: the 9B can judge an F12 page; in the pipeline it did not open it.
  Giving it every PDF page may fix F12 with no training. That has not been tested in the pipeline.
- **Not shown.** One fault type, 20 fault wordings by one author from a related model family. The 9B
  differs from the others in engine and precision as well as size.

### 20. RL1 part 1: the 9B reads every PDF page, in the pipeline: `rl1-t4-pages` (T4, cooperative isolation, s3)
- **Question.** Does the pipeline find F12 once code, not the model, chooses the pages (entry 18)?
- **Change.** New variant `PAGE_READER`: every PDF page in its own call, with the stage 3 prompt, then
  the existing quote check, fixed lookup and finding gate. Same 9B, Q8.
- **Run.** Kaggle, Tesla T4, revision `7e6be8d`, 2026-12-30. 214 of 214 trials, no restart. The 50
  new dossiers rebuilt to the same digests on Linux. Records: `docs/checkpoints/rl1/runs/stage5/pipeline/`;
  scored on the laptop. Pass mark fixed before the run (`PLAN.md`, part 1).
- **Result on the 50 new dossiers.** A fault counts only if the finding cites the page with the
  planted passage. Wilson 95% intervals.

  | | Faults found (of 20) | Harmless dossiers flagged (of 30) |
  | --- | --- | --- |
  | F12 rule alone | 8 | 7 |
  | Retriever and lookup (M1) | 2 (0.03 to 0.30) | 3 |
  | Page reader | **19** (0.76 to 0.99) | **0** (0 to 0.11) |
  | Page reader with the rules on | 19 | 7 |

- **Result on tuning-16, two repeats.** Rules off: the one F12 found in both repeats, no false finding
  of any family. Rules on: 32 of 32 trials correct with no false positive, but the reader proposed
  nothing there that the rules had not already found. The same arm of M1 scored 23 of 32 in entry 18.
- **Decision.** Pass mark met: 19 of 20 (needed 17), 0 of 30 (allowed 1), no false F12 on tuning-16.
- **Why it works.** The reader read every page of every dossier. The Retriever opened the page that
  mattered in 4 of 20 fault dossiers. The same model and the same finding gate were used.
- **The one miss** is a wording the 9B also missed in stage 3: "The circular is expected any day."
- **All 7 false flags with the rules on come from the F12 rule**, on near misses. The reader cannot
  take back a rule's finding. For F12, the reader alone is better than the rule or the two together.
- **Cost.** 6.8 model calls per dossier against 3.7 for the Retriever, but no slower: 87 s against
  107 s per trial, with 3 trials at a time.
- **Not shown.** F12 only. The 9B had already been scored on these wordings, so this tests the
  pipeline, not new language. Synthetic dossiers.

### 21. RL1 stage 5: GRPO by hand, and the smoke run (T4)
- **Question.** Does GRPO on the 2B run on a T4, how long does a step take, and does it survive a kill?
- **By hand.** One update worked out by hand agrees with TRL's: same advantages and loss, weights
  within 4e-9 (`experiments/rl_reader/grpo_by_hand.py`).
- **Run.** Same notebook as entry 20, on the second GPU. TRL 1.21.0, transformers 5.27.1, torch 2.11.0.
  4 pages with 8 replies each per step, LoRA rank 16, learning rate 5e-6. Records:
  `docs/checkpoints/rl1/runs/stage5/smoke/`.

  | | Steps | Seconds per step (median) | Peak memory |
  | --- | --- | --- | --- |
  | 0.8B fp16 | 20 | 64 | 5.9 GiB |
  | 0.8B float32 | 10 | 85 | 11.0 GiB |
  | 2B fp16 | 20, killed after 13 and resumed | 79 | 9.7 GiB |
  | 2B fp16 with `flash-linear-attention` | 10 | 75 | 9.7 GiB |
  | 2B float32 | 0 | out of memory at 8, 4 and 2 replies per part | - |

- **Restart: works.** The run went back to the checkpoint at step 12 and step 13 came out the same.
- **NaN: the check as written is not met.** In fp16 the gradient was NaN in 4 of the first 5 steps
  (0.8B: also step 16). This is loss scaling finding its range: those updates are skipped, and later
  losses and gradients are finite. So a 300-step run loses a few steps. Accepted, but watched.
- **fp16 is good enough for reading.** On 8 pages the 2B's greedy replies are the same in fp16 and
  float32, and the same alone and in a padded batch.
- **Batches.** Generating 8, 16 and 32 replies in fp16 took 12.5, 15.6 and 24.0 s.
- **Fast kernels: not worth it.** `causal_conv1d` did not build. The other saved about 5% per step,
  with only 10 steps to compare.
- **Warning: the model can learn to say nothing.** Mean over the first and second half of the steps:

  | | Right on fault pages | Right on harmless pages | Invalid replies |
  | --- | --- | --- | --- |
  | 0.8B fp16 | 0.19 → 0.05 | 0.51 → 0.94 | 0.40 → 0.06 |
  | 0.8B float32 | 0.14 → 0.05 | 0.56 → 0.83 | 0.34 → 0.14 |
  | 2B fp16 | 0.54 → 0.41 | 0.67 → 0.81 | 0.14 → 0.07 |
  | 2B fp16, fast kernels | 0.54 → 0.61 | 0.61 → 0.78 | 0.12 → 0.09 |

  In its last three steps the 0.8B gave every reply on a page the same reward, so its gradient was
  exactly 0: it cannot learn its way out. "Nothing found" is the easiest valid reply, and it is right
  on half the pages. For the 2B the sign is weak: few pages, different ones in each half, and the
  second run disagrees. Stage 7 must check faults found on validation at every checkpoint.
- **The 9B on the 960 training pages (for stage 6).** 908 accepted (0.946): 448 of 480 faults found,
  20 of 480 harmless pages with a false claim, all about another year's extension. The other 52 pages
  get label-based answers.
- **Budget for stage 7.** 300 steps at 79 s is 6.6 h, plus checks at each checkpoint. Kaggle counted
  this two-GPU notebook of 3.0 h as 3.0 h of quota, so two training runs side by side cost the same
  as one. 22.5 h are left until 2 January.
- **Not shown.** Nothing here says GRPO improves the model. 20 steps are far too few.
