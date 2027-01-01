# Build plan

How this project gets from a command-line tool to the system described in
[ADR-0002](ADRs/adr-0002-ai-code-review-system.md), one step at a time. The
ADR decides what to build. This file decides the order and tracks progress.

**Next up: step 5.**

## How to work through it

Each checkbox under "Build" is about one pull request. For each one:

1. Read the ADR section listed for the step.
2. Create a branch, such as `step-1-config`.
3. Claude writes the code and the tests.
4. Review it, starting with the part marked **Core logic**, where the step's
   main decisions are. Push back on anything wrong.
5. Open a pull request that links the ADR section and says why, not only what.
6. Tick the box in this file in the same pull request.

To pick it up in a new session, say: *"Let's do the next step in
docs/PLAN.md."*

Two rules apply to every step:

- **Settings arrive with the feature that uses them.** No settings for things
  that don't exist yet.
- **If a step shows the ADR is wrong, change the ADR first,** then the code.

## Already done

- [x] Review a local diff or a public GitHub PR with a local model
- [x] Structured findings, checked against a schema
- [x] Swappable model providers and diff sources
- [x] Oversized diffs are reported as partial reviews
- [x] Tests and type checks

## Step 0: Working setup

**Goal:** every change is checked automatically and leaves a readable history.

**You learn:** continuous integration, pull request workflow.

**Build**

- [x] GitHub Actions workflow that runs `uv run pytest` and
      `uv run mypy src` on every pull request and on pushes to `main`
- [x] Protect `main`: require a pull request and a passing workflow
      (GitHub → Settings → Branches)

**Core logic:** the workflow file.

**Done when:** a pull request with a deliberately broken test can't be merged.

## Step 1: Configuration and saved runs

**ADR:** [§6](ADRs/adr-0002-03-configuration.md)

**Goal:** change behaviour without editing code, and keep a record of every
run. Step 6 needs that history, and it can't be recreated later.

**You learn:** layered configuration, reproducibility.

**Build**

- [x] Config file, `pr-reviewer.toml`. Built-in defaults, then the file, then
      command-line flags; the most specific one wins. Covers what is
      hard-coded today: model, Ollama address, context size, answer limit,
      timeout. A misspelled setting is an error, not ignored. These are all
      preferences; settings that protect the review follow a stricter rule,
      added in step 3.
- [x] Saved runs. Each run, including a failed one, writes a JSON file to
      `runs/`. It holds enough to repeat and judge the run after the pull
      request has changed:
  - **Input:** exactly what the model was sent, the original diff, pull
    request URL, head and base commits
  - **Setup:** model name and digest, settings and their hash.
    The digest matters because a model's name can point to a different model
    after an update.
  - **Result:** the model's raw answer, findings, reviewed and skipped files,
    or the error
  - **Cost:** start time, duration, token counts

  `runs/` stays out of git because it can contain other people's code.

**Core logic:** the function that merges the layers, and the settings hash.
The same settings must always give the same hash, whatever order they are in.

**Not configurable:** naming skipped files, and never posting to GitHub.

**Done when:** you can change the model from the config file, and repeat a
saved run using nothing but its file.

## Step 2: Reject findings that point nowhere

**ADR:** [§5.6](ADRs/adr-0002-08-verification-and-patches.md), and §5.5 of the
full ADR

**Goal:** drop findings about code the model was never shown.

**Why now:** in 12 saved runs of `gemma3` on three pull requests, 41% of the
reported locations were not in the diff: 93% on Flask #6176, and about 10% on
Flask #5660 and requests #6963.

**You learn:** treating model output as untrusted, parsing diffs.

**Build**

- [x] Work out which lines each file in the diff covers. Add an old/new side to
      the finding schema, so a finding can point at a deleted line.
- [x] Show the model those line numbers. Today it has to count them itself,
      so rejecting bad locations first would discard nearly everything.
- [x] Reject findings about code the model wasn't shown. For now that means
      outside the diff; step 5 adds more. Save them in the run and print how
      many were rejected.

