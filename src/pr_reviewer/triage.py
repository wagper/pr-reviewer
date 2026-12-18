"""Decides how much review a diff gets, from what its files are and how much
code changed. ADR-0002 §5.2. Rules only: the small model that scores risk
waits until step 6 can set its thresholds.

Triage is biased toward reviewing too much, because sending a dangerous
change to a cheap review costs far more than over-reviewing a routine one."""

from collections.abc import Iterable, Sequence
from fnmatch import fnmatchcase

from pr_reviewer.diff import WHOLE_DIFF, NumberedFile
from pr_reviewer.schema import FileClass, Tier, Triage

# This many changed lines of code, or more, get a full review. A guess until
# step 6 measures triage on real pull requests.
FULL_REVIEW_LINES = 50

# Patterns for the classes that add scrutiny. They match any folder or file
# in the path, and err toward matching.
INSTRUCTIONS_AND_AUTOMATION = (
    # Instructions for coding agents and AI reviewers
    "agents.md", "claude.md", "gemini.md", "skill.md", "copilot-instructions.md",
    "*.instructions.md", "*.prompt.md", ".cursorrules", ".cursor", ".claude",
    ".windsurfrules", ".clinerules",
    # Who must approve, and what runs on every push
    "codeowners", ".github/workflows", ".github/actions", "action.yml",
    "action.yaml", ".gitlab-ci.yml", ".circleci", "jenkinsfile",
    "azure-pipelines.yml", ".travis.yml", ".pre-commit-config.yaml",
    "dependabot.yml", "renovate.json",
    # Builds, dependencies, and tool settings, including this reviewer's own
    "pyproject.toml", "setup.py", "setup.cfg", "requirements*.txt",
    "requirements", "tox.ini", "noxfile.py", "makefile", "dockerfile*",
    "docker-compose*", "*.tf",
    "package.json", ".npmrc", "tsconfig*.json", "cargo.toml", "go.mod",
    "gemfile", "pom.xml", "build.gradle*", "pr-reviewer.toml",
)
DECISION_DOCUMENTS = (
    # Decision records, proposals, and runbooks
    "adr", "adrs", "adr-*", "decisions", "rfc", "rfcs", "rfc-*", "runbook*",
    # API contracts
    "openapi.*", "swagger.*", "*.proto",
)

# Patterns for the classes that reduce scrutiny. They match the file's own
# name, never a folder, and err toward not matching: a pattern that matched
# too much here would hide code from review.
DOCUMENTS = (
    "*.md", "*.markdown", "*.rst", "*.adoc", "readme", "changelog", "changes",
    "history", "authors", "contributors", "license", "licence", "copying",
    "notice",
)
# Recognised by name only, never by a "generated" comment in the file: the
# author of a pull request controls its content, so a comment would let them
# switch off review of any file.
GENERATED = (
    # Lockfiles
    "uv.lock", "poetry.lock", "pdm.lock", "pipfile.lock", "package-lock.json",
    "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock",
    "bun.lockb", "cargo.lock", "gemfile.lock", "composer.lock", "go.sum",
    "mix.lock", "pubspec.lock", "podfile.lock", "packages.lock.json",
    "flake.lock", "deno.lock",
    # Build output and generated code
    "*.min.js", "*.min.css", "*.js.map", "*.css.map", "*_pb2.py", "*_pb2.pyi",
    "*_pb2_grpc.py", "*.pb.go",
)

LABELS = {
    FileClass.HIGH_RISK: "high-risk",
    FileClass.INSTRUCTIONS_AND_AUTOMATION: "instructions and automation",
    FileClass.DECISION_DOCUMENT: "decision documents",
}


