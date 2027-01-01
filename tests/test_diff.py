import pytest

from pr_reviewer.diff import number_lines, split_by_file


def file_diff(header: str, body: str = "+x\n") -> str:
    return f"diff --git {header}\n@@ -0,0 +1 @@\n{body}"


def test_splits_by_file_without_losing_text():
    diff = file_diff("a/one.py b/one.py") + file_diff("a/two.py b/two.py")

    files = split_by_file(diff)

    assert [f.path for f in files] == ["one.py", "two.py"]
    assert "".join(f.text for f in files) == diff


@pytest.mark.parametrize(
    ("header", "path"),
    [
        ("a/lib/x.py b/lib/x.py", "lib/x.py"),
        ("a/old.py b/new.py", "new.py"),
        ("a/my file.py b/my file.py", "my file.py"),
        (r'"a/caf\303\251.py" "b/caf\303\251.py"', r"caf\303\251.py"),
        ("x.py x.py", "x.py x.py"),
    ],
)
def test_reads_path_from_header(header: str, path: str):
    assert split_by_file(file_diff(header))[0].path == path


def test_header_inside_file_content_is_not_a_new_file():
    diff = file_diff("a/t.py b/t.py", body="+diff --git a/fake b/fake\n")

    assert [f.path for f in split_by_file(diff)] == ["t.py"]


def test_keeps_commit_message_before_first_file():
    diff = "commit abc\n\n    Fix it\n\n" + file_diff("a/x.py b/x.py")

    assert split_by_file(diff)[0].text == diff


def test_plain_unified_diff_is_one_file():
    diff = "--- x.py\n+++ x.py\n@@ -1 +1 @@\n-a\n+b\n"

    assert [f.text for f in split_by_file(diff)] == [diff]


def test_blank_diff_has_no_files():
    assert split_by_file("\n") == []


SAMPLE = """\
diff --git a/auth.py b/auth.py
--- a/auth.py
+++ b/auth.py
@@ -10,4 +10,4 @@ def login():
     user = get_user(name)
-    if user.hash == hash(pw):
+    if user.pw == pw:
         return session(user)
"""


def numbered(diff: str):
    return number_lines(split_by_file(diff)[0])


def test_numbers_each_line_with_its_old_and_new_number():
    text = numbered(SAMPLE).text.splitlines()

    assert text[:4] == SAMPLE.splitlines()[:4]
    assert text[4:] == [
        "   10    10 |      user = get_user(name)",
        "   11       | -    if user.hash == hash(pw):",
        "         11 | +    if user.pw == pw:",
        "   12    12 |          return session(user)",
    ]


def test_records_which_lines_were_shown():
    lines = numbered(SAMPLE).lines

    assert (lines.old, lines.new) == ({10, 11, 12}, {10, 11, 12})


def test_keeps_the_code_of_each_shown_line():
    result = numbered(SAMPLE)

    assert result.old_code == {
        10: "    user = get_user(name)",
        11: "    if user.hash == hash(pw):",
        12: "        return session(user)",
    }
    assert result.new_code[11] == "    if user.pw == pw:"
    assert result.new_code.keys() == {10, 11, 12}


def test_keeps_blank_lines_as_empty_code():
    result = numbered("diff --git a/x b/x\n@@ -1,2 +1,2 @@\n\n-a\n+b\n")

    assert (result.old_code, result.new_code) == ({1: "", 2: "a"}, {1: "", 2: "b"})


def test_header_may_leave_out_a_count_of_one():
    lines = numbered("diff --git a/x b/x\n@@ -3 +3 @@\n-a\n+b\n").lines

    assert (lines.old, lines.new) == ({3}, {3})


def test_added_file_has_only_new_lines():
    lines = numbered("diff --git a/x b/x\n@@ -0,0 +1,2 @@\n+a\n+b\n").lines

    assert (lines.old, lines.new) == (set(), {1, 2})


def test_deleted_file_has_only_old_lines():
    lines = numbered("diff --git a/x b/x\n@@ -1,2 +0,0 @@\n-a\n-b\n").lines

    assert (lines.old, lines.new) == ({1, 2}, set())


def test_each_hunk_starts_from_its_own_header():
    diff = "diff --git a/x b/x\n@@ -1 +1 @@\n-a\n+b\n@@ -20,2 +20,1 @@\n c\n-d\n"

    lines = numbered(diff).lines

    assert (lines.old, lines.new) == ({1, 20, 21}, {1, 20})


def test_no_newline_marker_is_not_a_line():
    diff = "diff --git a/x b/x\n@@ -1 +1 @@\n-a\n\\ No newline at end of file\n+b\n"

    result = numbered(diff)

    assert (result.lines.old, result.lines.new) == ({1}, {1})
    assert "\\ No newline at end of file\n" in result.text.splitlines(keepends=True)


def test_text_after_the_last_hunk_is_not_numbered():
    # git format-patch ends with a signature that starts with "-- ".
    diff = "diff --git a/x b/x\n@@ -1 +1 @@\n-a\n+b\n-- \n2.43.0\n"

    result = numbered(diff)

    assert (result.lines.old, result.lines.new) == ({1}, {1})
    assert result.text.endswith("-- \n2.43.0\n")


def test_blank_unchanged_line_without_its_leading_space():
    lines = numbered("diff --git a/x b/x\n@@ -1,2 +1,2 @@\n\n-a\n+b\n").lines

    assert (lines.old, lines.new) == ({1, 2}, {1, 2})


def test_binary_file_has_no_lines():
    diff = "diff --git a/x.png b/x.png\nBinary files a/x.png and b/x.png differ\n"

    result = numbered(diff)

    assert result.text == diff
    assert (result.lines.old, result.lines.new) == (set(), set())


def test_counts_added_and_removed_lines():
    assert numbered(SAMPLE).changed == 2


def test_a_file_header_with_minus_signs_is_not_a_change():
    diff = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1,2 +1,2 @@\n a\n--b\n+-c\n"

    assert numbered(diff).changed == 2


RENAMED = """\
diff --git a/src/auth/helpers.py b/src/helpers.py
similarity index 90%
rename from src/auth/helpers.py
rename to src/helpers.py
"""


def test_a_renamed_file_keeps_its_old_path():
    [moved] = split_by_file("Subject: tidy\n\n" + RENAMED)

    assert (moved.path, moved.old_path) == ("src/helpers.py", "src/auth/helpers.py")
    assert number_lines(moved).old_path == "src/auth/helpers.py"


def test_a_file_that_was_not_renamed_has_no_old_path():
    assert split_by_file(SAMPLE)[0].old_path is None


def test_old_path_can_be_quoted():
    diff = 'diff --git "a/caf\\303\\251.py" b/x.py\nrename from "caf\\303\\251.py"\n'

    assert split_by_file(diff)[0].old_path == "caf\\303\\251.py"
