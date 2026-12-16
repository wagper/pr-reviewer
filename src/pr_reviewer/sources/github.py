"""Read-only: fetches a PR's diff via GitHub's public .diff endpoint.
Never posts anything back to GitHub."""

import os
import re

import httpx

from pr_reviewer.errors import PRReviewerError

PR_URL_RE = re.compile(
    r"github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/pull/(?P<number>\d+)"
)
DEFAULT_TIMEOUT = 30.0


class GitHubPRDiffSource:
    def __init__(self, pr_url: str) -> None:
        match = PR_URL_RE.search(pr_url)
        if not match:
            raise PRReviewerError(f"Could not parse a GitHub PR URL from: {pr_url}")
        self.owner = match["owner"]
        self.repo = match["repo"]
        self.number = match["number"]

    def fetch(self) -> str:
        name = f"{self.owner}/{self.repo}#{self.number}"
        url = f"https://github.com/{self.owner}/{self.repo}/pull/{self.number}.diff"
        headers = {}
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"

        try:
            response = httpx.get(
                url, headers=headers, follow_redirects=True, timeout=DEFAULT_TIMEOUT
            )
        except httpx.RequestError as exc:
            raise PRReviewerError(f"Could not reach GitHub: {exc}") from exc

        if response.status_code == 404:
            raise PRReviewerError(f"{name} was not found, or the repo is private.")
        if response.is_error:
            raise PRReviewerError(
                f"GitHub returned HTTP {response.status_code} for {name}."
            )
        # GitHub redirects issue numbers to the issue's web page with a 200.
        if "text/html" in response.headers.get("content-type", ""):
            raise PRReviewerError(f"{name} is not a pull request.")
        return response.text
