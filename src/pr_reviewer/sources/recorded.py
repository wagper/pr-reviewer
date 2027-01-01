from pr_reviewer.errors import PRReviewerError
from pr_reviewer.runs import RunRecord
from pr_reviewer.sources.base import LOCAL, Snapshot
from pr_reviewer.sources.github import repository


class RecordedRunSource:
    """Replays the diff saved in an earlier run."""

    def __init__(self, run: RunRecord) -> None:
        if run.diff is None:
            raise PRReviewerError(f"Run {run.id} failed before it had a diff.")
        self.snapshot = Snapshot(
            diff=run.diff,
            source=run.source or run.id,
            head_sha=run.head_sha,
            base_sha=run.base_sha,
            # Runs saved before findings were tracked have no repository.
            repository=run.repository or repository(run.source or "") or LOCAL,
        )

    def fetch(self) -> Snapshot:
        return self.snapshot
