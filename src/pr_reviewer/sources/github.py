"""Read-only: fetches a pull request's diff through GitHub's API.
Never posts anything back to GitHub."""

import json
import os
import re

import httpx

from pr_reviewer.errors import PRReviewerError
from pr_reviewer.sources.base import Snapshot

PR_URL_RE = re.compile(
    r"github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/pull/(?P<number>\d+)"
)
API_URL = "https://api.github.com"
DEFAULT_TIMEOUT = 30.0


def repository(pr_url: str) -> str | None:
    """The repository a pull request URL belongs to, or None if it isn't one."""
    match = PR_URL_RE.search(pr_url)
    # GitHub ignores case in owner and repository names.
    return f"github.com/{match['owner']}/{match['repo']}".lower() if match else None


class GitHubPRDiffSource:
    def __init__(self, pr_url: str) -> None:
        match = PR_URL_RE.search(pr_url)
        if not match:
            raise PRReviewerError(f"Could not parse a GitHub PR URL from: {pr_url}")
        # Lowercased, so every spelling of a pull request is the same one.
        self.owner = match["owner"].lower()
        self.repo = match["repo"].lower()
        self.number = match["number"]

    def fetch(self) -> Snapshot:
        repo = f"{API_URL}/repos/{self.owner}/{self.repo}"
        pr = json.loads(
            # PR descriptions can contain control characters, which strict
            # JSON parsing rejects.
            self._get(f"{repo}/pulls/{self.number}", "application/vnd.github+json"),
            strict=False,
        )
        head, base = pr["head"]["sha"], pr["base"]["sha"]
        # Comparing the exact commits guarantees the diff matches them, even if
        # someone pushes in between. GitHub gives the same diff as the PR's.
        diff = self._get(f"{repo}/compare/{base}...{head}", "application/vnd.github.diff")
        return Snapshot(
            diff=diff,
            source=f"https://github.com/{self.owner}/{self.repo}/pull/{self.number}",
            head_sha=head,
            base_sha=base,
            repository=f"github.com/{self.owner}/{self.repo}",
        )

    def _get(self, url: str, accept: str) -> str:
        headers = {"Accept": accept}
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"

        try:
            response = httpx.get(url, headers=headers, timeout=DEFAULT_TIMEOUT)
        except httpx.RequestError as exc:
            raise PRReviewerError(f"Could not reach GitHub: {exc}") from exc

        name = f"{self.owner}/{self.repo}#{self.number}"
        if response.status_code == 404:
            raise PRReviewerError(
                f"{name} was not found. It may not be a pull request, or the "
                "repo may be private (set GITHUB_TOKEN)."
            )
        if response.headers.get("x-ratelimit-remaining") == "0":
            raise PRReviewerError(
                "GitHub's rate limit was reached. Set GITHUB_TOKEN for a higher limit."
            )
        if response.is_error:
            raise PRReviewerError(
                f"GitHub returned HTTP {response.status_code} for {name}."
            )
        return response.text
