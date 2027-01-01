import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

FILE_START_RE = re.compile(r"^(?=diff --git )", re.MULTILINE)
PATH_RE = re.compile(r'^diff --git .* "?b/(.+?)"?$', re.MULTILINE)
HEADER_RE = re.compile(r"^diff --git (.+)$", re.MULTILINE)
RENAME_FROM_RE = re.compile(r'^rename from "?(.+?)"?$', re.MULTILINE)
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

# The path given to a diff without "diff --git" headers, whose files are unknown.
WHOLE_DIFF = "(whole diff)"


@dataclass(frozen=True)
class FileDiff:
    path: str
    text: str
    # Where the file was before a rename; None if it wasn't renamed.
    old_path: str | None = None


def split_by_file(diff: str) -> list[FileDiff]:
    if not diff.strip():
        return []

    preamble, *sections = FILE_START_RE.split(diff)
    if not sections:
        return [FileDiff(path=WHOLE_DIFF, text=diff)]

    files = [
        FileDiff(path=_path(section), text=section, old_path=_old_path(section))
        for section in sections
    ]
    files[0] = replace(files[0], text=preamble + files[0].text)
    return files


@dataclass(frozen=True)
class ShownLines:
    """Line numbers that appear in a file's diff, in the old and new version."""

    old: frozenset[int]
    new: frozenset[int]


@dataclass(frozen=True)
class Row:
    """One line of a file's diff, as the model is sent it."""

    text: str
    # Its line numbers; both for an unchanged line, none outside a hunk.
    old: int | None = None
    new: int | None = None
    # The code, without the diff's "+", "-", or " "; None outside a hunk.
    code: str | None = None
    # An "@@" line, where a hunk starts.
    hunk: bool = False


@dataclass(frozen=True)
class NumberedFile:
    path: str
    text: str
    lines: ShownLines
    # Added plus removed lines, which triage uses to size the change.
    changed: int = 0
    old_path: str | None = None
    # The code on each shown line, without the diff's "+", "-", or " ".
    old_code: dict[int, str] = field(default_factory=dict, hash=False)
    new_code: dict[int, str] = field(default_factory=dict, hash=False)
    rows: tuple[Row, ...] = ()


def number_lines(file: FileDiff) -> NumberedFile:
    """Prefixes each line inside a hunk with its old and new line numbers, so
    the model can cite them instead of counting."""
    rows: list[Row] = []
    old = new = old_left = new_left = 0

    for line in file.text.splitlines(keepends=True):
        header = HUNK_RE.match(line)
        if header:
            old, new = int(header[1]), int(header[3])
            # A count of 1 may be left out: "@@ -3 +3 @@".
            old_left = int(header[2] or 1)
            new_left = int(header[4] or 1)
            rows.append(Row(line, hunk=True))
        elif not (old_left or new_left) or line.startswith("\\"):
            # Outside a hunk, or "\ No newline at end of file". Counting the
            # hunk's lines stops a trailer such as "-- " being read as a removal.
            rows.append(Row(line))
        elif line.startswith("-"):
            rows.append(Row(_gutter(old, None, line), old=old, code=_code(line)))
            old, old_left = old + 1, old_left - 1
        elif line.startswith("+"):
            rows.append(Row(_gutter(None, new, line), new=new, code=_code(line)))
            new, new_left = new + 1, new_left - 1
        else:
            # Unchanged. Some tools strip the leading space from blank lines.
            rows.append(Row(_gutter(old, new, line), old=old, new=new, code=_code(line)))
            old, old_left = old + 1, old_left - 1
            new, new_left = new + 1, new_left - 1

    return numbered(file.path, rows, file.old_path)


def numbered(
    path: str, rows: Sequence[Row], old_path: str | None = None
) -> NumberedFile:
    """A file made of these rows, which can be a part of a file's diff."""
    old_code = {r.old: r.code for r in rows if r.old is not None and r.code is not None}
    new_code = {r.new: r.code for r in rows if r.new is not None and r.code is not None}
    changed = sum(1 for r in rows if (r.old is None) != (r.new is None))
    return NumberedFile(
        path=path,
        text="".join(r.text for r in rows),
        lines=ShownLines(old=frozenset(old_code), new=frozenset(new_code)),
        changed=changed,
        old_path=old_path,
        old_code=old_code,
        new_code=new_code,
        rows=tuple(rows),
    )


def _code(line: str) -> str:
    return line[1:].rstrip("\r\n") if line[:1] in ("+", "-", " ") else line.rstrip("\r\n")


def _gutter(old: int | None, new: int | None, line: str) -> str:
    return f"{'' if old is None else old:>5} {'' if new is None else new:>5} | {line}"


def _path(section: str) -> str:
    # The fallback covers diffs made with --no-prefix or custom prefixes.
    match = PATH_RE.search(section) or HEADER_RE.search(section)
    assert match is not None
    return match[1]


def _old_path(section: str) -> str | None:
    # Lines inside a hunk start with a space, "+", "-", or "\", so only the
    # file's header can match.
    match = RENAME_FROM_RE.search(section)
    return match[1] if match else None
