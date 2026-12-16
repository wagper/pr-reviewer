# ADR-0002.06: Triage routine PRs cheaply, and audit what was skipped

- **Status:** Accepted
- **Deciders:** Wagner Pereira
- **Derived from:** ADR-0002 v3, §5.2. ADR-0002 wins if they differ.

## Context

Most PRs are routine; a small share carries most of the risk. Running
the most expensive review on everything is unaffordable. But a router
that quietly sends a dangerous PR to a cheap tier is worse than no
router, and any router can be gamed by splitting a risky change into
harmless-looking pieces.

## Decision

Route in two steps:

1. **Deterministic features first:** paths touched (high-risk,
   decision docs, generated/vendored), diff size, file types, author
   type, CI status, whether enforcement-steering files changed.
2. **A small model second,** only for the remaining judgement: how
   risky does this change look? It outputs a calibrated risk score,
   not a free-form decision.

Triage is biased toward reviewing too much. Missing a dangerous PR
costs far more than over-reviewing a routine one.

Anti-gaming: risk adds up across linked and stacked PRs, across the
same session or branch lineage, and against the base branch.
Splitting a change must not reduce total scrutiny.

Docs are not one category. Decision docs (ADRs, specs, contracts,
policies) are high-signal. READMEs and changelogs get summary-level
review. Typos and generated files may be skipped, with disclosure.
Docs that act as code — workflows, config, CODEOWNERS, instruction
files — get full review.

The funnel audits itself: PRs near routing thresholds, high-risk
paths routed cheap, and agent-authored PRs are sampled for deep
review, so we measure what triage misses instead of assuming.

## Consequences

We save most of the cost on routine PRs and spend some of the savings
on auditing the router. Thresholds need calibration and will be wrong
at first; the audit is how we find out.

## Revisit when

The audit shows triage recall on high-severity-relevant PRs below its
floor, or routing patterns shift (new author types, new repo shapes).

Full details: ADR-0002 §5.2, §10.
