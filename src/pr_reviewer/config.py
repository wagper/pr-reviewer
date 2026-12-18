"""Settings come from three layers: the defaults here, then the config file,
then command-line flags. For preferences the later layer wins. For settings
that protect the review, the most protective value wins (ADR-0002 §6)."""

import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from pr_reviewer.errors import PRReviewerError

DEFAULT_CONFIG_PATH = Path("pr-reviewer.toml")

# Paths that always get a full review. A config file can add to them but
# never remove one. Matching too much only costs a stronger model; missing a
# file sends security code to a weaker review.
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


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # Reviews every tier, unless light_model is set.
    model: str = "gemma3"
    # A cheaper model for light reviews.
    light_model: str | None = None
    ollama_url: str = "http://localhost:11434"
    # Ollama's own default window is small regardless of what the model supports.
    context_tokens: int = Field(default=32_768, gt=0)
    max_answer_tokens: int = Field(default=4_096, gt=0)
    # A full context window takes minutes to process on a laptop.
    timeout_seconds: float = Field(default=600, gt=0)
    high_risk_paths: tuple[str, ...] = Field(
        default=BUILT_IN_HIGH_RISK, validate_default=True
    )

    @model_validator(mode="after")
    def _answer_leaves_room_for_the_diff(self) -> Self:
        if self.max_answer_tokens >= self.context_tokens:
            raise ValueError("max_answer_tokens must be smaller than context_tokens")
        return self

    @field_validator("high_risk_paths")
    @classmethod
    def _as_a_set(cls, paths: tuple[str, ...]) -> tuple[str, ...]:
        # Sorted and without repeats, so listing the same paths in another
        # order gives the same settings and the same hash.
        return tuple(sorted(set(paths)))


def _both(earlier: Any, later: Any) -> Any:
    # A value that isn't a list is left for validation to reject.
    if isinstance(earlier, list | tuple) and isinstance(later, list | tuple):
        return [*earlier, *later]
    return later


# Settings that protect the review, with how to combine an earlier layer's
# value with a later one's so that the result protects at least as much as
# either. Every other setting is a preference.
MOST_PROTECTIVE: dict[str, Callable[[Any, Any], Any]] = {
    # More high-risk paths means more files get a full review.
    "high_risk_paths": _both,
}


def merge_layers(*layers: dict[str, Any]) -> dict[str, Any]:
    """Combine layers into one dict, and None means "not set". For a
    preference the later layer wins; for a setting that protects the review
    the most protective value wins."""
    result: dict[str, Any] = {}
    for layer in layers:
        for key, value in layer.items():
            if value is None:
                continue
            combine = MOST_PROTECTIVE.get(key)
            if combine and key in result:
                result[key] = combine(result[key], value)
            else:
                result[key] = value
    return result


def load_settings(config_path: Path | None, flags: dict[str, Any]) -> Settings:
    # The defaults are a layer too, so the file can't remove a built-in
    # high-risk path by listing its own.
    defaults = Settings().model_dump()
    merged = merge_layers(defaults, _read_config(config_path), flags)
    try:
        return Settings.model_validate(merged)
    except ValidationError as exc:
        raise PRReviewerError(f"Invalid settings: {_describe(exc)}") from exc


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
