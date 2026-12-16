# ADR-0002.02: The shell owns guarantees, the model owns judgement

- **Status:** Proposed
- **Deciders:** Wagner Pereira
- **Derived from:** ADR-0002 v3, §5, §5.3, §5.5. ADR-0002 wins if they differ.

## Context

A model is good at judging code and bad at keeping promises. It cannot
guarantee it will not post the same comment twice, stay inside a
budget, respect permissions, or review the exact code that merges.
Those promises have to be kept by ordinary code.

## Decision

Split the system in two:

- **The shell** — ordinary deterministic code — owns everything that
  must be guaranteed: receiving PR events, deciding when to review,
  routing, gathering context, checking findings, ranking, the policy
  gate, posting comments exactly once, and recording feedback.
- **The model** owns judgement: reading the change and proposing
  findings.

Findings are structured data — file, lines, category, severity,
confidence, evidence, suggested fix. Free-form prose from the model is
rejected. Deterministic analysers and CI results are used first and
never re-reported.

Context given to the model is audience-scoped: a comment must never
reveal context that its readers could not already see. If context is
partial, the review says so.

## Consequences

The shell is the durable architecture; models and prompts can change
inside it. We pay for building the shell up front. In return, cost,
safety, and reliability rules hold no matter which model runs.

## Revisit when

Models become reliable enough that some shell guarantee can be
delegated — proven by measurement, not assumed.

Full details: ADR-0002 §5, §5.3, §5.5.
