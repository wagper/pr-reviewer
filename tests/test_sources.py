import httpx
import pytest

from pr_reviewer.errors import PRReviewerError
from pr_reviewer.sources.github import GitHubPRDiffSource
from pr_reviewer.sources.local import LocalFileDiffSource

PR_URL = "https://github.com/pallets/flask/pull/1"


def fetch_pr(monkeypatch, reply: httpx.Response | Exception) -> str:
    def get(url, **kwargs):
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(httpx, "get", get)
    return GitHubPRDiffSource(PR_URL).fetch()


def test_fetches_pr_diff(monkeypatch):
    assert fetch_pr(monkeypatch, httpx.Response(200, text="diff")) == "diff"


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (httpx.Response(200, html="<html>an issue</html>"), "not a pull request"),
        (httpx.Response(404), "was not found"),
        (httpx.Response(406), "HTTP 406"),
        (httpx.ConnectError("offline"), "Could not reach GitHub"),
    ],
)
def test_github_failures_have_clear_messages(monkeypatch, reply, message):
    with pytest.raises(PRReviewerError, match=message):
        fetch_pr(monkeypatch, reply)


def test_rejects_urls_that_are_not_prs():
    with pytest.raises(PRReviewerError, match="Could not parse"):
        GitHubPRDiffSource("not-a-url")


def test_missing_file_has_a_clear_message(tmp_path):
    with pytest.raises(PRReviewerError, match="No such file"):
        LocalFileDiffSource(tmp_path / "missing.diff").fetch()


def test_reads_files_that_are_not_utf8(tmp_path):
    path = tmp_path / "latin1.diff"
    path.write_bytes("+café".encode("latin-1"))

    assert LocalFileDiffSource(path).fetch().startswith("+caf")
