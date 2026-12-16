# ADR-0002, in small pieces

These are short, plain-language versions of the decisions in
[ADR-0002: AI Code Review at Platform Scale](../adr-0002-ai-code-review-system.md).
They exist so a human can read one decision at a time.

## The rule

**ADR-0002 wins.** It is the source of truth. These small ADRs are
derived views, not independent decisions.

- A decision change is made in ADR-0002 first, then propagated here,
  in the same change.
- Wording can be clarified here. What a small ADR *decides* cannot
  change here.
- Each small ADR says which version and sections of ADR-0002 it was
  derived from. If that version is behind, the small ADR is stale.

## The pieces

| # | Decision | Derived from |
| --- | --- | --- |
| [01](adr-0002-01-generalist-first.md) | Start with one generalist reviewer. Specialists must earn their place. | §3–§4 |
| [02](adr-0002-02-shell-owns-guarantees.md) | The system shell owns guarantees. The model owns judgement. | §5, §5.3, §5.5 |
| [03](adr-0002-03-configuration.md) | Preferences are configurable. Guarantees are not. | §6 |
| [04](adr-0002-04-security-suppression.md) | Security is mainly about stopping findings from being suppressed. | §9, §6 |
| [05](adr-0002-05-churn-and-merge-time.md) | Handle constant pushes without wasting compute. Merged code is reviewed or visibly stale. | §5.1, §5.8 |
| [06](adr-0002-06-triage.md) | Send routine PRs to cheap tiers, but bias toward reviewing too much, and audit what was skipped. | §5.2 |
| [07](adr-0002-07-finding-identity-and-publishing.md) | A finding keeps its identity across pushes. Publishing is safe to repeat. | §5.7–§5.8 |
| [08](adr-0002-08-verification-and-patches.md) | Verify findings selectively. "Verified patch" never means "safe". | §5.6 |
| [09](adr-0002-09-agent-authored-prs.md) | PRs written by agents get different treatment from PRs written by people. | §5.9 |
| [10](adr-0002-10-evaluation-and-rollout.md) | Prove it with numbers, in phases. No phase advances on a feeling. | §4, §7–§8, §10, §12 |

Not split out: checking code against decision docs like ADRs (§5.4,
a later plugin), the failure-mode table (§11), and revision history.
Those stay in ADR-0002 as reference.
