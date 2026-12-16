# pr-reviewer

An AI code review system for pull requests at platform scale.

See [ADR-0002](docs/ADRs/adr-0002-ai-code-review-system.md) for the full
design, or [docs/ADRs/](docs/ADRs/) for short, single-topic summaries.

## Status

The design is accepted and implementation has just started. Today it is a
command-line tool that reviews a diff with a local model and prints the
findings. It never posts to GitHub. Expect many wrong findings from small
models such as `gemma3`.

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

Add `--model <name>` to use another Ollama model.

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
