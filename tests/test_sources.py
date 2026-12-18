import httpx
import pytest

from pr_reviewer.errors import PRReviewerError
from pr_reviewer.sources.github import GitHubPRDiffSource
from pr_reviewer.sources.local import LocalFileDiffSource

PR_URL = "https://github.com/pallets/flask/pull/1"
# Real PR descriptions can contain raw control characters.
PR_JSON = '{"head": {"sha": "h1"}, "base": {"sha": "b1"}, "body": "tab\there"}'


def fetch_pr(monkeypatch, *replies: httpx.Response | Exception):
    calls = []
    pending = list(replies)

    def get(url, headers, timeout):
        calls.append((url, headers["Accept"]))
        reply = pending.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(httpx, "get", get)
    return GitHubPRDiffSource(PR_URL).fetch(), calls


def test_fetches_the_diff_for_exactly_the_prs_commits(monkeypatch):
    snapshot, calls = fetch_pr(
        monkeypatch, httpx.Response(200, text=PR_JSON), httpx.Response(200, text="diff")
    )

    assert snapshot.diff == "diff"
    assert (snapshot.head_sha, snapshot.base_sha) == ("h1", "b1")
    assert snapshot.source == PR_URL
    assert calls[1] == (
        "https://api.github.com/repos/pallets/flask/compare/b1...h1",
        "application/vnd.github.diff",
    )


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (httpx.Response(404), "was not found"),
        (httpx.Response(403, headers={"x-ratelimit-remaining": "0"}), "rate limit"),
        (httpx.Response(500), "HTTP 500"),
        (httpx.ConnectError("offline"), "Could not reach GitHub"),
    ],
)
def test_github_failures_have_clear_messages(monkeypatch, reply, message):
    with pytest.raises(PRReviewerError, match=message):
        fetch_pr(monkeypatch, reply)


def test_rejects_urls_that_are_not_prs():
    with pytest.raises(PRReviewerError, match="Could not parse"):
        GitHubPRDiffSource("not-a-url")


def test_reads_a_local_file(tmp_path):
    path = tmp_path / "x.diff"
    path.write_text("diff")

    snapshot = LocalFileDiffSource(path).fetch()

    assert (snapshot.diff, snapshot.source, snapshot.head_sha) == ("diff", str(path), None)


def test_missing_file_has_a_clear_message(tmp_path):
    with pytest.raises(PRReviewerError, match="No such file"):
        LocalFileDiffSource(tmp_path / "missing.diff").fetch()


def test_reads_files_that_are_not_utf8(tmp_path):
    path = tmp_path / "latin1.diff"
    path.write_bytes("+café".encode("latin-1"))

    assert LocalFileDiffSource(path).fetch().diff.startswith("+caf")
