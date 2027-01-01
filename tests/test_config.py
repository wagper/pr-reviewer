import tomllib
from pathlib import Path

import pytest

from pr_reviewer.config import (
    BUILT_IN_AUTOMATION,
    BUILT_IN_DECISIONS,
    BUILT_IN_DOCUMENTS,
    BUILT_IN_HIGH_RISK,
    LANGUAGE_LISTS,
    LANGUAGES,
    Settings,
    known_languages,
    load_settings,
    merge_layers,
)
from pr_reviewer.errors import PRReviewerError
from pr_reviewer.runs import settings_hash


def write_config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "pr-reviewer.toml"
    path.write_text(text)
    return path


class TestMergeLayers:
    def test_later_layer_wins(self):
        assert merge_layers({"model": "a"}, {"model": "b"}) == {"model": "b"}

    def test_keeps_settings_only_one_layer_has(self):
        merged = merge_layers({"model": "a"}, {"timeout_seconds": 5})

        assert merged == {"model": "a", "timeout_seconds": 5}

    def test_none_does_not_replace_an_earlier_value(self):
        assert merge_layers({"model": "a"}, {"model": None}) == {"model": "a"}

    def test_zero_and_empty_text_are_real_values(self):
        merged = merge_layers({"a": 1, "b": "x"}, {"a": 0, "b": ""})

        assert merged == {"a": 0, "b": ""}

    def test_works_with_any_number_of_layers(self):
        assert merge_layers() == {}
        assert merge_layers({"a": 1}, {"a": 2}, {"a": 3}) == {"a": 3}

    def test_leaves_the_layers_unchanged(self):
        first, second = {"model": "a"}, {"model": "b"}

        merge_layers(first, second)

        assert (first, second) == ({"model": "a"}, {"model": "b"})

    @pytest.mark.parametrize(
        "key", ["high_risk_paths", "automation_paths", "decision_paths"]
    )
    def test_layers_add_paths_that_raise_review_and_none_can_remove_one(self, key):
        merged = merge_layers({key: ["a", "b"]}, {key: ["c"]}, {key: []})

        assert merged == {key: ["a", "b", "c"]}

    def test_a_path_layer_does_not_change_the_earlier_one(self):
        first = {"high_risk_paths": ["a"]}

        merge_layers(first, {"high_risk_paths": ["b"]})

        assert first == {"high_risk_paths": ["a"]}

    @pytest.mark.parametrize("key", ["document_paths", "generated_paths"])
    def test_layers_remove_paths_that_lower_review(self, key):
        merged = merge_layers({key: ["a", "B", "c"]}, {key: ["b"]}, {key: []})

        assert merged == {key: []}

    @pytest.mark.parametrize("key", ["document_paths", "generated_paths"])
    def test_a_later_layer_cannot_add_paths_that_lower_review(self, key):
        with pytest.raises(ValueError, match=f"{key}: .*not add any: c, d"):
            merge_layers({key: ["a"]}, {key: ["a", "c", "d"]})

    def test_the_first_layer_that_lists_generated_paths_sets_them(self):
        merged = merge_layers({"model": "a"}, {"generated_paths": ["uv.lock"]})

        assert merged["generated_paths"] == ["uv.lock"]

    def test_layers_lower_the_size_limit_and_none_can_raise_it(self):
        assert merge_layers({"full_review_lines": 50}, {"full_review_lines": 20}) == {
            "full_review_lines": 20
        }
        with pytest.raises(ValueError, match="full_review_lines: .*above 50"):
            merge_layers({"full_review_lines": 50}, {"full_review_lines": 51})


