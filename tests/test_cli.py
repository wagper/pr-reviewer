import pytest

from pr_reviewer.cli import _build_parser, _clients, _settings
from pr_reviewer.config import Settings
from pr_reviewer.schema import Tier


def write_config(tmp_path, text: str):
    path = tmp_path / "pr-reviewer.toml"
    path.write_text(text)
    return path


def test_model_flag_replaces_the_model_of_every_tier(tmp_path):
    path = write_config(tmp_path, 'model = "big"\nlight_model = "small"')
    args = _build_parser().parse_args(
        ["review-file", "x.diff", "--config", str(path), "--model", "flag"]
    )

    settings = _settings(args)

    assert (settings.model, settings.light_model) == ("flag", "flag")


@pytest.mark.parametrize(
    ("light_model", "light", "full"),
    [(None, "big", "big"), ("small", "small", "big")],
)
def test_each_tier_gets_its_model(light_model, light, full):
    clients = _clients(Settings(model="big", light_model=light_model))

    assert (clients[Tier.LIGHT].model, clients[Tier.FULL].model) == (light, full)
