import re
from dataclasses import dataclass

FILE_START_RE = re.compile(r"^(?=diff --git )", re.MULTILINE)
PATH_RE = re.compile(r'^diff --git .* "?b/(.+?)"?$', re.MULTILINE)
HEADER_RE = re.compile(r"^diff --git (.+)$", re.MULTILINE)
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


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


@dataclass(frozen=True)
class ShownLines:
    """Line numbers that appear in a file's diff, in the old and new version."""

    old: frozenset[int]
    new: frozenset[int]


@dataclass(frozen=True)
class NumberedFile:
    path: str
    text: str
    lines: ShownLines


def number_lines(file: FileDiff) -> NumberedFile:
    """Prefixes each line inside a hunk with its old and new line numbers, so
    the model can cite them instead of counting."""
    out: list[str] = []
    old_shown: set[int] = set()
    new_shown: set[int] = set()
    old = new = old_left = new_left = 0

    for line in file.text.splitlines(keepends=True):
        header = HUNK_RE.match(line)
        if header:
            old, new = int(header[1]), int(header[3])
            # A count of 1 may be left out: "@@ -3 +3 @@".
            old_left = int(header[2] or 1)
            new_left = int(header[4] or 1)
            out.append(line)
        elif not (old_left or new_left) or line.startswith("\\"):
            # Outside a hunk, or "\ No newline at end of file". Counting the
            # hunk's lines stops a trailer such as "-- " being read as a removal.
            out.append(line)
        elif line.startswith("-"):
            out.append(_gutter(old, None, line))
            old_shown.add(old)
            old, old_left = old + 1, old_left - 1
        elif line.startswith("+"):
            out.append(_gutter(None, new, line))
            new_shown.add(new)
            new, new_left = new + 1, new_left - 1
        else:
            # Unchanged. Some tools strip the leading space from blank lines.
            out.append(_gutter(old, new, line))
            old_shown.add(old)
            new_shown.add(new)
            old, old_left = old + 1, old_left - 1
            new, new_left = new + 1, new_left - 1

    lines = ShownLines(old=frozenset(old_shown), new=frozenset(new_shown))
    return NumberedFile(path=file.path, text="".join(out), lines=lines)


def _gutter(old: int | None, new: int | None, line: str) -> str:
    return f"{'' if old is None else old:>5} {'' if new is None else new:>5} | {line}"


def _path(section: str) -> str:
    # The fallback covers diffs made with --no-prefix or custom prefixes.
    match = PATH_RE.search(section) or HEADER_RE.search(section)
    assert match is not None
    return match[1]
