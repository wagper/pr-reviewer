from pathlib import Path

from pr_reviewer.errors import PRReviewerError


class LocalFileDiffSource:
    def __init__(self, path: Path) -> None:
        self.path = path

    def fetch(self) -> str:
        try:
            # Diffs can include files in any encoding.
            return self.path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise PRReviewerError(f"Cannot read {self.path}: {exc.strerror}") from exc
