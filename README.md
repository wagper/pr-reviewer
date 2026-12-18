# pr-reviewer

An AI code review system for pull requests at platform scale.

See [ADR-0002](docs/ADRs/adr-0002-ai-code-review-system.md) for the full
design, or [docs/ADRs/](docs/ADRs/) for short, single-topic summaries.

## Status

The design is accepted and implementation has just started. Today it is a
command-line tool that reviews a diff with a local model and prints the
findings. It never posts to GitHub. Findings about lines that aren't in the
diff are dropped and counted. Expect many wrong findings from small models
such as `gemma3`.

## Usage

Needs [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com) running.

```bash
ollama pull gemma3

# Review a public GitHub PR
uv run pr-reviewer review-pr https://github.com/owner/repo/pull/123

# Review a local diff
git diff > my.diff
uv run pr-reviewer review-file my.diff
```

### Settings

Put any of these in a `pr-reviewer.toml` file in the folder you run from, or
pass another file with `--config`. These are the defaults:

```toml
model = "gemma3"
ollama_url = "http://localhost:11434"
context_tokens = 32768      # shared by the diff and the answer
max_answer_tokens = 4096
timeout_seconds = 600
```

`--model <name>` overrides the file for a single run.

### Saved runs

Every review, including a failed one, is saved to `runs/` in the current
folder. A run holds the diff, the PR's commits, exactly what the model was
sent, the model's digest, the settings, the raw answer, and timing. `runs/`
ignores itself in git, because it holds other people's code.

```bash
# Repeat a saved run with its own diff, prompt, and settings
uv run pr-reviewer rerun runs/<id>.json
```

`review-pr` uses GitHub's API, which allows 60 requests an hour without a
token (each review uses two). Set `GITHUB_TOKEN` for more, or for private
repos.

## Development

```bash
uv run pytest
uv run mypy src
```

## Approach

- Start with one generalist reviewer agent inside a deterministic shell
  (ingestion, triage, context, verification, policy gate, publishing).
- Add specialist reviewers only where measurement shows they earn their cost.
- Configurable preferences, non-configurable safety guardrails.
- Phased rollout: shadow → opt-in advisory → default-on → blocking, each
  gated by pre-declared metrics.