class TestLoadSettings:
    def test_uses_defaults_without_a_config_file(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)

        assert load_settings(None, {"model": None}) == Settings()

    def test_finds_the_config_file_in_the_current_folder(self, tmp_path, monkeypatch):
        write_config(tmp_path, 'model = "from-file"')
        monkeypatch.chdir(tmp_path)

        assert load_settings(None, {"model": None}).model == "from-file"

    def test_flag_beats_file_and_file_beats_default(self, tmp_path):
        path = write_config(tmp_path, 'model = "from-file"\ntimeout_seconds = 30')

        settings = load_settings(path, {"model": "from-flag"})

        assert settings.model == "from-flag"
        assert settings.timeout_seconds == 30
        assert settings.context_tokens == Settings().context_tokens

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ('modle = "x"', "unknown setting 'modle'"),
            ("timeout_seconds = 0", "timeout_seconds: .*greater than 0"),
            ("context_tokens = 4096", "max_answer_tokens must be smaller"),
            ("model = ", "not valid TOML"),
            ('high_risk_paths = "payments/*"', "high_risk_paths: .*valid tuple"),
            ('document_paths = "*.md"', "document_paths: .*valid tuple"),
            ('generated_paths = [""]', "generated_paths: .*can't be empty"),
            (
                'generated_paths = ["dist/", "!dist/keep.js"]',
                "generated_paths: .*'!dist/keep.js': exceptions with '!'",
            ),
            (
                'document_paths = ["*.md", "*.txt"]',
                "document_paths: .*not add any: [*].txt",
            ),
            ("full_review_lines = 80", "full_review_lines: .*not raised above 50"),
            ("full_review_lines = 0", "full_review_lines: .*greater than 0"),
        ],
    )
    def test_mistakes_have_clear_messages(self, tmp_path, text, message):
        with pytest.raises(PRReviewerError, match=message):
            load_settings(write_config(tmp_path, text), {})

    def test_config_file_given_by_name_must_exist(self, tmp_path):
        with pytest.raises(PRReviewerError, match="No such file"):
            load_settings(tmp_path / "missing.toml", {})

    @pytest.mark.parametrize(
        ("key", "built_in"),
        [
            ("high_risk_paths", BUILT_IN_HIGH_RISK),
            ("automation_paths", BUILT_IN_AUTOMATION),
            ("decision_paths", BUILT_IN_DECISIONS),
        ],
    )
    @pytest.mark.parametrize(
        ("listed", "added"), [('["payments/*"]', {"payments/*"}), ("[]", set())]
    )
    def test_config_adds_paths_that_raise_review_to_the_built_in_ones(
        self, tmp_path, key, built_in, listed, added
    ):
        path = write_config(tmp_path, f"{key} = {listed}")

        paths = getattr(load_settings(path, {}), key)

        assert set(paths) == {*built_in, *added}

    def test_config_can_remove_built_in_document_patterns(self, tmp_path):
        path = write_config(tmp_path, 'document_paths = ["*.MD"]')

        assert load_settings(path, {}).document_paths == ("*.MD",)
        assert "*.md" in BUILT_IN_DOCUMENTS

    def test_generated_paths_are_only_what_the_config_lists(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.chdir(tmp_path)
        assert load_settings(None, {}).generated_paths == ()

        path = write_config(tmp_path, 'generated_paths = ["uv.lock", "/vendor/"]')

        assert load_settings(path, {}).generated_paths == ("/vendor/", "uv.lock")

    def test_config_can_lower_the_size_limit(self, tmp_path):
        path = write_config(tmp_path, "full_review_lines = 20")

        assert load_settings(path, {}).full_review_lines == 20

    def test_the_order_of_high_risk_paths_does_not_change_the_hash(self, tmp_path):
        one = load_settings(write_config(tmp_path, 'high_risk_paths = ["x", "y"]'), {})
        two = load_settings(
            write_config(tmp_path, 'high_risk_paths = ["y", "x", "y"]'), {}
        )

        assert settings_hash(one.model_dump(mode="json")) == settings_hash(
            two.model_dump(mode="json")
        )


class TestLanguages:
    def test_a_language_adds_its_lists_to_the_configs_own(self, tmp_path):
        path = write_config(
            tmp_path, 'languages = ["python"]\ngenerated_paths = ["/vendor/"]'
        )

        settings = load_settings(path, {})

        assert {"uv.lock", "/vendor/"} <= set(settings.generated_paths)
        automation = set(settings.automation_paths)
        assert {*BUILT_IN_AUTOMATION, "pyproject.toml"} <= automation

    def test_languages_combine(self, tmp_path):
        path = write_config(tmp_path, 'languages = ["python", "java"]')

        settings = load_settings(path, {})

        assert {"pyproject.toml", "pom.xml"} <= set(settings.automation_paths)
        assert {"uv.lock", "*gradle.lockfile"} <= set(settings.generated_paths)

    @pytest.mark.parametrize("language", known_languages())
    def test_naming_a_language_is_the_same_as_pasting_its_file(
        self, tmp_path, language
    ):
        named = write_config(tmp_path, f'languages = ["{language}"]')
        named_settings = load_settings(named, {})
        pasted = write_config(tmp_path, (LANGUAGES / f"{language}.toml").read_text())

        assert named_settings == load_settings(pasted, {})

    @pytest.mark.parametrize("language", known_languages())
    def test_a_language_file_only_adds_valid_patterns(self, language):
        lists = tomllib.loads((LANGUAGES / f"{language}.toml").read_text())

        assert lists and set(lists) <= set(LANGUAGE_LISTS)
        Settings.model_validate(lists)

    def test_there_are_lists_for_python_and_java(self):
        assert {"python", "java"} <= set(known_languages())

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ('languages = ["rust"]', "no lists for rust. There are lists for .*java"),
            ('languages = ["../config"]', "no lists for ../config"),
            ('languages = "python"', "should be a list of names"),
        ],
    )
    def test_mistakes_have_clear_messages(self, tmp_path, text, message):
        expected = f"Invalid settings: languages: {message}"
        with pytest.raises(PRReviewerError, match=expected):
            load_settings(write_config(tmp_path, text), {})
