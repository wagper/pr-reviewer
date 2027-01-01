from pr_reviewer.clients.base import ModelClient, ModelReply
from pr_reviewer.config import Settings
from pr_reviewer.errors import ContextWindowExceededError
from pr_reviewer.runs import RunRecord, new_run
from pr_reviewer.schema import Tier
from pr_reviewer.sources.base import Snapshot

NO_FINDINGS = '{"findings": []}'


class FakeSource:
    def __init__(self, diff: str, source: str = "test.diff") -> None:
        self.snapshot = Snapshot(diff=diff, source=source)

    def fetch(self) -> Snapshot:
        return self.snapshot


class FakeClient:
    """Answers with a canned reply, and refuses diffs longer than max_chars."""

    def __init__(
        self,
        max_chars: int = 100_000,
        answer: str = NO_FINDINGS,
        complete: bool = True,
        digest: str | None = "sha256:abc",
        model: str = "fake-model",
    ) -> None:
        self.max_chars = max_chars
        self.answer = answer
        self.complete = complete
        self.digest = digest
        self.model = model
        # The last input it reviewed, and every input it was sent.
        self.sent: str | None = None
        self.calls: list[str] = []

    def review(self, system_prompt: str, diff: str) -> ModelReply:
        self.calls.append(diff)
        if len(diff) > self.max_chars:
            raise ContextWindowExceededError
        self.sent = diff
        return ModelReply(self.answer, self.complete, prompt_tokens=10, answer_tokens=5)

    def model_digest(self) -> str | None:
        return self.digest


def make_run() -> RunRecord:
    return new_run(Settings(), "prompt")


def every_tier(client: ModelClient) -> dict[Tier, ModelClient]:
    return {Tier.LIGHT: client, Tier.FULL: client}


def new_file_diff(*lines: str, path: str = "app.py") -> str:
    """A diff that adds a file with these lines, numbered from 1."""
    body = "".join(f"+{line}\n" for line in lines)
    return (
        f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n"
        f"+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n{body}"
    )
