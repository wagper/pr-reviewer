from pathlib import Path

from pr_reviewer.errors import PRReviewerError
from pr_reviewer.sources.base import Snapshot


class LocalFileDiffSource:
    def __init__(self, path: Path) -> None:
        self.path = path

    def fetch(self) -> Snapshot:
        try:
            # Diffs can include files in any encoding.
            diff = self.path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise PRReviewerError(f"Cannot read {self.path}: {exc.strerror}") from exc
        # Resolved, so "x.diff" and "./x.diff" are the same diff file.
        return Snapshot(diff=diff, source=str(self.path.resolve()))
