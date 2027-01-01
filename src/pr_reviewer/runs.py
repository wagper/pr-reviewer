"""Every review is saved with enough to repeat it and judge it later."""

import hashlib
import json
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError, model_validator

from pr_reviewer.config import Settings
from pr_reviewer.errors import PRReviewerError
from pr_reviewer.schema import Review

RUNS_DIR = Path("runs")


class ModelCall(BaseModel):
    """One request to the model, and what came back."""

    model_input: str
    raw_answer: str | None = None
    prompt_tokens: int | None = None
    answer_tokens: int | None = None
    # It didn't fit in the model's window, so nothing came back.
    too_large: bool = False


class RunRecord(BaseModel):
    id: str
    started_at: datetime
    duration_seconds: float | None = None
    rerun_of: str | None = None

    # What was reviewed, and the prompt. What each call sent is in `calls`.
    source: str | None = None
    repository: str | None = None
    head_sha: str | None = None
    base_sha: str | None = None
    diff: str | None = None
    system_prompt: str

    # How. The model is the one picked for the review's tier.
    settings: dict[str, Any]
    settings_hash: str
    model: str | None = None
    model_digest: str | None = None

    # What came back. A review too large for one call makes several.
    calls: list[ModelCall] = Field(default_factory=list)
    review: Review | None = None
    error: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _calls_of_older_runs(cls, data: Any) -> Any:
        """Runs saved before reviews had passes made one call, recorded at the
        top level. Step 6 needs those answers, so they move into `calls`."""
        if not isinstance(data, dict) or "calls" in data:
            return data
        data = dict(data)
        call = {key: data.pop(key, None) for key in _CALL_FIELDS}
        if call["model_input"] is not None:
            data["calls"] = [call]
        return data


_CALL_FIELDS = ("model_input", "raw_answer", "prompt_tokens", "answer_tokens")


def settings_hash(settings: dict[str, Any]) -> str:
    """A SHA-256 hex digest that depends only on the settings' contents."""
    # sort_keys sorts nested dicts too. Python's own hash() would differ
    # between processes.
    canonical = json.dumps(settings, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def new_run(
    settings: Settings, system_prompt: str, rerun_of: str | None = None
) -> RunRecord:
    started_at = datetime.now(UTC)
    values = settings.model_dump(mode="json")
    return RunRecord(
        id=f"{started_at:%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}",
        started_at=started_at,
        rerun_of=rerun_of,
        system_prompt=system_prompt,
        settings=values,
        settings_hash=settings_hash(values),
    )


def private_folder(folder: Path) -> None:
    """Makes the folder if needed. What goes in it contains other people's
    code, so it's kept out of any git repository."""
    folder.mkdir(parents=True, exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n")


def save_run(run: RunRecord, folder: Path = RUNS_DIR) -> Path:
    private_folder(folder)
    path = folder / f"{run.id}.json"
    path.write_text(run.model_dump_json(indent=2))
    return path


def load_run(path: Path) -> RunRecord:
    try:
        return RunRecord.model_validate_json(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise PRReviewerError(f"Cannot read {path}: {exc.strerror}") from exc
    except ValidationError as exc:
        raise PRReviewerError(f"{path} is not a saved run.") from exc
