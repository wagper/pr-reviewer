# ADR-0002: AI Code Review at Platform Scale

- **Status:** Accepted (v3)
- **Date:** 2026-12-14
- **Deciders:** Wagner Pereira
- **Related:** [Link issue / RFC / product spec when available]
- **Note on form:** This document bundles several sub-decisions while the
  design is being argued over. At acceptance it should split into a
  short ADR (drivers, decision, consequences), a design document, and
  child ADRs for configuration, verification, and approval/blocking.

## 1. Context

AI coding agents produce code faster than teams can review it. Review is
becoming the bottleneck in software delivery, and an increasing share of
pull requests (PRs) are agent-authored, frequently pushed to, and larger
than the human-authored PRs review tooling was designed for.

An AI reviewer that behaves like a great engineer who knows the codebase
would relieve that bottleneck. But review quality is hard to define and
harder to measure: no single number settles whether reviews got better.
A reviewer that is noisy gets muted; a reviewer that is silent creates
false assurance; a reviewer that is expensive or slow does not survive
contact with platform scale.

Version 1 of this ADR picked a tiered specialist pipeline without
showing it beats a single agent inside the same deterministic shell,
and without numbers. An external review correctly identified that as
unfalsifiable. V2 changes the decision (§4), adds a parametric cost
model (§8), and specifies mechanisms v1 left as black boxes: triage
(§5.2), finding identity (§5.7), calibration (§7), and the funnel audit
(§10).

## 2. Scope, non-goals, assumptions

**In scope:** PR-triggered review; re-review as a PR changes; the same
review core behind PR, IDE, app, and CLI surfaces; configuration;
evaluation; cost and reliability controls.

**Non-goals:** replacing human review or required approvals; generating
the code under review; enforcing style beyond what a repository has
configured; approving PRs in the initial rollout (see §12).

**Assumptions:**

- Model capability will keep improving; the architecture must let a
  better model slot in without redesign, and must not depend on any one
  model's quirks. Specialist prompts and thresholds must be
  re-calibrated on every model swap; that recurring cost counts against
  specialization in §4's ablations.
- Most PRs are routine; a small share carry most of the risk. If this
  distribution does not hold for a given repository, configuration (§6)
  must be able to say so.
- Repository content — code, comments, PR text, linked issues — is
  untrusted input, including as an attempt to suppress findings (§9).
- Silence is ambiguous. Unless the system explicitly says what it
  reviewed and what it found, users will read no-comments as approval.

## 3. Options considered

### Option A — Single frontier-model agent, no shell

One frontier model, the diff, repository tools, end to end, publishing
directly. *For:* simplest; global reasoning. *Against:* cost/latency on
every PR; no enforceable dedup, grounding, budget, or permission
guarantees; churn multiplies the most expensive work. Rejected — but
see A′, which is A with the shell v1 wrongly treated as exclusive to B.

### Option A′ — Single generalist agent inside the deterministic shell

Triage routes routine PRs to cheap tiers; one generalist agent reviews
the rest; ingestion/coalescing, context assembly, verification,
ranking, policy gate, idempotent publishing, and feedback are the same
deterministic shell as Option B. *For:* most of B's guarantees and cost
shape with far less machinery; global reasoning; one prompt/threshold
set to calibrate per model swap. *Against:* category-specific
thresholds and calibration are harder inside one agent; a generalist
may underperform specialists in narrow categories (security,
concurrency) where focused attention and tools improve recall. A′ also retains the con the shell
does not fix: a single agent is hard to bound, test, and reproduce.
Agent reviewers flap — a finding appears, disappears on an unchanged
hunk, returns. Run-to-run agreement rate is therefore an eval metric
(§10), and prior findings on unchanged code are sticky unless
invalidated (§5.7).

### Option B — Tiered pipeline with specialist reviewers

As A′, but candidate generation is split across specialized reviewers
by category, plus a generalist pass. *For:* per-category calibration,
tools, and thresholds; stages independently measurable. *Against:*
substantially more engineering; fan-out can cost more than one agent
(§8); routing errors cascade; cross-cutting defects fall between
specialists; every specialist is re-tuned on each model swap.

### Option C — Deterministic tooling plus human-review assistance only

No generative comments; analysers, diff UX, ownership routing, PR-size
guidance, summaries. *For:* predictable, cheap, no hallucination.
*Against:* cannot catch semantic defects; does not address the
bottleneck for agent-authored code.

### Option D — Shift review left: pre-push / IDE only

*For:* earliest feedback; no PR churn. *Against:* no shared review
record; cannot see the PR as reviewers see it. Complementary, not a
substitute; surfaces reuse the same core.

