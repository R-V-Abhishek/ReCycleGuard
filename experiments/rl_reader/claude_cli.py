"""One isolated Claude call: no tools, no project files, no settings, no saved session."""

import json
import subprocess
import tempfile


def ask(model: str, system: str, prompt: str, schema: dict) -> dict:
    """The reply as `schema`. Fails unless `model` itself, and no fallback, wrote it."""
    with tempfile.TemporaryDirectory() as empty:
        done = subprocess.run(
            [
                *("claude", "-p", "--model", model, "--restricted", "--strict-mcp-config"),
                *("--tools", "", "--disable-slash-commands", "--no-session-persistence"),
                *("--output-format", "json", "--system-prompt", system),
                *("--json-schema", json.dumps(schema)),
            ],
            input=prompt,
            capture_output=True,
            text=True,
            cwd=empty,
            timeout=300,
        )
    if done.returncode:
        raise RuntimeError(
            f"claude exited {done.returncode}: {(done.stderr or done.stdout)[-400:]}"
        )
    reply = json.loads(done.stdout)
    if reply["is_error"] or not reply.get("structured_output"):
        raise RuntimeError(f"no usable reply: {str(reply.get('result'))[:200]}")
    wrote = max(reply["modelUsage"], key=lambda name: reply["modelUsage"][name]["outputTokens"])
    if not wrote.startswith(model):
        raise RuntimeError(f"asked for {model}, but {wrote} replied")
    return reply["structured_output"]
