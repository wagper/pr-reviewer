# ADR-0002.08: Verify selectively; "verified" never means "safe"

- **Status:** Proposed
- **Deciders:** Wagner Pereira
- **Derived from:** ADR-0002 v3, §5.6. ADR-0002 wins if they differ.

## Context

A reviewer that posts ungrounded findings gets muted. Verification —
checking a finding before posting — helps, but a verifier has its own
blind spots, can kill true findings, and verifying everything costs
as much as reviewing. Suggested patches raise the stakes further: a
patch that applies and passes tests can still be a backdoor.

## Decision

- **Verify selectively, and measure the verifier.** Deterministic
  checks first (is the code reachable, already guarded, already
  tested, does the patch apply). Model verification for
  low-confidence, high-impact claims. The verifier's own precision
  and recall are tracked like any other component.
- **Disagreement on a serious finding downgrades it to a question,**
  not deletion. High-severity questions are exempt from comment caps
  and budgets; lower-severity questions are rationed so they do not
  become noise in a softer voice.
- **Patches run in a sandbox built for it:** repo-defined setup steps
  on firewalled runners, dependency cache/proxy with allowlisted
  registries, no secrets, strict resource limits. Setup steps are
  untrusted code, read from base. Runner minutes count in the cost
  model.
- **Labels say what was actually established.** "Verified" means
  "applies and tests pass" — never "safe". Unverified suggestions are
  labelled unverified. One-click-apply is only for machine-verified
  patches, and security patches always need human scrutiny.

Expect only a minority of suggestions to qualify as machine-verified.
Measure that rate before investing more.

## Consequences

Patch infrastructure is real work, not a footnote. In return, posted
findings are grounded, and nobody mistakes a passing patch for a safe
one.

## Revisit when

The patch-qualification rate is known, or verification cost per false
positive removed stops beating its cost per true finding killed.

Full details: ADR-0002 §5.6.
