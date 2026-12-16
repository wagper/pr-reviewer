# ADR-0002.05: Handle constant pushes; merged code is reviewed or visibly stale

- **Status:** Accepted
- **Deciders:** Wagner Pereira
- **Derived from:** ADR-0002 v3, §5.1 and §5.8. ADR-0002 wins if they differ.

## Context

Agents push often. If every push starts a review and cancels the last
one, we pay for work that never finishes: tokens already generated are
spent, cancellation is not instant, and constant restarting can starve
a review from ever completing. The most active PRs are exactly the
ones most likely to merge on a stale review.

## Decision

- **Wait for stability before expensive work.** Cheap, cacheable steps
  (checks, triage, indexing) may run on every push. Model judgement
  waits for a quiet period, ready-for-review, CI completion, or an
  explicit human request — a human request never waits.
- **Only head changes supersede work.** Base-branch changes never
  cancel an in-flight review. The review posts labelled with the base
  it used, a base-delta check is queued, and the merge-time rule below
  covers the gap.
- **Reuse work.** Results are cached per file/hunk, keyed by content,
  context, model version, tenant, and audience. Dependency or config
  changes invalidate what they touch, and a final cross-file pass runs
  before posting regardless of cache.
- **Only the latest generation may post.** Older work checks a
  generation counter before each expensive step and stops.
- **Merge-time rule:** the code that merges has either been reviewed
  (a delta review of the final change is enough) or carries a visible
  stale-review status. Whether staleness blocks the merge is policy;
  that it is visible is not optional. A last-minute push touching
  code, config, or instructions is never "trivial".

Waste is measured: tokens spent on superseded generations, paired
with time-to-first-useful-finding, so we cannot game either number
alone.

## Consequences

First comments may arrive later on fast-moving PRs, in exchange for
far less wasted compute and a review that actually finishes. Stale
status will sometimes annoy people; that annoyance is the point.

## Revisit when

Push patterns change, or the waste/latency pair shows the debounce
window is wrong for a class of PRs.

Full details: ADR-0002 §5.1, §5.8.
