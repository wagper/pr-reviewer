import pytest

from fakes import new_file_diff
from pr_reviewer.budget import CHARS_PER_TOKEN, input_budget, plan_passes, split_file
from pr_reviewer.config import Settings
from pr_reviewer.diff import NumberedFile, number_lines, split_by_file


def files_of(diff: str) -> list[NumberedFile]:
    return [number_lines(f) for f in split_by_file(diff)]


def hunks(*sizes: int, path: str = "app.py") -> NumberedFile:
    """A file with one hunk of each size, in lines of the same length."""
    body, start = "", 1
    for size in sizes:
        body += f"@@ -0,0 +{start},{size} @@\n"
        body += "".join(f"+line_{start + n:04} = {'x' * 30}\n" for n in range(size))
        start += size
    [file] = files_of(f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n{body}")
    return file


def numbered_rows(parts: list[NumberedFile]) -> list[tuple[int | None, int | None]]:
    return [(r.old, r.new) for part in parts for r in part.rows if r.code is not None]


def test_the_budget_leaves_room_for_the_prompt_and_the_answer():
    settings = Settings(context_tokens=1000, max_answer_tokens=200)

    assert input_budget(settings, "p" * 30) == 800 * CHARS_PER_TOKEN - 30


def test_a_diff_that_fits_is_one_pass_of_whole_files():
    files = files_of(new_file_diff("a = 1", path="a.py") + new_file_diff("b = 2", path="b.py"))

    plan = plan_passes(files, 10_000)

    assert plan.passes == [files]
    assert plan.skipped == []


def test_a_file_that_doesnt_fit_whats_left_starts_the_next_pass_whole():
    a, b, c = (hunks(5, path=p) for p in ("a.py", "b.py", "c.py"))

    plan = plan_passes([a, b, c], len(a.text) + len(b.text))

    assert plan.passes == [[a, b], [c]]


def test_splits_a_file_between_hunks_when_it_can():
    file = hunks(10, 10, 10)
    header = file.text[: file.text.index("@@")]

    parts, whole = split_file(file, len(file.text) // 2)

    assert whole
    assert len(parts) == 3
    for part in parts:
        assert part.text.startswith(header)
        assert part.text.count("@@ -0,0") == 1
        assert part.path == file.path


def test_splits_inside_a_hunk_that_is_too_big_repeating_its_at_line():
    file = hunks(60)
    at = file.rows[3].text

    parts, whole = split_file(file, len(file.text) // 4)

    assert whole and len(parts) >= 4
    assert all(part.rows[3].text == at for part in parts)


@pytest.mark.parametrize("divisor", [1, 2, 3, 5, 8, 13])
def test_every_line_is_in_exactly_one_part_and_no_part_is_too_big(divisor):
    file = hunks(7, 30, 2, 18)
    size = len(file.text) // divisor

    parts, whole = split_file(file, size)

    assert whole
    assert numbered_rows(parts) == numbered_rows([file])
    assert all(len(part.text) <= size for part in parts)


def test_each_part_shows_only_its_own_lines():
    file = hunks(10, 10)
    header = len(file.text[: file.text.index("@@")])
    # Room for the header and either hunk, but not both.
    size = header + (len(file.text) - header) // 2 + 10

    first, second = split_file(file, size)[0]

    assert first.lines.new == frozenset(range(1, 11))
    assert second.lines.new == frozenset(range(11, 21))
    assert set(second.new_code) == set(range(11, 21))
    assert (first.changed, second.changed) == (10, 10)


def test_text_before_the_file_header_goes_in_the_first_part_only():
    commit = "From abc\nSubject: a long commit message\n\n"
    [file] = files_of(commit + hunks(10, 10).text)

    first, second = split_file(file, len(file.text) // 2 + 60)[0]

    assert first.text.startswith(commit)
    assert second.text.startswith("diff --git ")


def test_a_line_too_long_for_a_part_is_left_out_and_the_rest_kept():
    [file] = files_of(new_file_diff("a = 1", "b = '" + "x" * 500 + "'", "c = 3"))

    parts, whole = split_file(file, 200)

    assert not whole
    assert [r.new for part in parts for r in part.rows if r.code] == [1, 3]


def test_a_file_without_hunks_is_whole_or_not_at_all():
    [file] = files_of("diff --git a/x.bin b/x.bin\nBinary files a/x.bin and b/x.bin differ\n")

    assert split_file(file, 1000) == ([file], True)
    assert split_file(file, 10) == ([], False)


def test_a_file_left_out_in_part_is_named():
    [file] = files_of(new_file_diff("a = 1", "b = '" + "x" * 500 + "'"))

    plan = plan_passes([file], 200)

    assert plan.skipped == ["app.py"]
    assert len(plan.passes) == 1


def test_no_files_make_no_passes():
    assert plan_passes([], 100).passes == []


def test_a_commit_message_too_long_to_fit_doesnt_stop_the_file_being_reviewed():
    commit = "Subject: " + "x" * 2000 + "\n\n"
    [file] = files_of(commit + hunks(10).text)

    parts, whole = split_file(file, 800)

    assert whole and parts
    assert all(part.text.startswith("diff --git ") for part in parts)


def test_small_hunks_share_a_part():
    file = hunks(5, 5, 5, 5)
    header = len(file.text[: file.text.index("@@")])
    # Room for the header and two hunks, but not three.
    size = header + (len(file.text) - header) // 2 + 10

    parts, _ = split_file(file, size)

    assert [part.text.count("@@ -0,0") for part in parts] == [2, 2]
