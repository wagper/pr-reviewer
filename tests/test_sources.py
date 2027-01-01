from pathlib import Path

import httpx
import pytest

from fakes import make_run
from pr_reviewer.errors import PRReviewerError
from pr_reviewer.sources.github import GitHubPRDiffSource
from pr_reviewer.sources.local import LocalFileDiffSource
from pr_reviewer.sources.recorded import RecordedRunSource

PR_URL = "https://github.com/pallets/flask/pull/1"
# Real PR descriptions can contain raw control characters.
PR_JSON = '{"head": {"sha": "h1"}, "base": {"sha": "b1"}, "body": "tab\there"}'


def fetch_pr(monkeypatch, *replies: httpx.Response | Exception, url: str = PR_URL):
    calls = []
    pending = list(replies)

    def get(url, headers, timeout):
        calls.append((url, headers["Accept"]))
        reply = pending.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(httpx, "get", get)
    return GitHubPRDiffSource(url).fetch(), calls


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


def test_a_pr_is_the_same_however_its_url_is_spelled(monkeypatch):
    snapshot, calls = fetch_pr(
        monkeypatch, httpx.Response(200, text=PR_JSON), httpx.Response(200, text="d"),
        url="https://github.com/Pallets/Flask/pull/1",
    )

    assert (snapshot.source, snapshot.repository) == (PR_URL, "github.com/pallets/flask")


def test_rejects_urls_that_are_not_prs():
    with pytest.raises(PRReviewerError, match="Could not parse"):
        GitHubPRDiffSource("not-a-url")


def test_reads_a_local_file(tmp_path):
    path = tmp_path / "x.diff"
    path.write_text("diff")

    snapshot = LocalFileDiffSource(path).fetch()

    assert (snapshot.diff, snapshot.source, snapshot.head_sha) == ("diff", str(path), None)
    assert snapshot.repository == "local"


def test_a_local_file_is_the_same_however_its_path_is_written(tmp_path, monkeypatch):
    (tmp_path / "x.diff").write_text("diff")
    monkeypatch.chdir(tmp_path)

    sources = {
        LocalFileDiffSource(Path(p)).fetch().source
        for p in ("x.diff", "./x.diff", tmp_path / "x.diff")
    }

    assert sources == {str((tmp_path / "x.diff").resolve())}


def test_missing_file_has_a_clear_message(tmp_path):
    with pytest.raises(PRReviewerError, match="No such file"):
        LocalFileDiffSource(tmp_path / "missing.diff").fetch()


def test_reads_files_that_are_not_utf8(tmp_path):
    path = tmp_path / "latin1.diff"
    path.write_bytes("+café".encode("latin-1"))

    assert LocalFileDiffSource(path).fetch().diff.startswith("+caf")


@pytest.mark.parametrize(
    ("source", "repository"),
    [(PR_URL, "github.com/pallets/flask"), ("/tmp/x.diff", "local"), (None, "local")],
)
def test_a_run_saved_without_a_repository_gets_one_from_its_source(source, repository):
    run = make_run()
    run.diff, run.source = "diff", source

    assert RecordedRunSource(run).fetch().repository == repository


def test_a_recorded_run_keeps_its_repository():
    run = make_run()
    run.diff, run.source, run.repository = "diff", "/tmp/x.diff", "github.com/o/r"

    assert RecordedRunSource(run).fetch().repository == "github.com/o/r"
