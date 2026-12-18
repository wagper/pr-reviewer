"""Settings come from three layers: the defaults here, then the config file,
then command-line flags. The later layer wins."""

import tomllib
from pathlib import Path
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from pr_reviewer.errors import PRReviewerError

DEFAULT_CONFIG_PATH = Path("pr-reviewer.toml")


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model: str = "gemma3"
    ollama_url: str = "http://localhost:11434"
    # Ollama's own default window is small regardless of what the model supports.
    context_tokens: int = Field(default=32_768, gt=0)
    max_answer_tokens: int = Field(default=4_096, gt=0)
    # A full context window takes minutes to process on a laptop.
    timeout_seconds: float = Field(default=600, gt=0)

    @model_validator(mode="after")
    def _answer_leaves_room_for_the_diff(self) -> Self:
        if self.max_answer_tokens >= self.context_tokens:
            raise ValueError("max_answer_tokens must be smaller than context_tokens")
        return self


def merge_layers(*layers: dict[str, Any]) -> dict[str, Any]:
    """Combine layers into one dict. Later layers win, and None means "not set"."""
    result = {}
    for layer in layers:
        for key, value in layer.items():
            if value is not None:
                result[key] = value
    return result


def load_settings(config_path: Path | None, flags: dict[str, Any]) -> Settings:
    merged = merge_layers(_read_config(config_path), flags)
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
