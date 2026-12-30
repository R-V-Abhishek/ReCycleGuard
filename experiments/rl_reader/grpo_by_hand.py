"""One GRPO update worked out by hand, next to the one TRL makes. For learning, on a CPU.

    uv run --no-project --python 3.12 --with trl==1.21.0 --with transformers==5.27.1 --with peft \
        --with pydantic python -m experiments.rl_reader.grpo_by_hand

The model is tiny and random, so its replies are noise. That does not matter: the arithmetic is
the same for any model. The reward here is made up, the share of a reply's tokens with an even id,
because a random model never earns anything from the real one.

The idea in four lines:
1. Ask the same question several times and reward every reply.
2. Compare each reply with the group's average. This difference is its advantage.
3. Push up the probability of every token in a better-than-average reply, and push down the rest.
4. A group whose replies all earn the same teaches nothing: every advantage is 0.
"""

import tempfile

import torch
from datasets import Dataset
from transformers import AutoConfig, AutoModelForCausalLM, AutoTokenizer
from trl import GRPOConfig, GRPOTrainer

REPO, REVISION = "Qwen/Qwen3.5-0.8B", "2fc06364715b967f1860aea9cf38778875588b17"
REPLIES, TOKENS = 4, 6


def tiny_model():
    """Qwen3.5's own architecture, both kinds of layer, with very few and random numbers."""
    config = AutoConfig.from_pretrained(REPO, revision=REVISION).get_text_config()
    small = {
        "hidden_size": 32,
        "intermediate_size": 64,
        "num_hidden_layers": 4,
        "num_attention_heads": 2,
        "num_key_value_heads": 1,
        "head_dim": 16,
        "linear_num_key_heads": 2,
        "linear_num_value_heads": 2,
        "linear_key_head_dim": 16,
        "linear_value_head_dim": 16,
        "layer_types": config.layer_types[:4],
    }
    for name, value in small.items():
        setattr(config, name, value)
    torch.manual_seed(0)
    return AutoModelForCausalLM.from_config(config, dtype=torch.float32)


def even_share(completion_ids, **_):
    return [sum(token % 2 == 0 for token in ids) / len(ids) for ids in completion_ids]


class Watched(GRPOTrainer):
    """TRL's trainer, unchanged, but it keeps what went into the first loss and what came out."""

    seen = None

    def _compute_loss(self, model, inputs):
        loss = super()._compute_loss(model, inputs)
        if self.seen is None:
            self.seen = {
                "inputs": {k: v.clone() for k, v in inputs.items() if torch.is_tensor(v)},
                "loss": loss.detach().clone(),
                "weights": {k: v.detach().clone() for k, v in model.state_dict().items()},
            }
        return loss


def log_probability(model, inputs):
    """How likely the model found each token of each reply, as a logarithm."""
    whole = torch.cat([inputs["prompt_ids"], inputs["completion_ids"]], dim=1)
    seen = torch.cat([inputs["prompt_mask"], inputs["completion_mask"]], dim=1)
    logits = model(input_ids=whole, attention_mask=seen).logits
    start = inputs["prompt_ids"].shape[1]
    # The token at place n is predicted by the output at place n - 1.
    predicted = logits[:, start - 1 : -1].log_softmax(-1)
    return predicted.gather(-1, inputs["completion_ids"].unsqueeze(-1)).squeeze(-1)


def by_hand(model, inputs, rewards):
    """Advantages, loss, and the log-probabilities the gradient flows through."""
    rewards = torch.tensor(rewards)
    advantages = (rewards - rewards.mean()) / (rewards.std() + 1e-4)
    mask = inputs["completion_mask"]
    now = log_probability(model, inputs)
    # The ratio of new to old probability. Before the first update both are the same model, so it
    # is 1 everywhere, but its slope is the slope of the log-probability. That slope is the lesson.
    ratio = (now - now.detach()).exp()
    clipped = ratio.clamp(0.8, 1.2)  # a reply cannot be pushed far in one update
    gain = torch.min(ratio * advantages[:, None], clipped * advantages[:, None])
    return advantages, -(gain * mask).sum() / mask.sum(), now


def main() -> dict[str, float]:
    tokenizer = AutoTokenizer.from_pretrained(REPO, revision=REVISION)
    model = tiny_model()
    with tempfile.TemporaryDirectory() as folder:
        trainer = Watched(
            model=model,
            reward_funcs=even_share,
            args=GRPOConfig(
                output_dir=folder,
                per_device_train_batch_size=REPLIES,
                num_generations=REPLIES,
                max_completion_length=TOKENS,
                max_steps=1,
                learning_rate=1e-2,
                optim="sgd",
                max_grad_norm=0.0,  # no clipping, so the step is the plain gradient
                bf16=False,
                use_cpu=True,
                report_to="none",
                seed=2,
                gradient_checkpointing=False,
            ),
            train_dataset=Dataset.from_list([{"prompt": "Has the last date moved?"}] * 4),
            processing_class=tokenizer,
        )
        trainer.train()
    seen, inputs = trainer.seen, trainer.seen["inputs"]
    after = {k: v.detach().clone() for k, v in trainer.model.state_dict().items()}

    fresh = tiny_model()
    fresh.load_state_dict(seen["weights"])
    kept = [
        [t for t, m in zip(ids, mask, strict=True) if m]
        for ids, mask in zip(
            inputs["completion_ids"].tolist(), inputs["completion_mask"].tolist(), strict=True
        )
    ]
    rewards = even_share(kept)
    advantages, loss, before = by_hand(fresh, inputs, rewards)
    loss.backward()
    with torch.no_grad():
        for value in fresh.parameters():
            if value.grad is not None:
                value -= 1e-2 * value.grad  # plain gradient descent, as TRL was told to use
    mine = fresh.state_dict()
    with torch.no_grad():
        moved = ((log_probability(fresh, inputs) - before) * inputs["completion_mask"]).sum(1)

    print("reply  reward  advantage (hand)  advantage (TRL)  change in log-probability")
    for n, reward in enumerate(rewards):
        print(
            f"{n:5}  {reward:6.2f}  {advantages[n]:16.4f}  {inputs['advantages'][n]:15.4f}"
            f"  {moved[n]:+.4f}"
        )
    print(f"\nloss by hand {loss.item():.6f}, loss in TRL {seen['loss'].item():.6f}")
    changed = max((after[k] - seen["weights"][k]).abs().max().item() for k in after)
    apart = max((after[k] - mine[k]).abs().max().item() for k in after)
    print(f"largest change to a weight {changed:.2e}; largest difference from TRL's {apart:.2e}")
    return {
        "advantage": (advantages - inputs["advantages"]).abs().max().item(),
        "loss": abs(loss.item() - seen["loss"].item()),
        "changed": changed,
        "apart": apart,
        "agrees": torch.corrcoef(torch.stack([advantages, moved]))[0, 1].item(),
    }


if __name__ == "__main__":
    found = main()
    print({key: f"{value:.2e}" for key, value in found.items()})
    if found["advantage"] > 1e-4 or found["loss"] > 1e-4 or found["apart"] > found["changed"] / 50:
        raise SystemExit("the hand calculation and TRL disagree")
    print("The hand calculation and TRL agree.")
