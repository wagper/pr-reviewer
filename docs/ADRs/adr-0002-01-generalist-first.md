# ADR-0002.01: Start with one generalist reviewer

- **Status:** Proposed
- **Deciders:** Wagner Pereira
- **Derived from:** ADR-0002 v3, §3–§4. ADR-0002 wins if they differ.

## Context

We need an AI code reviewer that works at platform scale. The obvious
design is a pipeline of specialist reviewers — one for security, one
for concurrency, one for correctness, and so on. But nobody has shown
that specialists beat one good generalist inside the same supporting
system. Building the pipeline first would spend the most effort on the
least proven part.

## Decision

Build one generalist reviewer first, inside a deterministic shell
(see ADR-0002.02). Add a specialist only when a measured comparison
shows it earns its cost.

A specialist stays only if it gives at least 5 points more
severity-weighted recall in its category, or 5 points more precision
at the same recall, at no more than twice the cost for the PRs it
touches. The comparison must have enough data to mean something;
rare, serious categories are not removed just for lack of data.

We re-ask this question at every model generation. A better model may
make specialists pointless, or make them worthwhile.

## Consequences

We build less, sooner. We must invest in measurement instead, because
the decision now depends on comparisons we actually run. The
generalist may miss things a specialist would catch in narrow areas;
that risk is accepted until data says otherwise.

## Revisit when

A specialist clears the bar above, a new model generation lands, or
evidence like the Freehand results suggests the harness itself should
decide less.

Full details: ADR-0002 §3–§4.