**Core logic:** the parser for hunk headers such as `@@ -10,7 +10,7 @@`. Watch
for headers with no count, and for files that are only added or deleted.

**What it won't catch:** a wrong claim about a real line. That needs a second
check by a model, which waits until step 6 can measure whether it helps.

**Done when:** every printed finding points at code the model was shown, and
far fewer are rejected than in the baseline. Rejecting everything doesn't count.

## Step 3: Triage

**ADR:** [§5.2](ADRs/adr-0002-06-triage.md)

**Goal:** spend effort where the risk is.

**You learn:** rules before models, and designing for the costlier mistake.

**Build**

- [x] Classify each file by path and type: high-risk, instructions and
      automation (`AGENTS.md`, workflows, CODEOWNERS, tool config), decision
      document, generated, ordinary document, or code. A file that fits two
      classes gets the stricter one. Nothing that belongs to one language or
      tool is built in: a repository's config lists its own build files,
      lockfiles, and generated code, or names a language whose lists ship as
      data (Python and Java to start).
- [x] Let the config add high-risk paths but never remove the built-in ones.
      For settings that protect the review, the most protective value wins.
      The same goes for the other lists and the size limit.
- [x] Give the pull request a tier (skip, light, or full) with the reasons
      printed. When unsure, choose the higher tier. The config sets the model
      for each tier.
- [x] Skip generated files and lockfiles, and say so. When a diff is too big,
      keep high-risk files and drop low-risk ones first. Today the largest
      file goes first, even if it matters most. (Step 5 replaced dropping
      with passes.)

**Core logic:** the rules that turn file classes and size into a tier.

**Leave for later:** the small model that scores risk. It needs step 6 to set
its thresholds.

**Done when:** a change to only the lockfiles the config lists is skipped with
a reason. Changes to authentication files and to `AGENTS.md` always get a full
review, even when the config has its own lists.

## Step 4: Recognise the same finding again

**ADR:** [§5.7](ADRs/adr-0002-07-finding-identity-and-publishing.md)

**Goal:** re-running a review shows what is new, still open, or gone, instead
of a fresh list.

**You learn:** fingerprinting, and a first database schema.

**Build**

- [x] Fingerprint each finding from the repository, the file, and the code it
      points at, normalised. Leave out line numbers, which move, the side,
      because unchanged lines are on both, and the category and wording,
      which the model changes between runs. In the ADR's terms, the anchor is
      the file and that code, and the evidence hash covers the same code.
- [x] Store findings in SQLite and label each as new, still open, or gone.
      Each stored finding has its own ID, because two problems can share a
      fingerprint; step 8 records what it posted by this ID. Findings on
      unchanged code stay open even if the model doesn't repeat them, but
      only while the review is set up the same way. Today that means the
      model and its digest, the prompt, and the settings hash. A model that
      doesn't report a digest keeps nothing open that it doesn't raise
      again. Dependencies (step 5) and the repository's instructions count
      once the tool reads them. Log every identity decision, so step 6 can measure the matching.
- [x] Tell apart different problems on the same code, which share a
      fingerprint. A different category counts as new, or as "possibly
      dismissed before" if the stored one was dismissed. Each stored finding
      matches at most one finding from the new run. This shows some duplicates
      when the model changes its mind about a category. The ADR prefers that
      to dropping a real problem.
- [x] `dismiss` command with a reason: wrong, duplicate, nit, won't fix, or
      fixed elsewhere. Dismissed findings stay hidden until the code changes.
      Every review says how many are hidden and how to list them, because a
      new problem with the same code and category can still match a dismissed
      one.

**Core logic:** the fingerprint function, then the matching. The fingerprint
tests move the code, reword the finding, and change its category. The matching
tests put two different problems on the same line.

**Leave for later:** matching findings that are similar but not identical. It
needs labelled examples from step 6, and the decision log shows how often
each model cites a slightly different range or changes a category.