## 4. Decision

\*\*Build A′ first. Add specialists (B) only where ablations show they
earn their cost.\*\* The shell — ingestion, triage, context, verification,
policy gate, ledger, feedback — is the durable architecture; whether
candidate generation is one generalist or several specialists is an
empirical question re-asked at each model generation, on the full §10
panel including cost and calibration effort. V1 asserted B; v2 treats B
as a hypothesis with A′ as the baseline it must beat.

**Stated hypotheses with kill criteria** (thresholds are proposed
policy choices for Deciders to ratify in Phase 0, not measurements):

- H1 (funnel): ≥70% of PRs route below the frontier tier while triage
  recall on high-severity-relevant PRs stays ≥95% in the stratified
  audit. Below either number, the funnel cost case fails and routing
  must be redesigned.
- H2 (specialists): a specialist is retained only if its ablation shows
  ≥5 points severity-weighted recall gain in its category, or ≥5 points
  precision gain at equal recall, at ≤2× A′ cost for affected PRs —
  subject to the statistical-power check in §10.
- H3 (recall floor, end-to-end): high-severity correctness/security
  recall measured end-to-end — triage through publishing — on real
  adjudicated PRs, reported both absolute and relative to human
  reviewers' catch rate on the same set (human baseline carries
  hindsight bias; neither number alone suffices). Seeded sets cannot
  validate this floor. Stage recalls multiply (95% triage × 80% review
  ≈ 76% delivered), so the floor applies to the delivered number.
  Proposed threshold for Deciders: end-to-end recall at least matching
  the human baseline on the same set, at precision ≥50%; an absolute
  floor (v2 proposed 80%) is set only after Phase-0 measurement against
  real-bug benchmarks, where independent results suggest absolute
  recall well below 80% is currently typical. Missing the ratified
  floor blocks default-on rollout (Phase 3).
- H4 (churn, paired): superseded-generation tokens ≤15% of total review
  tokens **and** p95 time-to-first-useful-finding within the Phase-0
  latency target. Either alone is gameable — debounce forever meets
  the first, review instantly meets the second.
- H5 (stability, raw): run-to-run finding agreement ≥85% on unchanged
  PRs measured on **raw model output with sticky carry-over disabled**
  — with carry-over on, agreement is near 100% by construction and the
  metric is circular. Below that, finding-identity matching (§5.7) is
  not yet trustworthy enough for dismissal learning.
- Phase ties: H1 and H5 gate Phase 2 (opt-in advisory); H3 and H4 gate
  Phase 3 (default-on); H2 gates each specialist's retention at any
  phase.
- Value premise: break-evens comparing recall to dollars require an
  explicit price for a severity-weighted true positive, set by
  Deciders in Phase 0. Until then, cost claims are reported as
  cost-per-outcome curves, not verdicts.

Three further commitments:

1. **Precision-first is not a universal objective.** Thresholds are
   asymmetric by category and severity (§7): high-severity correctness
   and security have a recall floor; style/nits are precision-first.
   Coverage is reported in a check run (§7) so silence is never
   mistaken for approval.
2. **The funnel must audit itself** with stratified sampling, seeded
   known-bad PRs, and human-adjudicated anchors (§10) — uniform random
   sampling alone almost never catches rare misroutes.
3. **The merged SHA is reviewed or visibly stale** (§5.8). Debounce and
   churn fallbacks must not let the most active PRs merge on a stale
   review without anyone seeing that.

## 5. Architecture

```
PR event → coalesce/debounce → snapshot → triage → context
        → candidate findings (A′ generalist; specialists by ablation)
        → verification → rank/dedup → policy gate
        → publish (idempotent) → feedback
```

### 5.1 Ingestion: churn is the normal case

Cancellation alone does not save compute: context assembly, tool calls,
and tokens already generated are spent whether or not a review
publishes, cancellation is not instant, and repeated
start-cancel-restart is thrash that can starve a review from finishing.

- **Coalesce and debounce before expensive stages.** Events are keyed by
  repository + PR + base SHA + head SHA + effective-config hash, but a
  new *generation* (which supersedes in-flight work) starts only when
  the head changes. \*\*Base-branch changes never cancel in-flight
  work\*\* — in dynamic-language monorepos the dependency graph is
  incomplete enough that "touches dependencies" means nearly every
  base move, and starvation returns. Instead the review publishes
  labelled with the base it was reviewed against, a base-delta check
  is queued, and merge-time staleness (§5.8) covers the gap until that
  check lands.
  Judgement stages wait for a stability signal: configurable quiet
  period, ready-for-review, explicit request (immediate), or CI
  completion if configured. Draft/agent PRs debounce longer; a human
  request never waits.
