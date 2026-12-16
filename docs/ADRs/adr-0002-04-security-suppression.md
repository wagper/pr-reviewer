# ADR-0002.04: Security is mainly about suppressed findings

- **Status:** Proposed
- **Deciders:** Wagner Pereira
- **Derived from:** ADR-0002 v3, §9 and §6. ADR-0002 wins if they differ.

## Context

The reviewer reads untrusted content: code, comments, PR descriptions,
instruction files. The obvious attack is making the reviewer *do*
something. The profitable attack is making it *stay silent* — for
example, a comment claiming the code was already audited — ideally
while the coverage statement makes the PR look vetted.

## Decision

Defend against suppression first, action second.

- Red-team tests specifically try to suppress findings with injected
  text. The suppression rate is a release-gating metric.
- The model's tools are read-only, allowlisted, and audience-scoped.
  External tools sit behind a firewall.
- Context and memory are audience-scoped: a comment can only use
  material its readers may see.
- Reviewer comments cannot embed arbitrary markdown, images, or links
  that could leak data or impersonate a human or CI.
- Secrets are redacted from context. Caches are separated by tenant
  and audience. Fork PRs get no base-repo secrets and cannot write to
  reviewer memory.
- Instruction files from the PR branch are untrusted (see
  ADR-0002.03); fork PRs always use base-branch instructions.

Reliability basics are part of the same promise: async processing,
fairness between orgs, timeouts, provider failover, labelled partial
reviews instead of silent timeouts, and a kill switch.

## Consequences

We need a standing red-team eval set and must treat suppression rate
like an outage metric. Some legitimate context will be withheld from
some reviews; that is the price of not leaking.

## Revisit when

A new tool, surface, or memory feature widens what the reviewer can
see or say.

Full details: ADR-0002 §9, §6.
