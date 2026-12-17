import pytest

from pr_reviewer.diff import split_by_file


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


def test_broken():
    assert False