def triage(files: Sequence[NumberedFile], high_risk_paths: Iterable[str]) -> Triage:
    """Picks a tier from each file's class and how much code changed.

    One file that needs a full review is enough to give the whole diff one.
    A file of an unknown kind counts as code, and a tie goes to the higher
    tier."""
    high_risk = tuple(high_risk_paths)
    classes: dict[str, FileClass] = {}
    for file in files:
        # A renamed file is judged by both names, so moving code out of a
        # high-risk folder doesn't lower its review.
        names = [file.path, file.old_path] if file.old_path else [file.path]
        found = [classify(name, high_risk) for name in names]
        if file.path in classes:
            found.append(classes[file.path])
        classes[file.path] = strictest(found)

    reasons = []
    for file_class, label in LABELS.items():
        paths = [path for path, its_class in classes.items() if its_class is file_class]
        if paths:
            reasons.append(f"{label}: {_some(paths)}")
    if any(file.path == WHOLE_DIFF for file in files):
        reasons.append("the diff doesn't name its files, so any could be high-risk")
    code_lines = sum(f.changed for f in files if classes[f.path] is FileClass.CODE)
    if code_lines >= FULL_REVIEW_LINES:
        reasons.append(
            f"{code_lines} changed lines of code; "
            f"{FULL_REVIEW_LINES} or more get a full review"
        )
    if reasons:
        return Triage(tier=Tier.FULL, reasons=reasons, classes=classes)

    if FileClass.CODE in classes.values():
        reason = (
            f"{code_lines} changed lines of code; "
            f"fewer than {FULL_REVIEW_LINES} get a light review"
        )
        return Triage(tier=Tier.LIGHT, reasons=[reason], classes=classes)
    if FileClass.DOCUMENT in classes.values():
        others = " and generated files" if FileClass.GENERATED in classes.values() else ""
        reason = f"only documents{others} changed"
        return Triage(tier=Tier.LIGHT, reasons=[reason], classes=classes)
    reason = "only generated files and lockfiles changed"
    return Triage(tier=Tier.SKIP, reasons=[reason], classes=classes)


def classify(path: str, high_risk_paths: Iterable[str]) -> FileClass:
    """The strictest class the path fits, or code if it fits none, so a file
    of an unknown kind is still reviewed."""
    if _matches_any_part(path, high_risk_paths):
        return FileClass.HIGH_RISK
    if _matches_any_part(path, INSTRUCTIONS_AND_AUTOMATION):
        return FileClass.INSTRUCTIONS_AND_AUTOMATION
    if _matches_any_part(path, DECISION_DOCUMENTS):
        return FileClass.DECISION_DOCUMENT
    if _matches_name(path, DOCUMENTS):
        return FileClass.DOCUMENT
    if _matches_name(path, GENERATED):
        return FileClass.GENERATED
    return FileClass.CODE


def strictest(classes: Iterable[FileClass]) -> FileClass:
    order = list(FileClass)
    return min(classes, key=order.index)


def next_to_drop(
    files: Sequence[NumberedFile], classes: dict[str, FileClass]
) -> NumberedFile:
    """The file to leave out when the diff doesn't fit: the least strict
    class first, and the largest within it, which keeps the most files."""
    order = list(FileClass)
    return max(files, key=lambda f: (order.index(classes[f.path]), len(f.text)))


def _matches_any_part(path: str, patterns: Iterable[str]) -> bool:
    """A pattern without "/" matches any folder or file name in the path. One
    with "/" matches from the root, including everything inside a matching
    folder. "*" can match across folders, and case is ignored."""
    parts = path.lower().split("/")
    folders_and_path = ["/".join(parts[: i + 1]) for i in range(len(parts))]
    for pattern in patterns:
        # Read like .gitignore, but erring toward matching more: a leading or
        # trailing "/" doesn't restrict the match, and "**/" is just "*".
        pattern = pattern.lower().strip("/").replace("**/", "*")
        candidates = folders_and_path if "/" in pattern else parts
        if any(fnmatchcase(candidate, pattern) for candidate in candidates):
            return True
    return False


def _matches_name(path: str, patterns: Iterable[str]) -> bool:
    name = path.lower().rsplit("/", 1)[-1]
    return any(fnmatchcase(name, pattern) for pattern in patterns)


def _some(paths: list[str], limit: int = 5) -> str:
    shown = ", ".join(paths[:limit])
    return shown if len(paths) <= limit else f"{shown}, and {len(paths) - limit} more"