- **Split cheap from expensive.** Deterministic checks, triage, and
  context indexing may run on every push (cheap, cacheable). Judgement
  waits for stability. Preliminary findings may stream early only if
  labelled preliminary and retractable, with retraction rate measured.
- **Content-addressed reuse.** Stage outputs cached per file/hunk,
  keyed by blob SHA + context hash + model/prompt version + tenant and
  audience scope (§9). Identical tree diffs reuse the whole review.
  Never shared across tenants or audience scopes.
- **Dependency-aware invalidation, plus a final cross-file pass.**
  Per-file carry-over assumes findings are local; the valuable ones
  often aren't. Cache keys incorporate dependency/config/decision-doc
  versions, changes trigger dependent re-review, and a cross-file
  generalist pass re-runs on the final diff before publishing
  regardless of cache state. Where dependency tracking is incomplete,
  periodic full re-review compensates; incomplete invalidation is a
  correctness risk, not a cache detail.
- **Cooperative cancellation.** Generation counter checked before each
  expensive step; only the latest generation may publish.
- **Churn budgets with convergence, not just shutoff.** Beyond a
  configurable push rate, back off; for agent review→fix loops, apply
  §5.9's convergence rules before resorting to on-demand-only.
  Headline waste metric: superseded-generation tokens ÷ total tokens.

Base-branch changes update the recorded base and queue a delta check;
they never supersede in-flight work (above).

### 5.2 Triage: specified, recall-biased, hard to game

Triage is deterministic features first, small model second:

- **Deterministic features:** paths touched (high-risk, normative-doc,
  generated/vendored per repo config), diff size, file types, author
  type (human/agent, and which agent), CI status, whether
  enforcement-steering files changed (§6).
- **Small model** only for the residual judgement: semantic risk of the
  change description and diff summary. Its output is a risk score with
  calibrated thresholds (§7), not a free-form decision.
- **Anti-gaming:** risk aggregates across linked/stacked PRs, the same
  session/task/branch lineage over a time window (not author identity
  alone — agent PRs often share one bot account), and cumulative diff
  against base —
  splitting a risky change into harmless-looking PRs must not lower
  total scrutiny.
- **Docs are not one category:** normative (ADRs, RFCs, specs, API
  contracts, security policies, runbooks) are high-signal; descriptive
  (README, changelog) summary-only; inert (typos, formatting, generated,
  lockfiles) skippable with disclosure; docs-that-are-code (workflows,
  config, CODEOWNERS, instruction files) get full review.

Triage is recall-biased: misrouting a dangerous PR to a cheap tier
costs far more than over-reviewing a routine one. §10 measures the
error directly.

### 5.3 Context assembly

Diff plus callers/callees, relevant tests, file history, CODEOWNERS
(from base, §6), instructions (from head, untrusted, §6), prior human
comments, and relevant normative docs (§5.4). Retrieval is
relevance-ranked, cached, and **audience-scoped**: context for a comment
must be readable by everyone who can read the comment — a public PR
sees only public context (§9). Code-graph version is recorded;
retrieval recall is measured; partial context is disclosed in coverage.

### 5.4 Normative-doc consistency (later phase, plugin)

Decision/code drift in both directions: ADR+code disagreeing in one PR;
code contradicting an existing accepted ADR; docs-only PR changing a
decision. Rules: evidence cited from both sides; status governs force
(Accepted enforceable, Proposed discussion, Superseded never enforced —
and status is read from base, §6); mismatch raised as a budgeted
question (§7), severity capped unless Accepted and unambiguous.

This is demoted from v1's core placement: most repositories have no
ADRs, and fingerprinting/calibration (§5.7, §7) matter more. It ships as
a plugin where normative docs exist, after the core proves out. It is
not deleted: decision/code drift is invisible to every other stage.

### 5.5 Candidate generation

Deterministic analyzers first — integrating CI's results rather than
re-running them, never re-reporting CI or humans. Then the A′
generalist, with specialist reviewers added per category only where
ablation (§10) shows precision/recall gain exceeding their cost and
re-calibration burden. Findings are structured: file, line range,
category, severity, calibrated confidence (§7), evidence, suggested
fix. Unstructured prose is rejected at the schema boundary.

### 5.6 Verification and patch execution

Verification kills findings that are ungrounded, unreachable, already
guarded/tested, or whose patch doesn't apply. It is selective and
measured: deterministic verification preferred; model verification for
low-confidence/high-impact claims; disagreement on high-severity
downgrades to a budgeted question, not deletion; the verifier's own
precision/recall is an eval metric. A verifier that can only downgrade
creates severity-inflation pressure, so severity calibration (§7) is
checked independently of the verifier.

