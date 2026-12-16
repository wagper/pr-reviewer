# ADR-0002.09: Agent-written PRs get different treatment

- **Status:** Accepted
- **Deciders:** Wagner Pereira
- **Derived from:** ADR-0002 v3, §5.9. ADR-0002 wins if they differ.

## Context

Agent-authored PRs are the motivating case, and they behave
differently. The author and reviewer may share a model family, and
therefore blind spots. Agents tend to act on findings instead of
pushing back, so a false positive becomes a code change. And a
review-fix loop can run forever, tuning the code to please the
reviewer rather than to be correct.

## Decision

- **Keep reviewer and author independent** where feasible, and measure
  recall separately by author model, so correlated blind spots are
  visible instead of averaged away.
- **Send agents fewer, stronger findings.** Higher evidence bar,
  machine-actionable, not more comments.
- **Cap the loop.** Review-fix rounds are limited; the severity floor
  rises each round; no new low-severity findings after round two. If
  it does not converge, escalate to a human with a summary — never
  silently turn review off.
- **Pre-human loop, with independence at the end.** The authoring
  agent may fix findings before a human is requested, and the human
  sees the loop transcript. But the final pass uses a different model
  or prompt plus deterministic checks, recall is measured specifically
  on looped PRs, and humans can see which pass produced which finding.
- **Never send an agent an uncertain serious finding as a question.**
  An agent answers a question by changing code. Those go to the human.

## Consequences

More machinery: author-model tracking, loop state, pass provenance.
In return, human reviewers see agent PRs that have already survived a
bounded, honest first pass.

## Revisit when

Loop convergence data shows the caps are wrong, or author/reviewer
independence stops being achievable in practice.

Full details: ADR-0002 §5.9.
