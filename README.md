# pr-reviewer

An AI code review system for pull requests at platform scale.

See [ADR-0002](docs/ADRs/adr-0002-ai-code-review-system.md) for the full
design, or [docs/ADRs/](docs/ADRs/) for short, single-topic summaries.

## Status

The design is accepted and implementation has just started. Today it is a
command-line tool that reviews a diff with a local model and prints the
findings. It never posts to GitHub. Each pull request first gets a tier
(skip, light, or full) from what its files are and how much code changed.
Findings about lines that aren't in the diff are dropped and counted. A
second review of the same pull request or diff file says which findings are
new, still open, or gone. It works with any model Ollama can run, and names
none of its own. Expect many wrong findings from small models.

## Usage

Needs [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com) running,
and a model to review with. There is no default model: set `model` in the
config file below, or pass `--model`.

```bash
ollama pull <model>

# Review a public GitHub PR
uv run pr-reviewer review-pr https://github.com/owner/repo/pull/123 --model <model>

# Review a local diff
git diff > my.diff
uv run pr-reviewer review-file my.diff --model <model>
```

[examples/local-test.toml](examples/local-test.toml) is the setup this project
is tested with on a laptop.

### Settings

Put any of these in a `pr-reviewer.toml` file in the folder you run from, or
pass another file with `--config`. `model` has no default. These are the
others:

```toml
ollama_url = "http://localhost:11434"
context_tokens = 32768      # shared by the diff and the answer
max_answer_tokens = 4096
timeout_seconds = 600
```

`light_model` picks a cheaper model for light reviews; unset, they use
`model`. `--model <name>` overrides the file for a single run, for every tier.
The settings that sort files for triage are below.

### Triage

Before anything is sent to a model, each changed file gets a class from its
path, and the pull request gets a tier. The output starts with the tier and
the reasons for it.

| Tier | When | Model |
| --- | --- | --- |
| full | Any high-risk file, instruction or automation file, or decision document. Or `full_review_lines` (50) or more changed lines of code. Or a diff that doesn't name its files. | `model` |
| light | Anything else that changes code or documents | `light_model` |
| skip | Only generated files and lockfiles | none |

Generated files and lockfiles are never sent to the model, and the review
lists them. A file that fits no class is code.

A diff too big for one call to the model is reviewed in several passes,
each with part of the diff. A file is split only if it doesn't fit in a pass
of its own, between hunks where it can. The review says how many passes it
took, because no pass sees the parts in other passes. Only a line longer
than the whole window is left out, and the review names its file.

Each class is a list of path patterns:

| Setting | Class | Built in | A config can |
| --- | --- | --- | --- |
| `high_risk_paths` | high-risk | authentication, sessions, secrets, cryptography | add |
| `automation_paths` | instructions and automation | agent instructions (`AGENTS.md`, `CLAUDE.md`, `.cursor/`, …), `.github/`, `CODEOWNERS`, `pr-reviewer.toml` | add |
| `decision_paths` | decision documents | `adr/`, `rfcs/`, `runbook*`, … | add |
| `document_paths` | documents | `*.md`, `*.markdown`, `*.rst`, `*.adoc` | remove |
| `generated_paths` | generated and lockfiles | nothing | set |

The full lists are in [config.py](src/pr_reviewer/config.py). Nothing built in
belongs to one language or tool, so a repository lists its own build files,
API contracts, lockfiles, and generated code. For Python and Java, naming the
language adds its lists ([python.toml](src/pr_reviewer/languages/python.toml),
[java.toml](src/pr_reviewer/languages/java.toml)), as if the config listed
them itself:

```toml
languages = ["python", "java"]
automation_paths = ["package.json", "Dockerfile"]
decision_paths = ["api/openapi.yaml", "proto/"]
generated_paths = ["package-lock.json", "/vendor/"]
full_review_lines = 30   # can only be lowered
```

The config names its languages; they're never detected from the pull
request's files. A language's generated files are skipped, and a pull request
mustn't be able to switch that on for itself. A language only adds to lists,
so naming one can't remove a built-in entry. To support another language, add
a file to [languages/](src/pr_reviewer/languages/).

For settings that protect the review, the most protective value wins. A
config's high-risk, automation, and decision lists add to the built-in ones,
so it can't remove a built-in entry. It can drop document patterns and lower
`full_review_lines`, but adding a document pattern or raising the limit is an
error. With nothing built in, `generated_paths` is whatever the config lists.

Patterns read like `.gitignore`, and case is ignored:

- With no `/`, or only one at the end, a pattern matches a name at any
  depth: `*.sql`, `migrations/`. Otherwise it matches from the root:
  `/vendor/`, `payments/*`, `src/**/billing`.
- `*` and `?` match within one name, and `**` any number of folders.
- Ending in `/`, a pattern matches only folders. A matching folder covers
  everything in it.
- There are no exceptions with `!`.

In `document_paths` and `generated_paths`, a pattern matches files, and
reaches into a folder only if it ends in `/`. That way a folder named
`notes.md/` can't turn the code in it into a document. Start generated folders
with `/`, because `vendor/` also matches `src/vendor/`.

Triage reads only paths and sizes. A risky change in an ordinarily named
file, such as a security fix in `utils.py`, gets a light review. A model that
scores risk comes later.

### Saved runs

Every review, including a failed one, is saved to `runs/` in the current
folder. A run holds the diff, the PR's commits, exactly what the model was
sent, the model's digest, the settings, the raw answer, and timing. `runs/`
ignores itself in git, because it holds other people's code.

```bash
# Repeat a saved run with its own diff, prompt, and settings
uv run pr-reviewer rerun runs/<id>.json
```

`review-pr` uses GitHub's API, which allows 60 requests an hour without a
token (each review uses two). Set `GITHUB_TOKEN` for more, or for private
repos.

### Findings over time

Each finding gets a number, such as `#4`, that it keeps in later reviews of
the same pull request or diff file. A review compares itself with the last
one and labels each finding:

- **new**: not seen in this pull request before.
- **still open**: raised again. A finding also stays open when the model
  doesn't repeat it, as long as its code and the review's setup (model,
  model version, prompt, settings) are unchanged.
- **gone**: its code changed, or the setup changed and the new setup didn't
  raise it. A model that doesn't say which version it is keeps nothing open
  that it doesn't raise again.

A finding is recognised by its repository, its file, and the code it points
at, with blank lines and spacing ignored. So it survives code moving up or
down and the model rewording it. It doesn't survive the model citing a
different range of lines, or giving it another category: those show as a new
finding next to the old one. Findings are kept in `runs/findings.db`.

```bash
# Hide a finding while its code stays the same
uv run pr-reviewer dismiss 4 --reason wrong  # or duplicate, nit, wont-fix, fixed-elsewhere

# List dismissed findings
uv run pr-reviewer dismissed
```

A dismissed finding stays dismissed in every pull request of the repository,
and every review says how many findings it hid. To review a local diff again,
regenerate the same file: `git diff > my.diff`.

## Development

```bash
uv run pytest
uv run mypy src
```

## Approach

- Start with one generalist reviewer agent inside a deterministic shell
  (ingestion, triage, context, verification, policy gate, publishing).
- Add specialist reviewers only where measurement shows they earn their cost.
- Configurable preferences, non-configurable safety guardrails.
- Phased rollout: shadow → opt-in advisory → default-on → blocking, each
  gated by pre-declared metrics.