Patch execution is the hardest infrastructure here and v1 understated
it: a sandbox with no network and no secrets cannot fetch dependencies,
let alone private ones. Realistic design, following existing practice:
repository-defined setup steps run on firewalled runners configured
separately from any coding-agent environment, with dependency
cache/proxy and allowlisted registries, no secrets, strict resource
limits. Setup steps are themselves untrusted code/config: read from
base, firewalled, and treated as an injection surface. Runner minutes
count in §8's cost model. Expect only a minority of suggestions to
qualify as machine-verified; measure the qualification rate. Unverified suggestions are labelled as such. A patch passing
tests can still be a backdoor; verified means "applies and tests pass,"
never "safe," and security-category patches require human scrutiny
regardless.

### 5.7 Finding identity

Dedup, idempotency, carry-over, dismissal, and auto-resolve all depend
on identity surviving rebases, line moves, and model rephrasing.
Fingerprint = (repository, root-cause anchor, evidence hash), where
the anchor is a symbol/AST node or normalised code span, not a line
number, and the evidence hash is a hash of the normalised code the
finding cites — never of the model's wording, which changes between
runs as much as its category does. Where the anchor is itself a code
span (the first version anchors on file path plus normalised span),
the two coincide. Category is excluded from the exact key — the model assigns it
and it flips between runs; category participates only in fuzzy matching
as a soft signal. An exact-key match whose categories differ falls
through to fuzzy matching rather than silently dropping one of two
distinct issues citing the same code. Prior findings on unchanged code are sticky: they
persist across re-runs unless the code, its dependencies, or governing
config/instructions changed, which directly counters flapping (§3).
The model, its version, and the prompt count as governing config: a
finding is never carried into a run by a different model or prompt,
which would show it as that run's finding without it ever being
raised there. Matching is two-stage: exact fingerprint, then fuzzy
semantic match (anchor proximity + category + embedding similarity of
root-cause description) above a calibrated threshold, with match
precision/recall measured on labelled pairs. Dedup against human
comments is fuzzy semantic matching only, with a higher threshold —
suppressing a finding because a human vaguely mentioned the area is a
recall loss. Identity decisions are logged for audit and eval.

### 5.8 Ranking, policy gate, publishing, merge-time rule

Dedup (§5.7), rank, cap scaled by PR size/risk/author type; ranking
never buries high-severity under nits, and the cap never cuts
high-severity findings **or high-severity questions** (§5.6's safety
valve) — it applies to low-severity findings and lower-severity
questions first, with overflow summarised. Calibrated severity (§7)
gates the exemption so severity inflation cannot reopen the flood. Hard policy gate in code:
permissions and audience rechecked at publish, opt-outs, severity
floors, guardrails (§6). Policy beats score.

