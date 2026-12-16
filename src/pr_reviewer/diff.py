import re
from dataclasses import dataclass

FILE_START_RE = re.compile(r"^(?=diff --git )", re.MULTILINE)
PATH_RE = re.compile(r'^diff --git .* "?b/(.+?)"?$', re.MULTILINE)
HEADER_RE = re.compile(r"^diff --git (.+)$", re.MULTILINE)


@dataclass(frozen=True)
class FileDiff:
    path: str
    text: str


def split_by_file(diff: str) -> list[FileDiff]:
    if not diff.strip():
        return []

    preamble, *sections = FILE_START_RE.split(diff)
    if not sections:
        return [FileDiff(path="(whole diff)", text=diff)]

    files = [FileDiff(path=_path(section), text=section) for section in sections]
    files[0] = FileDiff(path=files[0].path, text=preamble + files[0].text)
    return files


def _path(section: str) -> str:
    # The fallback covers diffs made with --no-prefix or custom prefixes.
    match = PATH_RE.search(section) or HEADER_RE.search(section)
    assert match is not None
    return match[1]
