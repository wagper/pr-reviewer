# AGENTS.md

## Plan

[docs/PLAN.md](docs/PLAN.md) holds the build order, progress, and how the
work is split. Read it when asked to continue or pick the next step.

Write every part of a step yourself, including the part marked **Core
logic**. When handing the work over, say where that part is, because it is
what the user should review most closely.

## Decisions

[ADR-0002](docs/ADRs/adr-0002-ai-code-review-system.md) is the source of
truth for how reviews behave. Check it before changing review behaviour.
To change a decision, edit ADR-0002 first, then the short ADR derived from
it, in the same change.

## Where code goes

- Model providers go in `clients/` and diff sources in `sources/`.
  `reviewer.py` depends only on their protocols. `cli.py` is the only place
  that picks concrete ones.
- New entry points are subcommands in `cli.py`, so the prompt, coverage, and
  output stay shared.
- Expected failures raise `PRReviewerError`. The CLI prints its message
  without a traceback.

## Guarantees

- **Read-only:** the tool fetches from GitHub and prints locally. Anything
  that posts to GitHub needs the user's explicit go-ahead first.
- **Disclosed coverage:** every review names the files it skipped. When a
  diff doesn't fit, a client raises `ContextWindowExceededError`. Ollama
  drops the excess and returns 200 unless told otherwise, so try an oversized
  diff on any new provider.

## Findings are claims

Check each review finding against the code before acting on it, whether it
came from a model or a person. Apply the ones that hold up, and push back on
the rest with evidence.

## Done means

`uv run pytest` and `uv run mypy src` pass, and both `review-file` and
`review-pr` have been run against a real model. The code names no model;
[examples/local-test.toml](examples/local-test.toml) has the one used for
local runs. The tests use canned
responses, so only a real run shows that a provider still behaves that way.
