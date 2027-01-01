"""Settings come from three layers: the defaults here, then the config file,
then command-line flags. For preferences the later layer wins. For settings
that protect the review, the most protective value wins (ADR-0002 §6)."""

import tomllib
from collections.abc import Callable
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Any, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from pr_reviewer.errors import PRReviewerError

DEFAULT_CONFIG_PATH = Path("pr-reviewer.toml")

# The built-in path lists name nothing that belongs to one language,
# ecosystem, or build tool, because a repository can be in any of them. Its
# config lists its own build files, lockfiles, and generated code, or names
# the languages whose lists are in LANGUAGES.

# Always get a full review. Matching too much only costs a stronger model;
# missing a file sends security code to a weaker review.
BUILT_IN_HIGH_RISK = (
    # Authentication, sessions, and access control. "*auth*" also matches
    # AUTHORS, a cheap false alarm.
    "*auth*", "*login*", "*logout*", "*password*", "*passwd*", "*session*",
    "*token*", "*jwt*", "*oidc*", "*saml*", "*csrf*", "*permission*", "*rbac*",
    # Secrets and cryptography
    "*secret*", "*credential*", "*crypt*", "*cipher*", ".env", ".env.*",
    "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*",
    # Security policy and input handling
    "*security*", "*saniti*",
)
# Text that steers what agents, reviewers, and CI do: it acts as code.
BUILT_IN_AUTOMATION = (
    # Instructions for coding agents and AI reviewers
    "AGENTS.md", "CLAUDE.md", "GEMINI.md", "SKILL.md", ".claude/", ".cursor/",
    ".cursorrules",
    # GitHub's own settings: workflows, actions, CODEOWNERS, Copilot
    # instructions. GitHub is where this tool reads pull requests.
    ".github/", "CODEOWNERS", "action.yml", "action.yaml",
    # This reviewer's own settings
    "pr-reviewer.toml",
)
# Decision records, proposals, and runbooks. API contracts come in too many
# formats to list, so a repository adds its own.
BUILT_IN_DECISIONS = (
    "adr/", "adrs/", "adr-*", "decisions/", "rfc/", "rfcs/", "rfc-*", "runbook*",
)
# Markup formats, which get a light review whatever their size.
BUILT_IN_DOCUMENTS = ("*.md", "*.markdown", "*.rst", "*.adoc")

# One file per language, named in a config as languages = ["python"].
LANGUAGES = files("pr_reviewer") / "languages"
# A language only adds to these lists, so naming one can't remove a built-in
# entry, add a document pattern, or raise a limit.
LANGUAGE_LISTS = (
    "high_risk_paths", "automation_paths", "decision_paths", "generated_paths",
)


def _as_patterns(patterns: tuple[str, ...]) -> tuple[str, ...]:
    for pattern in patterns:
        if not pattern.strip("/"):
            raise ValueError("a pattern can't be empty")
        if pattern.startswith("!"):
            # Read as a plain pattern, "!dist/keep.js" in generated_paths
            # would match nothing, and keep.js would still be skipped.
            raise ValueError(f"'{pattern}': exceptions with '!' aren't supported")
    # Sorted and without repeats, so listing the same patterns in another
    # order gives the same settings and the same hash.
    return tuple(sorted(set(patterns)))


Patterns = Annotated[tuple[str, ...], AfterValidator(_as_patterns)]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # Reviews every tier, unless light_model is set. No default: the tool
    # isn't tied to any model, so the config or --model names one.
    model: str | None = None
    # A cheaper model for light reviews.
    light_model: str | None = None
    ollama_url: str = "http://localhost:11434"
    # Ollama's own default window is small regardless of what the model supports.
    context_tokens: int = Field(default=32_768, gt=0)
    max_answer_tokens: int = Field(default=4_096, gt=0)
    # A full context window takes minutes to process on a laptop.
    timeout_seconds: float = Field(default=600, gt=0)

    # What each file class is, by path (ADR-0002 §5.2). triage.py has the
    # pattern rules.
    high_risk_paths: Patterns = Field(default=BUILT_IN_HIGH_RISK, validate_default=True)
    automation_paths: Patterns = Field(
        default=BUILT_IN_AUTOMATION, validate_default=True
    )
    decision_paths: Patterns = Field(default=BUILT_IN_DECISIONS, validate_default=True)
    document_paths: Patterns = Field(default=BUILT_IN_DOCUMENTS, validate_default=True)
    # Generated, vendored, and lock files, which are never sent to a model.
    generated_paths: Patterns = ()
    # This many changed lines of code, or more, get a full review. A guess
    # until step 6 measures triage on real pull requests.
    full_review_lines: int = Field(default=50, gt=0)

    @model_validator(mode="after")
    def _answer_leaves_room_for_the_diff(self) -> Self:
        if self.max_answer_tokens >= self.context_tokens:
            raise ValueError("max_answer_tokens must be smaller than context_tokens")
        return self


