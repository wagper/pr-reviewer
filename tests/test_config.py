from pathlib import Path

import pytest

from pr_reviewer.config import BUILT_IN_HIGH_RISK, Settings, load_settings, merge_layers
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

    def test_layers_add_high_risk_paths_and_none_can_remove_one(self):
        merged = merge_layers(
            {"high_risk_paths": ["a", "b"]},
            {"high_risk_paths": ["c"]},
            {"high_risk_paths": []},
        )

        assert merged == {"high_risk_paths": ["a", "b", "c"]}

    def test_a_high_risk_path_layer_does_not_change_the_earlier_one(self):
        first = {"high_risk_paths": ["a"]}

        merge_layers(first, {"high_risk_paths": ["b"]})

        assert first == {"high_risk_paths": ["a"]}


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
        ],
    )
    def test_mistakes_have_clear_messages(self, tmp_path, text, message):
        with pytest.raises(PRReviewerError, match=message):
            load_settings(write_config(tmp_path, text), {})

    def test_config_file_given_by_name_must_exist(self, tmp_path):
        with pytest.raises(PRReviewerError, match="No such file"):
            load_settings(tmp_path / "missing.toml", {})

    @pytest.mark.parametrize(
        ("listed", "added"), [('["payments/*"]', {"payments/*"}), ("[]", set())]
    )
    def test_config_adds_high_risk_paths_to_the_built_in_ones(
        self, tmp_path, listed, added
    ):
        path = write_config(tmp_path, f"high_risk_paths = {listed}")

        paths = load_settings(path, {}).high_risk_paths

        assert set(paths) == {*BUILT_IN_HIGH_RISK, *added}

    def test_the_order_of_high_risk_paths_does_not_change_the_hash(self, tmp_path):
        one = load_settings(write_config(tmp_path, 'high_risk_paths = ["x", "y"]'), {})
        two = load_settings(
            write_config(tmp_path, 'high_risk_paths = ["y", "x", "y"]'), {}
        )

        assert settings_hash(one.model_dump(mode="json")) == settings_hash(
            two.model_dump(mode="json")
        )
