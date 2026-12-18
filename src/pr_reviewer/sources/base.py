from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Snapshot:
    """A diff and where it came from. The commits are None for local files."""

    diff: str
    source: str
    head_sha: str | None = None
    base_sha: str | None = None


class DiffSource(Protocol):
    def fetch(self) -> Snapshot: ...