# The rules below leave a value of the wrong type for validation to reject.


def _more_paths(earlier: Any, later: Any) -> Any:
    if isinstance(earlier, list | tuple) and isinstance(later, list | tuple):
        return [*earlier, *later]
    return later


def _fewer_paths(earlier: Any, later: Any) -> Any:
    if not (isinstance(earlier, list | tuple) and isinstance(later, list | tuple)):
        return later
    # Case is ignored, as it is when matching.
    known = {pattern.lower() for pattern in earlier}
    added = [p for p in later if isinstance(p, str) and p.lower() not in known]
    if added:
        raise ValueError(
            f"can remove patterns but not add any: {', '.join(map(str, added))}"
        )
    return later


def _lower_limit(earlier: Any, later: Any) -> Any:
    if isinstance(earlier, int) and isinstance(later, int) and later > earlier:
        raise ValueError(f"can be lowered but not raised above {earlier}")
    return later


# Settings that protect the review, with how to combine an earlier layer's
# value with a later one's so that the result protects at least as much as
# either. Every other setting is a preference.
MOST_PROTECTIVE: dict[str, Callable[[Any, Any], Any]] = {
    # More of these means more files get a full review.
    "high_risk_paths": _more_paths,
    "automation_paths": _more_paths,
    "decision_paths": _more_paths,
    # More of these means more files get a light review, or none.
    "document_paths": _fewer_paths,
    "generated_paths": _fewer_paths,
    # A lower limit means more pull requests get a full review.
    "full_review_lines": _lower_limit,
}


def merge_layers(*layers: dict[str, Any]) -> dict[str, Any]:
    """Combine layers into one dict, and None means "not set". For a
    preference the later layer wins; for a setting that protects the review
    the most protective value wins. Raises ValueError, naming the setting,
    when a later layer tries to lower the protection."""
    result: dict[str, Any] = {}
    for layer in layers:
        for key, value in layer.items():
            if value is None:
                continue
            combine = MOST_PROTECTIVE.get(key)
            if combine and key in result:
                try:
                    result[key] = combine(result[key], value)
                except ValueError as exc:
                    raise ValueError(f"{key}: {exc}") from exc
            else:
                result[key] = value
    return result


def load_settings(config_path: Path | None, flags: dict[str, Any]) -> Settings:
    # The defaults are a layer too, so the file can't remove a built-in
    # high-risk path by listing its own. They have no opinion on generated
    # files, which depend on the repository's languages and tools, so the
    # file is the first layer to set those.
    defaults = Settings().model_dump(exclude={"generated_paths"})
    try:
        config = _with_languages(_read_config(config_path))
        merged = merge_layers(defaults, config, flags)
        return Settings.model_validate(merged)
    except ValidationError as exc:
        raise PRReviewerError(f"Invalid settings: {_describe(exc)}") from exc
    except ValueError as exc:
        raise PRReviewerError(f"Invalid settings: {exc}") from exc


def known_languages() -> list[str]:
    names = (f.name for f in LANGUAGES.iterdir())
    return sorted(n.removesuffix(".toml") for n in names if n.endswith(".toml"))


def _with_languages(config: dict[str, Any]) -> dict[str, Any]:
    """Adds the lists of each language the config names to its own lists, as
    if it listed them itself. The config chooses them, not the pull request:
    a language's generated files are skipped, and only the base branch may
    lower a review (ADR-0002 §6)."""
    names = config.get("languages", [])
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ValueError('languages: should be a list of names, such as ["python"]')
    unknown = [name for name in names if name not in known_languages()]
    if unknown:
        raise ValueError(
            f"languages: no lists for {', '.join(unknown)}. "
            f"There are lists for {', '.join(known_languages())}."
        )
    result = {key: value for key, value in config.items() if key != "languages"}
    for name in names:
        text = (LANGUAGES / f"{name}.toml").read_text(encoding="utf-8")
        lists = tomllib.loads(text)
        for key in LANGUAGE_LISTS:
            if key in lists:
                result[key] = _more_paths(lists[key], result.get(key, []))
    return result


def _read_config(path: Path | None) -> dict[str, Any]:
    if path is None:
        if not DEFAULT_CONFIG_PATH.exists():
            return {}
        path = DEFAULT_CONFIG_PATH
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise PRReviewerError(f"Cannot read {path}: {exc.strerror}") from exc
    except ValueError as exc:
        raise PRReviewerError(f"{path} is not valid TOML: {exc}") from exc


def _describe(error: ValidationError) -> str:
    problems = []
    for problem in error.errors():
        name = ".".join(str(part) for part in problem["loc"])
        if problem["type"] == "extra_forbidden":
            problems.append(f"unknown setting '{name}'")
        elif name:
            problems.append(f"{name}: {problem['msg']}")
        else:
            problems.append(problem["msg"])
    return "; ".join(problems)