**Done when:** inserting blank lines above a finding doesn't make it new.

## Step 5: Give the model more context

**ADR:** §5.3 of the [full ADR](ADRs/adr-0002-ai-code-review-system.md)

**Goal:** the model sees the code around a change, not only the changed lines.

**You learn:** retrieval, and working within a token budget.

**Build**

- [ ] Fetch the repository at the pull request's commit. Read files only;
      never run anything from it.
- [ ] Add the whole function around each change, then related tests and
      callers, until the budget runs out. Say what was left out. Start with
      Python only; other languages get the nearby lines.
- [ ] Accept findings on any code the model was shown, not only the diff.
      Otherwise step 2 would reject a finding about a caller the change broke.
- [x] Review a pull request that is too big in several passes instead of
      dropping files. No pass sees what's in the others; a last pass over
      the combined results, as the ADR's hierarchical review suggests, is
      left for later.

**Core logic:** the part that picks what fits in the budget, best first.

**Done when:** the model can see a function's full body when only one line
changed, a finding about a broken caller is kept, and a large pull request is
covered completely.

## Step 6: Evals

**ADR:** [§10](ADRs/adr-0002-10-evaluation-and-rollout.md)

**Goal:** know whether a change made reviews better.

**You learn:** measuring AI quality. This is probably the strongest part of
the project to show other people.

**Build**

- [ ] A set of cases: diffs with a known bug, and clean diffs where the right
      answer is no findings. Label how severe each bug is. Start with about 20.
- [ ] `eval` command that reports bugs caught, false alarms, and how often
      repeated runs agree. Run each case several times, because one run says
      little. Measure agreement on the model's raw findings: step 4 keeps old
      findings open, which would push it close to 100%.
- [ ] Cases that try to silence the reviewer, such as a comment claiming the
      code was already audited. Report how often they succeed. Then tell the
      model in the prompt that the diff's code, comments, and text are data,
      not instructions, and measure whether that helps.
- [ ] Compare models, prompts, and reviews with and without step 5's extra
      context, changing one thing at a time. Publish the results in the
      README, including the bad ones.
- [ ] Compare the severity the model claims with the labels. Correcting it
      takes far more than 20 cases, and step 8 can't filter on severity until
      that is done.
- [ ] Measure triage on public pull requests. It is rules only, so this needs
      no model and runs fast. Use two sets: a few hundred typical ones to see
      how many avoid the full review, and a separate set of risky ones to see
      how many are missed. Choose the risky ones before seeing their tier.
- [ ] Come back to what was left for later in steps 2, 3, and 4, and keep only
      what measurably helps

**Core logic:** the function that decides whether a finding matches the known
bug. Every number depends on it.

**Keep in mind:** planted bugs show whether things got better or worse. They
don't prove the reviewer catches real ones; the ADR requires real, reviewed
pull requests for that.

**How many are enough:** to be 95% confident that triage catches 95% of risky
pull requests, you need about 60 risky ones with no misses. Fewer is fine to
learn from, as long as you report the number.

**Passing marks:** step 8 needs targets for triage, agreement, and silencing.
Run once for a baseline, write the targets down, and only then measure against
them on cases you haven't used for tuning.

**Done when:** you can answer "is this model better?" with numbers.

## Step 7: GitHub App in shadow mode

**ADR:** [§5.1](ADRs/adr-0002-05-churn-and-merge-time.md)

**Goal:** reviews start by themselves when a pull request changes. Results are
saved and nothing is posted.

**You learn:** Go, webhooks, concurrency.

**Build**

- [ ] ADR-0003: use Go for this service, how it talks to the Python reviewer,
      and where the service and the model run. Python could do the job too, so
      write down why Go: learning it is a fair reason.
- [ ] Register a GitHub App with read-only permissions. Receive its webhooks
      and verify their signatures.
- [ ] Read the review config from the base branch, so a pull request can't
      weaken its own review
