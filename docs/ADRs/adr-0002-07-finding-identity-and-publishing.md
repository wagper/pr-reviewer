# ADR-0002.07: A finding keeps its identity; publishing is safe to repeat

- **Status:** Accepted
- **Deciders:** Wagner Pereira
- **Derived from:** ADR-0002 v3, §5.7–§5.8. ADR-0002 wins if they differ.

## Context

Reviews re-run as PRs change. Without stable identity, the same issue
is posted again after every rebase, dismissed findings come back, and
findings flap — appear, vanish on unchanged code, return. Flapping
destroys trust faster than missing a bug.

## Decision

- **Identity is anchored to the root cause,** not the line number: a
  fingerprint of repository, code anchor (symbol or normalised span),
  and a hash of the code the finding cites — never the model's
  wording, which changes between runs. Category is not part of the exact key, because the
  model flips categories between runs; it only helps fuzzy matching.
  Two different issues at the same place must not collapse into one.
- **Findings on unchanged code are sticky.** They persist across
  re-runs unless the code, its dependencies, or governing config
  changed. The model, its version, and the prompt count as governing
  config, so a finding never carries into another model's review.
- **Deduplication is careful.** Matching against the reviewer's own
  past findings is exact-then-fuzzy. Matching against human comments
  uses a higher bar — suppressing a finding because a human vaguely
  mentioned the area loses real bugs.
- **Publishing is idempotent.** A reserve-then-post ledger keyed by
  each stored finding's own ID means retries never double-post. Not
  the fingerprint: two distinct findings can share one. Fixed comments are
  resolved; dismissed findings are not re-raised unchanged.
- **Caps never bury serious findings.** The comment cap scales with
  PR size and risk, cuts low-severity items first, and never cuts
  high-severity findings or high-severity questions. Overflow is
  summarised, and huge PRs get named partial coverage — silent
  truncation is prohibited.
- **Policy beats score.** Permissions, audience, opt-outs, and
  severity floors are rechecked in code at publish time.

## Consequences

We must build and measure the matching itself — its precision and
recall on labelled pairs. Identity decisions are logged so mistakes
can be audited instead of argued about.

## Revisit when

Match quality measurably costs more (duplicates or suppressed distinct
findings) than flapping did.

Full details: ADR-0002 §5.7–§5.8.
