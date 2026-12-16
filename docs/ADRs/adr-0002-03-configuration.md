# ADR-0002.03: Preferences are configurable, guarantees are not

- **Status:** Accepted
- **Deciders:** Wagner Pereira
- **Derived from:** ADR-0002 v3, §6. ADR-0002 wins if they differ.

## Context

Repositories genuinely differ: how noisy review should be, what to
focus on, how much to spend. But some settings are safety properties.
If the author of a PR can weaken the review of their own PR, the
review means nothing.

## Decision

Most behaviour is configurable. Guarantees are not. One rule decides
where each setting is read from:

**Anything that can reduce scrutiny comes from the base branch or
rulesets. The PR's own branch can only add scrutiny.**

In practice:

- Preferences — comment cap, tone, focus, summary — can be set in the
  repo or PR, within platform limits.
- Guardrails — high-risk paths, what counts as generated code,
  severity floors, effort minimums, blocking — come from base or
  rulesets. Changes take effect after merge, not in the PR that makes
  them.
- Permissions, secret redaction, injection defence, deduplication,
  and rate limits are not configurable at all.
- Instruction files are read from the PR branch so they can be tested
  in the PR, but they are untrusted input. A PR that changes them is
  reviewed under both old and new instructions, and findings the new
  instructions suppress are labelled as such.
- ADR status and CODEOWNERS are read from base. Marking an ADR
  "Superseded" in the PR it inconveniences changes nothing for that PR.
- A budget limit must never quietly weaken a safety rule. If the
  budget cannot cover the required review, the review waits or posts
  labelled partial coverage.

Settings resolve in layers: platform, org, repo, PR. Preferences:
most specific wins. Guardrails: most protective wins. Offer presets
first (quiet / balanced / thorough), knobs second. The exact settings
used are recorded with every review.

## Consequences

More design work per setting: each knob needs a class and a source.
In return, teams get control without being able to switch off their
own oversight.

## Revisit when

A new setting does not fit the rule, or teams consistently need a
preference the guardrails block.

Full details: ADR-0002 §6.
