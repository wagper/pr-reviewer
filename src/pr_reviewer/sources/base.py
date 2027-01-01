from dataclasses import dataclass
from typing import Protocol


# Findings are matched within a repository. A local diff doesn't say which
# one it comes from, so local diffs share this one.
LOCAL = "local"


@dataclass(frozen=True)
class Snapshot:
    """A diff and where it came from. The commits are None for local files.
    `source` names what was reviewed, so a later review of the same pull
    request or diff file can be compared with it."""

    diff: str
    source: str
    head_sha: str | None = None
    base_sha: str | None = None
    repository: str = LOCAL


class DiffSource(Protocol):
    def fetch(self) -> Snapshot: ...
