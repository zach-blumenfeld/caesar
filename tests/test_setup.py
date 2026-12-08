"""Profiles and the walk-through, with scripted answers in place of the terminal. The one test
that starts a server uses the file backend: no container, no network."""

from pathlib import Path

import pytest

from caesar import profile as profiles
from caesar import setup
from caesar.config import load


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CAESAR_CONFIG", str(tmp_path / "config" / "config.toml"))
    monkeypatch.setenv("CAESAR_DATA", str(tmp_path / "data"))
    monkeypatch.delenv("CAESAR_PROFILE", raising=False)
    return tmp_path


def scripted(answers):
    left, said = list(answers), []

    def ask(prompt, secret=False):
        assert left, f"asked more than was scripted: {prompt}"
        return left.pop(0)

    return ask, lambda text, style="": said.append(text), said, left


def test_profiles_are_kept_and_chosen():
    assert profiles.choose(None) is None
    legacy = profiles.choose(None, "http://localhost:9", "http://localhost:10")
    assert legacy.name == "default" and legacy.server == "http://localhost:9" and not legacy.managed
    profiles.save(profiles.Profile("koba", 'says "no"', "server", "http://a"))
    profiles.save(profiles.Profile("maurice", "", "relate", "http://b"))
    known, default = profiles.read()
    assert list(known) == ["koba", "maurice"] and default == "koba" and known["koba"].about == 'says "no"'
    assert profiles.choose(None).name == "koba" and profiles.choose("maurice").managed
    profiles.save(profiles.Profile("nova", "", "server", "http://c"), default=True)
    assert profiles.choose(None).name == "nova"
    with pytest.raises(profiles.ProfileError, match="there is no profile zira"):
        profiles.choose("zira")


def test_a_model_is_suggested_from_what_the_endpoint_lists():
    ids = ["claude-opus-5-5-20261001", "claude-opus-5-5", "claude-sonnet-5-5", "gemini-9-flash-lite", "gemini-9-flash"]
    assert setup.suggest(ids, ["opus"]) == "claude-opus-5-5"            # the undated name before the dated one
    assert setup.suggest(ids, ["flash"]) == "gemini-9-flash" and setup.suggest(ids, ["flash-lite"]) == "gemini-9-flash-lite"
    assert setup.suggest(ids, ["nano", "mini"]) == "" and setup.suggest([], ["opus"]) == ""


def test_the_model_step_writes_a_configuration_only_the_person_can_read(monkeypatch):
    monkeypatch.setattr(setup, "models_at", lambda url, key: ["big-opus", "mid-sonnet", "wee-haiku"])
    ask, tell, said, left = scripted(["1", "sk-test", "", "sonnet", "nope", ""])
    tables = setup.choose_models(ask, tell)
    setup.write_models(tables)
    assert not left and any("not in the list" in line for line in said)
    config = load()
    assert {n: m.model for n, m in config.models.items()} == {"builder": "big-opus", "general": "mid-sonnet", "small": "wee-haiku"}
    assert config.models["general"].key == "sk-test" and config.decision is None
    assert oct(config.path.stat().st_mode)[-3:] == "600"
    ask, tell, said, left = scripted([""])                               # asked again: keep what is there
    assert setup.choose_models(ask, tell) is None and not left


def test_the_walk_through_makes_a_profile_on_a_file_and_its_server_answers(monkeypatch):
    monkeypatch.setattr(setup, "choose_models", lambda ask, tell: None)
    monkeypatch.setattr(setup, "decision_there", lambda: "")
    ask, tell, said, left = scripted(["d-key", "", "1", "", "Koba", "the first one"])  # decision key, its URL; a file; bare; name; about
    made = setup.walk(ask, tell, Path(setup.__file__).parent / "procedures" / "caesar")
    try:
        assert not left and made.name == "koba" and made.memory == "relate" and made.about == "the first one"
        assert profiles.answers(made.server) and profiles.read()[1] == "koba"
        assert oct((made.home / "server.toml").stat().st_mode)[-3:] == "600"
        assert any("caesar@1" in line for line in said)                   # its own procedure is in the catalog
        assert load().decision == ("https://api.typesafe.ai", "d-key")
        profiles.ensure(made)                                             # already up: nothing to do
    finally:
        assert "server" in profiles.stop(made)
    assert profiles.wait(lambda: not profiles.answers(made.server), 20)


def test_the_decision_model_is_kept_when_the_models_are_set_up_again(monkeypatch):
    setup.write_models({"general": {"uri": "http://m/v1", "name": "one", "key": "k", "use": "u"}})
    setup.write_decision({"url": "https://decide.test", "key": "d1"})
    setup.write_decision({"url": "https://decide.test", "key": "d2"})     # again: in place, not twice
    assert load().decision == ("https://decide.test", "d2") and load().models["general"].model == "one"
    ask, tell, said, left = scripted([""])
    assert setup.choose_decision(ask, tell, setup.decision_there()) is None and any("configured already" in line for line in said)
