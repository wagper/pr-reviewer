"""Splits a diff into passes that each fit the model's window, so a pull
request too big for one review is still reviewed whole. ADR-0002 §5.8:
huge pull requests get reviewed in parts, and nothing is left out silently."""

from collections.abc import Sequence
from dataclasses import dataclass

from pr_reviewer.config import Settings
from pr_reviewer.diff import NumberedFile, Row, numbered

# Characters per token. Kept low, so a pass rarely turns out too large for
# the model. When one does, the client says so and the pass is split again.
CHARS_PER_TOKEN = 3


@dataclass(frozen=True)
class Plan:
    passes: list[list[NumberedFile]]
    # Files with a line too long for a pass of its own, which is left out.
    skipped: list[str]


def input_budget(settings: Settings, system_prompt: str) -> int:
    """How many characters of diff one pass can hold, leaving room for the
    system prompt and the answer."""
    tokens = settings.context_tokens - settings.max_answer_tokens
    return max(0, tokens * CHARS_PER_TOKEN - len(system_prompt))


def plan_passes(files: Sequence[NumberedFile], size: int) -> Plan:
    """Packs the files into passes of at most `size` characters, in order. A
    file that doesn't fit in what's left of a pass starts the next one. It is
    split only if it doesn't fit in a pass of its own."""
    passes: list[list[NumberedFile]] = []
    skipped: list[str] = []
    current: list[NumberedFile] = []
    used = 0
    for file in files:
        parts, whole = split_file(file, size)
        if not whole:
            skipped.append(file.path)
        for part in parts:
            if current and used + len(part.text) > size:
                passes.append(current)
                current, used = [], 0
            current.append(part)
            used += len(part.text)
    if current:
        passes.append(current)
    return Plan(passes, skipped)


def split_file(file: NumberedFile, size: int) -> tuple[list[NumberedFile], bool]:
    """Parts of the file of at most `size` characters, and whether they hold
    every line. It splits between hunks where it can, and otherwise between
    lines. Every part starts with the file's header, and a part that starts
    inside a hunk repeats the hunk's "@@" line. The line numbers in each
    line's gutter say where a part is."""
    if len(file.text) <= size:
        return [file], True

    start = next((i for i, row in enumerate(file.rows) if row.hunk), len(file.rows))
    header, body = list(file.rows[:start]), file.rows[start:]
    again = _file_header(header)
    # Text before the file's own header, such as a commit message, goes in
    # the first part only, and only if it leaves room.
    first = header if _width(header) < size else again

    chunks: list[list[Row]] = []
    current: list[Row] = []
    whole = True

    def room() -> int:
        return size - _width(again if chunks else first)

    for hunk in _hunks(body):
        if _width(current) + _width(hunk) <= room():
            current += hunk
            continue
        if current:
            chunks.append(current)
            current = []
        if _width(hunk) <= room():
            current = list(hunk)
            continue
        # Too big for a part of its own: split it between lines.
        at = hunk[0]
        piece = [at]
        for row in hunk[1:]:
            if _width(piece) + len(row.text) > room() and len(piece) > 1:
                chunks.append(piece)
                piece = [at]
            if _width(piece) + len(row.text) > room():
                whole = False
                continue
            piece.append(row)
        current = piece if len(piece) > 1 else []
    if current:
        chunks.append(current)

    if not body:
        whole = False
    parts = [
        numbered(file.path, (first if i == 0 else again) + chunk, file.old_path)
        for i, chunk in enumerate(chunks)
    ]
    return parts, whole


def _file_header(header: list[Row]) -> list[Row]:
    for i, row in enumerate(header):
        if row.text.startswith("diff --git "):
            return header[i:]
    return header


def _hunks(body: Sequence[Row]) -> list[list[Row]]:
    hunks: list[list[Row]] = []
    for row in body:
        if row.hunk or not hunks:
            hunks.append([row])
        else:
            hunks[-1].append(row)
    return hunks


def _width(rows: Sequence[Row]) -> int:
    return sum(len(row.text) for row in rows)
