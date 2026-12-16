"""Read-only: fetches a PR's diff via GitHub's public .diff endpoint.
Never posts anything back to GitHub."""

import os
import re

import httpx

PR_URL_RE = re.compile(
    r"github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/pull/(?P<number>\d+)"
)
DEFAULT_TIMEOUT = 30.0


class InvalidPRUrlError(ValueError):
    pass


def fetch_pr_diff(pr_url: str) -> str:
    match = PR_URL_RE.search(pr_url)
    if not match:
        raise InvalidPRUrlError(f"Could not parse a GitHub PR URL from: {pr_url}")

    url = (
        f"https://github.com/{match['owner']}/{match['repo']}"
        f"/pull/{match['number']}.diff"
    )
    headers = {}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    response = httpx.get(
        url, headers=headers, follow_redirects=True, timeout=DEFAULT_TIMEOUT
    )
    response.raise_for_status()
    return response.text
