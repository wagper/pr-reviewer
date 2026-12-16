# ADR-0002.10: Prove it with numbers, in phases

- **Status:** Accepted
- **Deciders:** Wagner Pereira
- **Derived from:** ADR-0002 v3, §4, §7–§8, §10, §12. ADR-0002 wins if they differ.

## Context

Review quality is hard to define and no single number settles whether
reviews got better. A noisy reviewer gets muted; a silent one creates
false assurance; an expensive one does not survive platform scale.
Without stated hypotheses and kill criteria, every design argument is
unfalsifiable.

## Decision

**State hypotheses with thresholds, and let them gate rollout.**
Current proposals, for Deciders to ratify after baseline measurement:

- **H1:** at least 70% of PRs route below the expensive tier, while
  triage still catches at least 95% of high-severity-relevant PRs.
- **H2:** specialists survive only on measured gain (ADR-0002.01).
- **H3:** high-severity recall, measured end to end on real
  adjudicated PRs, at least matches human reviewers on the same set,
  at precision of at least 50%. Seeded bugs cannot validate this.
- **H4:** wasted tokens from superseded reviews stay under 15%,
  *and* time-to-first-useful-finding meets its target. Either alone
  is gameable.
- **H5:** re-running on an unchanged PR agrees with itself at least
  85% of the time, measured on raw output so the metric is not
  circular.

**Measure honestly.** Calibration is fitted from labelled outcomes,
not taken from the model's self-reported confidence. Coverage is
reported in a neutral check run — silence never reads as approval.
Acceptance rate is a guardrail, never the target. Every target metric
has a paired counter-metric. Costs are budgeted on tail cost, not
averages, and reported per severity-weighted accepted finding.

**Roll out in phases:** measure baselines → shadow mode (nothing
posts) → opt-in advisory → default-on advisory → blocking/approval
for narrow verified categories only, each behind its own gate. Some
categories may legitimately never block. Deciders must also price a
severity-weighted true positive; until then, cost claims are curves,
not verdicts.

## Consequences

Slower to launch, harder to fool ourselves. Baseline measurement is
real work that must happen before thresholds mean anything.

## Revisit when

Phase-0 baselines land and thresholds can be set from data instead of
proposed.

Full details: ADR-0002 §4, §7–§8, §10, §12.