Publishing is idempotent via a reserve-then-post ledger keyed by the
stored finding's own ID, not its fingerprint: distinct findings can
share a fingerprint (§5.7's category fall-through), and a ledger keyed
by fingerprint would never post the second. Incremental re-review on push; fixed comments resolved;
dismissed findings never re-raised unchanged. Huge PRs get hierarchical
review with named partial coverage; silent truncation is prohibited.

**Merge-time rule:** the SHA that merges has either been reviewed
(incremental delta review of the final change suffices; trivial-delta
exemptions only where the delta touches no code, config, instructions,
or enforcement-steering files — any such change is non-trivial, closing
the last-minute-push loophole) or carries a visible stale-review
status via check run / merge queue. Blocking on staleness is policy
(§6), visibility is not optional.

### 5.9 Agent-authored PRs

The motivating case gets first-class treatment:

- **Correlated blind spots:** when author and reviewer share a model
  family, recall is segmented by author model in evals (§10), and
  reviewer model/checks are kept independent of the authoring agent
  where feasible.
- **False positives cost agents more:** agents tend to act on findings
  rather than push back, so agent authors receive fewer,
  higher-evidence, machine-actionable findings — not more.
- **Loop convergence:** review→fix rounds are capped; severity floor
  rises each round; no new low-severity findings after round two;
  repeated non-convergence escalates to a human with a summary instead
  of silently turning review off.
- **Pre-human loop:** the authoring agent gets review findings and a
  chance to fix before a human is requested, with the loop transcript
  visible to the human reviewer. The loop tunes code to the reviewer,
  so the final pass must use a different model or prompt plus
  deterministic checks, recall is measured specifically on looped PRs,
  and humans see which pass produced which findings. Uncertain
  high-severity findings are never sent to the agent as questions — an
  agent answers a question by changing code — they go to the human.

## 6. Configuration: preferences configurable, guarantees not

Most behaviour should be configurable where repositories genuinely
differ; safety properties must not be. V1's "tighten, never loosen" was
too blunt because its knob list mixed preferences with guardrails.
Each knob is classified. One general rule governs the table:
\*\*anything that can reduce scrutiny comes from base branch or
rulesets; the PR's own branch can only add scrutiny.\*\* The Source
column states where each knob's effective value is read from.

| Knob | Class | Source | Rule |
| --- | --- | --- | --- |
| Triggering (auto/on-demand, drafts, debounce) | Preference, with guardrail floor | Rulesets/settings; head may only add review | Org ruleset can force review on; user/repo cannot switch that off |
| Path rules incl. high-risk paths, normative-doc locations | Guardrail where scrutiny-reducing | Base/rulesets; head may only add paths | Removing a high-risk path in-PR does not take effect for that PR |
| Generated/vendored definitions (decide what is skipped) | Guardrail | Base/rulesets | Changes take effect after merge |
| Categories enabled | Preference above a floor | Base/rulesets for disabling; head may only enable | Security/correctness cannot be disabled where org policy requires them |
| Severity floor (minimum severity posted) | Guardrail | Base/rulesets | Org sets a ceiling on the floor: repos may lower it (more findings) but not raise it above the ceiling (which would hide findings) |
| Comment cap, summary, tone, focus instructions | Preference | Head/repo within platform caps | Cap never cuts high-severity findings/questions (§5.8) |
| Effort/budget profile | Preference under ceiling | Base/rulesets for caps and minimum effort; head may only raise effort within cap | Cannot exceed org/platform cap or drop below required minimum; see cost-vs-safety rule below |
| Blocking / low-risk approval | Guardrail, phase-locked | Rulesets/settings | Knob exists only when rollout phase (§12) unlocks it |
| Learn from dismissals, retention | Preference under floor | Settings/base | Retention cannot go below org/legal minimum; learning never suppresses high-severity (§7) |
| Permissions, secret redaction, injection defence, grounding, dedup/idempotency, ledger, rate limits, residency | Non-configurable | Platform | Platform invariants |

**Cost-vs-safety rule:** a budget ceiling must never silently weaken a
safety guardrail. If budget is insufficient for the required tier, the
review defers, queues, or publishes labelled partial coverage — it does
not quietly downgrade scrutiny on high-risk code.

**Layering:** platform defaults → enterprise/org policy → repository
config → PR override. Preferences resolve most-specific-wins; guardrails
resolve **most-protective-wins** (the earlier term, most-restrictive,
was ambiguous enough to flip the severity floor).

**Two config classes, different trust rules:**

- **Instructions** (repo/path instruction files, agent instructions,
  skills, and the other instruction files reviewers read): read from the
  **head branch**, testable in the PR that changes them. Plain-text
  "never loosen" is unenforceable — recall is not a code gate — so
  enforcement is by measurement: a PR touching instruction files is
  reviewed twice, under base and head instructions, \*\*both runs fresh
  with sticky carry-over disabled\*\* — carry-over into the head run
  would hide suppression, and without reproduction checks, ordinary
  flapping noise would be mislabelled as suppression. Only base-run
  findings reproduced in 2 of 3 runs (strong evidence) or confirmed by
  the verifier (weaker, correlated evidence, labelled as such) are
  shown as "suppressed by this instruction change"; some suppression is
  legitimate and the label says so neutrally. Few PRs touch these
  files, so dual-run cost is small. Fork PRs always use base
  instructions.
- **Enforcement config** (automatic review, review-on-push/drafts,
  effort caps, approvals, severity floors): settings/rulesets outside
  the PR, or repo config read from **base branch**. User settings and
  rulesets evaluate independently; personal settings cannot switch off
  ruleset-triggered review.
- **Enforcement-steering artifacts** — ADR/decision-doc status,
  CODEOWNERS — are read from base for the current PR; head-branch
  changes are flagged as proposed and take effect after merge. Marking
  an inconvenient ADR "Superseded" in the PR it inconveniences does
  not change that PR's review.

**Presets first, knobs second** (quiet / balanced / thorough, or
effort levels), defaults doing most of the work. Effective config is
snapshotted and hashed into every review record. Config-change PRs get
schema validation and an approximate dry-run preview, labelled
approximate because different comments would have changed the code.

## 7. Accuracy, calibration, coverage, trust

- **Calibration is specified, not assumed.** Model self-reported
  confidence and severity are uncalibrated inputs. They are mapped
  through empirical calibration (per category, model version, author
  type) fitted on labelled outcomes, with severity anchored to a rubric
  with examples. Thresholds apply to calibrated values only. Calibration
  is re-fitted and re-validated on every model/prompt change; drift is
  monitored online.
- Thresholds asymmetric (§4); recall floor for high-severity
  correctness/security, set as a Phase-0 hypothesis (§12) and revised
  from measured baselines, not asserted here.
- **Coverage in a check run, not a comment** — a coverage comment on
  every PR will be ignored, and a green check looks more like approval
  than any comment, so the check concludes **neutral** unless blocking
  is enabled, and stale vs. clean reviews carry distinct check
  titles/summaries — both neutral must not look identical. The check
  run states reviewed/skipped
  areas, tier, context limits, and staleness (§5.8). No-comments never
  reads as approval; approval is a distinct labelled act with its own
  criteria, phase-locked (§12).
- **Questions are budgeted — except high-severity ones.** Downgrading
  to a question (§5.4, §5.6) is noise in a softer voice unless
  rationed: lower-severity questions count against the comment cap and
  a per-category budget, question yield is tracked, and low-yield
  categories lose budget. High-severity questions are exempt from caps
  and budgets (§5.8); they are the recall floor's safety valve.
- One-click-apply only for machine-verified patches (§5.6), labelled
  with what verification actually established.
- Feedback taxonomy: wrong / duplicate / nit / won't-fix / fixed
  elsewhere. Only "wrong" teaches precision. Memory is versioned,
  sourced, editable, decaying; never learns to suppress high-severity;
  never learns from untrusted PR content. Fork PRs may **read**
  audience-appropriate memory but not write to it, so open-source
  projects aren't second-class.
- Automation bias is measured via outcomes (§10), not assumed away.

## 8. Cost model and latency

V1 asserted "cost follows risk" with no model. The decision is
falsifiable only with variables, anchors, and break-evens. Internal
volumes and baselines must be measured in Phase 0 (§12); the structure
and public anchors are:

**Variables:** PRs/day by author type; pushes per PR; tier distribution
from triage; tokens and model cost per tier; cache hit rate;
superseded-token ratio; specialist fan-out factor; verification rate;
patch-qualification rate.

**Anchors:** Copilot code review's own published
Lite/Balanced/Max averages are roughly $0.25 / $1.50 / $10 per review,
excluding runner/Actions minutes; other vendors' averages mostly fall
in the $0.25–$1.50 range. These are prices, not internal cost, and
within-level variance is reportedly \~20×, so budgets and caps are set
on tail cost (p95/p99 per review), not averages. Runner minutes for
patch verification (§5.6) are a separate cost line. The 40× spread
across effort levels is why routing and churn control dominate unit
economics. Review-on-push at max effort on an agent-authored PR
pushing 20 times is \~$200 of review for one PR before caching/debounce;
that arithmetic, not model choice, is the budget.

**Break-evens to measure, not assume:**

- Specialist fan-out (B) vs. generalist (A′): governed by H2 (§4) —
  the single retention rule. Fan-out and re-calibration costs enter
  H2's cost term; there is no second rule here.
- Debounce window: marginal superseded-token savings vs. marginal
  waiting cost (agent idle, human latency), per trigger type.
- Verification: cost per false positive removed vs. cost per true
  finding killed, by category.
- Audit sampling (§10): cost of deep-reviewing the stratified sample
  vs. value of the miss-rate estimate for threshold decisions.

**Governing metrics:** cost per severity-weighted accepted finding and
escaped defects prevented, paired so neither is optimised alone
(cost-per-accepted alone incentivises nits). Latency targets are set
per tier in Phase 0 from measured baselines; until then, p50/p95
time-to-first-useful-finding and completion rate are reported without
claimed SLOs. Any SLO number in this ADR before Phase-0 measurement
would be invented, so targets are recorded as hypotheses in the
rollout plan, with the measurement that will replace them.

## 9. Reliability, security, privacy

Async throughout; per-org fairness with starvation bounds; priority for
human-requested/ready PRs over draft churn; timeouts, circuit breakers,
provider failover; labelled partial review over silent timeout. Model/
prompt versions pinned per review, canaried, eval-gated. Kill switch
per org and platform-wide.

**Security guards suppression, not just action.** Read-only tools stop
the reviewer acting; the profitable injection attack is making it
*not comment* — e.g. code comments claiming prior audit — ideally with
a coverage statement making the PR look vetted. Therefore:

- Red-team evals specifically test finding suppression by injected text
  in code, comments, PR descriptions, and instruction files; suppression
  rate is a release-gating metric.
- Output sanitisation: reviewer comments cannot embed arbitrary
  markdown/images/links that exfiltrate data or impersonate humans/CI.
- **Tools are read-only, allowlisted, and audience-scoped** — the same
  scope as retrieval (§5.3) applies to every tool the agent can call,
  and external tools sit behind a firewall: they are where an injection
  turns into data theft.
- Retrieval and memory are audience-scoped (§5.3): context must be
  readable by everyone who can read the resulting comment.
- Secrets redacted from context; patch execution sandboxed (§5.6);
  caches/indexes tenant- and audience-scoped; fork PRs get no base-repo
  secrets and read-only memory (§7).

Privacy: retention limits, deletion on repo deletion/opt-out,
residency honoured in model routing, eval-data use governed separately
— and deletion obligations win over eval-corpus retention.

## 10. Evaluation

A panel, segmented by preset/config, category, severity, language, and
**author type/model**. Primary gate metrics and margins are defined in
§12; the panel informs, two metrics decide.

- **Offline:** historical PRs (biased/incomplete labels; public PRs are
  likely in model training data, so results are optimistic — prefer
  post-cutoff, private-with-consent, and mutated/synthetic variants);
  seeded-bug suites (regression, not absolute quality); escaped defects
  and reverts traced to introducing PRs (delayed, fuzzy attribution).
  Inter-rater agreement reported for human labels.
- **Funnel audit, stratified:** oversample PRs near triage thresholds,
  high-risk paths routed cheap, and agent-authored PRs; replay seeded
  known-bad PRs through triage; human-adjudicate a subsample to anchor
  the deep tier's disagreement rate to actual misses. Uniform sampling
  is retained at low rate only as a sanity check. Audit rate is set
  from the miss-rate precision needed for threshold decisions, costed
  in §8.
- **Ablations:** A′ vs. each specialist, verifier on/off by category,
  debounce windows, question budgets. A component without an ablation
  showing value is removed — after a statistical-power check:
  specialists for rare high-severity categories must not be removed for
  lack of data rather than lack of value; underpowered ablations extend
  shadow collection or pool seeded cases instead of deciding.
- **Stability:** run-to-run finding agreement on unchanged PRs (H5,
  §4), reported per category and author type.
- **Online:** shadow mode (noting distribution shift), then A/B with
  acceptance, resolution, time-to-merge, reviewer load, loop
  convergence (§5.9), escaped defects. Within-team contamination
  accounted for in design.
- **Goodhart guards:** acceptance is a guardrail, never the target.
  Severity-weighted precision/recall, escaped defects, sampled human
  judgement, funnel miss rate, and suppression red-team rate (§9) carry
  the weight; every target metric has a paired counter-metric.

## 11. Failure modes (selected)

| Failure | Mitigation |
| --- | --- |
| Push churn thrashes reviews | Debounce, reuse, convergence rules (§5.1, §5.9) |
| Triage misroutes dangerous PR / is gamed by PR splitting | Specified triage, cross-PR aggregation, stratified audit (§5.2, §10) |
| Specialist fan-out costs more than it earns | A′ baseline, ablation gate (§4, §8) |
| Unchanged code turns buggy via dependency change | Dependency-aware invalidation + final cross-file pass (§5.1) |
| Verifier kills true findings; severity inflation | Selective verification, calibration, question budget (§5.6, §7) |
| Injection suppresses findings; coverage looks vetted | Suppression red-team evals, output sanitisation (§9) |
| Context leaks to wider audience than its source | Audience-scoped retrieval/memory/cache (§5.3, §9) |
| Author weakens own review (config, instructions, ADR status, CODEOWNERS) | Enforcement outside PR/base; instructions untrusted; steering artifacts from base (§6) |
| Most active PRs merge on stale review | Merge-time reviewed-or-stale rule (§5.8) |
| Agent loops on false positives / games reviewer | Fewer high-evidence findings, convergence caps, independence (§5.9) |
| Silence read as approval; rubber-stamping | Coverage check run, distinct approval, outcome metrics (§7) |
| Verified patch is a backdoor | Verification scope labelled; security patches need humans (§5.6) |
| Offline evals optimistic from training contamination | Post-cutoff/private/mutated eval sets (§10) |
| Rollout gate fails on metric noise | Primary metrics + non-inferiority margins (§12) |
| Instruction change suppresses findings | Dual-run base/head, fresh, reproduction-checked (§6) |
| Base movement starves reviews | Base never cancels; publish labelled + delta check (§5.1) |
| High-severity questions cut by cap/budget | Exempt from caps/budgets (§5.8, §7) |
| Exact fingerprint drops distinct same-location issue | Category mismatch falls through to fuzzy (§5.7) |

## 12. Rollout and gates

0. **Measure baselines.** PR volume/author mix, pushes per PR, current
   review latency, escaped-defect rate, tier distribution in shadow.
   Replace §4's hypotheses with numbers; set recall floors, latency
   targets, audit rates from data.
1. **Shadow A′.** Nothing posts. Calibrate triage, thresholds,
   calibration maps, verifier. Run first specialist ablations.
2. **Opt-in advisory.** Comments post, never block, no approvals;
   blocking/approval knobs locked (§6). Coverage check run live.
3. **Default-on advisory** where orgs enable it; merge-time staleness
   visibility enforced.
4. **Blocking / approval** for narrow verified categories only, each
   behind its own gate; may legitimately never ship for some categories.

**Gates:** each phase advances on its tied hypotheses (§4: H1+H5 →
Phase 2, H3+H4 → Phase 3, H2 per specialist) plus 1–2 primary metrics
with pre-declared non-inferiority margins and observation windows set
in Phase 0 — not on "the panel holds" across dozens of noisy
segmented metrics, and not on placeholder margins. Escaped defects lag months; gates use leading
proxies with the lag explicitly acknowledged, plus retrospective
confirmation before phase 4.

## 13. Open questions

- At each model generation, does any specialist still beat A′ on the
  full panel including re-calibration cost? Which survive?
- Achievable high-severity recall floor, at what false-positive cost,
  and who sets the trade per category?
- Dependency-invalidation completeness in dynamic languages/monorepos;
  compensating full-re-review cadence?
- Patch-qualification rate achievable with dependency proxy/cache
  infrastructure; is one-click-apply worth it below that rate?
- Debounce/stability policy minimising compute waste + waiting cost,
  per trigger and author type?
- Comment/question caps as a function of PR size, risk, author type?
- Normative-doc identification in repos without ADR conventions?
- Minimum viable eval corpus under strict deletion/residency?
- Finding-identity match thresholds: precision/recall trade between
  duplicate comments and suppressed distinct findings?

## 14. Revision history

| Date | Change |
| --- | --- |
| 2026-12-14 | V1: tiered specialist pipeline (Option B) proposed. |
| 2026-12-14 | Correction: §6 split into head-branch instructions vs. enforcement config. |
| 2026-12-14 | V2 after external review: decision changed to A′-first with specialists by ablation; parametric cost model; agent-authored PR section; suppression-focused security; merge-time rule; specified triage, calibration, finding identity; stratified funnel audit; per-knob config classification; phase-locked knobs; coverage in check run; rollout gates with primary metrics and non-inferiority margins; normative-doc consistency demoted to plugin phase. Pushbacks retained: instructions remain head-branch rather than base-branch; document splits at acceptance, not before; Deciders left blank rather than invented. |
| 2026-12-14 | V2 patch after second external review: stated hypotheses H1–H5 with kill criteria and value premise (§4); cost anchors relabelled as Copilot's own prices with tail-cost budgeting and runner minutes (§8); A′ flapping con restored with agreement metric and sticky findings (§3, §5.7, §10); read-only allowlisted audience-scoped tools restored (§9); dual-run base/head instruction review and fork base instructions (§6); severity-floor guardrail direction corrected, comment cap cannot cut high-severity, generated/vendored rules from base (§6, §5.8); generation supersession only on head/dependency-touching base changes (§5.1); coverage check neutral (§7); ablation statistical-power check (§10); pre-human loop independence and no questions to agents (§5.9); patch verification via repo setup steps on firewalled runners (§5.6); trivial-delta, bot-account aggregation, fingerprint-category fixes. |
| 2026-12-14 | V3 after third external review: H3 end-to-end on real adjudicated PRs vs. human baseline; H4 paired with latency, H5 measured raw without carry-over, hypotheses tied to phases (§4, §12); dual-run instruction check fresh both sides with reproduction (§6); high-severity questions exempt from caps/budgets (§5.8, §7); general scrutiny rule + Source column + most-protective-wins (§6); base changes never cancel (§5.1); fingerprint category-mismatch fallthrough (§5.7); consistency pass. Remaining decisions are Deciders': ratify H1–H5, price a severity-weighted true positive, choose H3's baseline. Further AI review rounds are explicitly stopped — the document grew \~20% per round and remaining questions are not review-settleable. |
| 2027-01-01 | Clarifications before building finding identity: the evidence hash covers the cited code, never the model's wording (§5.7); the model, its version, and the prompt count as governing config for sticky findings, a deliberate addition (§5.7); the publishing ledger is keyed by stored finding ID, not fingerprint (§5.8). |