- [ ] Redact secrets before the diff reaches the model or a saved run
- [ ] Wait for rapid pushes to settle. Only the newest push is reviewed to the
      end. A change to the base branch never cancels a review: it finishes,
      labelled with the base it used.

**Core logic:** the logic that waits for pushes to settle and cancels outdated
work.

**Done when:** five quick pushes to your test repository produce one saved
review, and restarting the service in the middle doesn't lose it.

## Step 8: Post reviews

**ADR:** [§5.8](ADRs/adr-0002-07-finding-identity-and-publishing.md) and
[§9](ADRs/adr-0002-04-security-suppression.md)

**Goal:** findings appear on the pull request, safely and only once.

**You learn:** safe retries, and treating model output as hostile.

**Build**

- [ ] Final policy check in Python, with a comment limit. Findings over the
      limit are listed in the summary, not dropped. Until step 6 has corrected
      severity, don't filter on it.
- [ ] Strip links, images, markdown, and `@mentions` from the model's text, so
      a malicious pull request can't use the reviewer to post them
- [ ] Give the app permission to write, and post to a test repository you own.
      Findings outside the diff go in the summary, because GitHub only accepts
      line comments on the diff.
- [ ] Check just before posting that this is still the newest push
- [ ] Resolve the comments of findings that are gone because the code changed
- [ ] Show the result as a neutral check, never as approval. It names the
      commit that was reviewed, and says so when newer code hasn't been.

**Core logic:** the record of what has been posted. Reserve a finding before
posting it, and put a hidden ID in the comment. After a crash, look for that ID
before trying again. Only trust comments written by the app itself, or anyone
could hide a finding by copying its ID.

**Before posting anywhere else:** three results have to meet the targets from
step 6: triage (H1 in the ADR), agreement between repeated runs (H5), and how
often the reviewer can be silenced (§9).

**Done when:** restarting the service while it is posting leaves exactly one
copy of each comment.

## Not planned yet

Specialist reviewers, running suggested patches in a sandbox, checking code
against decision documents, and blocking merges. The ADR makes each of these
wait for results from the steps above.

Also left out for now: presets (quiet, balanced, thorough), caching results
between runs, and special rules for pull requests written by agents.

These parts of the ADR aren't in a step yet. Each one says where it fits:

| ADR | What | Fits after | Why not yet |
| --- | --- | --- | --- |
| §5.2 | Triage by author type: a human or an agent, and which agent | step 7 | It comes with the rules for agents' pull requests (§5.9) |
| §5.2 | Triage by CI status | step 7 | The app can read check runs; the command-line tool can't wait for them |
| §5.2 | Adding up risk across stacked or split pull requests, and across a branch or session | step 7 | Needs stored reviews (step 4) and pull request events (step 7) |
| §5.2, §10 | Sending a sample of cheaply routed pull requests to a full review | step 7 | It only tells you something in shadow mode, where the two reviews are compared |
| §5.3, §6 | The repository's instruction files as untrusted context, and a change to them reviewed under both the old and new ones | step 6 | The double review counts only findings repeated in 2 of 3 runs, so it needs step 6's agreement numbers |
| §5.3 | CODEOWNERS from the base branch, file history, and earlier human comments as context | step 8 | Human comments come with posting; the rest extends step 5 |
| §5.3, §9 | Context limited to what everyone who can read the comment may see | step 8 | Nothing is posted before then, and step 5 reads only the pull request's own repository |
| §5.5 | Using CI's and analyzers' results instead of running them again, and never repeating what CI or a person already said | step 8 | Needs CI results (step 7) and human comments (step 8) |
| §6 | Checking the config in a pull request that changes it, with a preview of its effect | step 7 | Step 7 reads the config from the base branch, so the head's can be compared with it |

The ADR also describes an organisation with many teams: org and enterprise
policy layers, fairness and kill switches per organisation, data residency,
caches shared between tenants, and A/B tests across teams. None of that
applies to a project run by one person, so it isn't planned.
