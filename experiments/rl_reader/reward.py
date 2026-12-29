"""The reward GRPO trains on: the table in PLAN.md, stage 4. Change it only with a logged reason."""

from collections.abc import Callable, Collection

from experiments.rl_reader.judge import Outcome, correct, judge

ON_FAULT: dict[Outcome, float] = {
    "RIGHT_QUOTE": 1.0,
    "WRONG_QUOTE": 0.3,
    "NOTHING": -1.0,
    "INVALID": -1.0,
}
ON_HARMLESS: dict[Outcome, float] = {
    "RIGHT_QUOTE": -1.0,  # it quotes the near miss, which is still a false claim
    "WRONG_QUOTE": -1.0,
    "NOTHING": 1.0,
    "INVALID": -1.0,
}


def reward(row: dict, outcome: Outcome) -> float:
    return (ON_FAULT if row["truth"]["fault"] else ON_HARMLESS)[outcome]


def stopped(ids: list[int], end: int, special: Collection[int]) -> bool:
    """The reply ends with the end-of-turn token and holds no other control token.

    TRL removes control tokens from the text it hands over, so only the ids can show them.
    """
    return bool(ids) and ids[-1] == end and not set(ids[:-1]) & set(special)


def trl_reward(end: int, special: Collection[int]) -> Callable[..., list[float]]:
    """A reward function for `GRPOTrainer`. The dataset's columns are prompt, page and truth.

    TRL gives the model only `prompt`; `page` and `truth` come here.
    """
    special = frozenset(special)

    def reader_reward(completions, completion_ids, page, truth, log_metric=None, **_):
        rows = [{"page": p, "truth": t} for p, t in zip(page, truth, strict=True)]
        outcomes = [
            judge(row, text, stopped(list(ids), end, special))
            for row, text, ids in zip(rows, completions, completion_ids, strict=True)
        ]
        if log_metric is not None:
            # A rising reward must be explained by these, or it is being gamed.
            sides = {"fault": [], "harmless": []}
            for row, outcome in zip(rows, outcomes, strict=True):
                sides["fault" if row["truth"]["fault"] else "harmless"].append((row, outcome))
            for side, pairs in sides.items():
                if pairs:
                    right = sum(correct(row, outcome) for row, outcome in pairs)
                    log_metric(f"reader/{side}_right", right / len(pairs))
            log_metric("reader/invalid", outcomes.count("INVALID") / len(outcomes))
        return [reward(row, outcome) for row, outcome in zip(rows, outcomes, strict=True)]

    return reader_reward
