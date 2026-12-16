# pr-reviewer

An AI code review system for pull requests at platform scale.

Design is in progress — see [docs/ADRs/adr-0002-ai-code-review-system.md](docs/ADRs/adr-0002-ai-code-review-system.md)
for the full decision record, or [docs/ADRs/](docs/ADRs/) for short,
single-topic summaries.

## Status

Proposed design, no implementation yet.

## Approach

- Start with one generalist reviewer agent inside a deterministic shell
  (ingestion, triage, context, verification, policy gate, publishing).
- Add specialist reviewers only where measurement shows they earn their cost.
- Configurable preferences, non-configurable safety guardrails.
- Phased rollout: shadow → opt-in advisory → default-on → blocking, each
  gated by pre-declared metrics.
