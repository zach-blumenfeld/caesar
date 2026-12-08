"""Caesar's configuration: the models an agent may run on, by name, and the decision model.

`~/.config/caesar/config.toml` (`CAESAR_CONFIG` names another file):

    [models.general]                         # the first agent's model, and a sub-agent's unless it is given another
    uri  = "https://api.anthropic.com/v1"    # an OpenAI Chat Completions endpoint
    name = "claude-sonnet-5-5"
    key_env = "ANTHROPIC_API_KEY"            # or key = "..."; neither for an endpoint that needs none
    use  = "Everyday planning and work."     # what the agent reads when it chooses a model for a sub-task

    [models.builder]                         # what a procedure is built on
    uri = "https://api.anthropic.com/v1"
    name = "claude-opus-5-5"
    key_env = "ANTHROPIC_API_KEY"
    use = "Building and fixing procedures."

    [models.local]                           # any other name is free: the agent chooses by its `use`
    uri = "http://localhost:11434/v1"
    name = "qwen2.5-coder:7b"
    use = "Simple, private sub-tasks; slow on long files."

    [decision]                               # the model `Decide` steps ask (the TypeSafe API shape)
    url = "https://api.typesafe.ai"
    key_env = "TYPESAFE_API_KEY"

`general` and `builder` are the two names Caesar itself knows; with no `general`, it is the model
`aip config agent` names, and with no `builder`, building is done on `general`. With no
`[decision]`, the decision model is aip's own (`aip config`).
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

GENERAL, BUILDER = "general", "builder"
USES = {GENERAL: "Everyday planning and work.", BUILDER: "Building and fixing procedures."}


class ConfigError(Exception):
    pass


@dataclass
class Model:
    name: str               # the name the agent chooses it by
    uri: str
    model: str              # the model id the endpoint is asked for
    key: str | None
    use: str
    timeout: float = 180.0  # seconds one call may take before it is given up (and tried once more)


@dataclass
class Config:
    models: dict[str, Model] = field(default_factory=dict)
    decision: tuple[str | None, str | None] | None = None      # (url, key) when the file names one
    server: str | None = None                                  # where runs are recorded, when the file says
    console: str | None = None                                 # where a console on that server is open
    path: Path | None = None


def config_path() -> Path:
    return Path(os.environ.get("CAESAR_CONFIG") or Path.home() / ".config" / "caesar" / "config.toml")


TEMPLATE = '''\
# Caesar's models, by name. Every line starts commented out: until you uncomment a table, Caesar
# runs on the one model `aip config agent` names. A `uri` is any OpenAI Chat Completions endpoint.

# [models.general]                 # the first agent, and any sub-agent not given another
# uri = "https://api.anthropic.com/v1"
# name = "claude-haiku-5-5"
# key_env = "ANTHROPIC_API_KEY"    # or key = "..."; neither for an endpoint that needs none
# use = "Everyday planning and work."
# timeout = 180                    # seconds one call may take (builder: 600); a slow or local model may need more

# [models.builder]                 # what a procedure is built on
# uri = "https://api.anthropic.com/v1"
# name = "claude-opus-5-5"
# key_env = "ANTHROPIC_API_KEY"
# use = "Building and fixing procedures."

# [models.local]                   # any other name is free; the agent chooses by `use`
# uri = "http://localhost:11434/v1"
# name = "qwen2.5-coder:7b"
# use = "Simple, private sub-tasks; slow on long files."

# [decision]                       # the model `Decide` steps ask; without it, aip's own (`aip config`)
# url = "https://api.typesafe.ai"
# key_env = "TYPESAFE_API_KEY"

# [aip]                            # where runs are recorded; without it, aip's own (`aip config`)
# server = "http://localhost:8000"
# console = "http://localhost:4280"   # a console open on that server; printed after each turn
'''


def init(path: Path | None = None) -> tuple[Path, bool]:
    """Write the commented template where the configuration is read from, unless a file is
    already there. The path, and whether it was written."""
    path = path or config_path()
    if path.exists():
        return path, False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(TEMPLATE, encoding="utf-8")
    return path, True


def key_of(block: dict, where: str) -> str | None:
    if block.get("key_env"):
        value = os.environ.get(str(block["key_env"]))
        if not value:
            raise ConfigError(f"{where}: the environment has no {block['key_env']}")
        return value
    return block.get("key") or None


def load(path: Path | None = None) -> Config:
    """The file's models and decision model; an empty `Config` when there is no file."""
    path = path or config_path()
    if not path.is_file():
        return Config()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    config = Config(path=path)
    for name, block in (data.get("models") or {}).items():
        if not isinstance(block, dict) or not block.get("uri") or not block.get("name"):
            raise ConfigError(f"{path}: [models.{name}] needs uri and name")
        config.models[name] = Model(name, str(block["uri"]), str(block["name"]), key_of(block, f"{path}: [models.{name}]"),
                                    str(block.get("use") or USES.get(name) or ""),
                                    float(block.get("timeout") or (600 if name == BUILDER else 180)))   # writing a whole procedure is one long answer
    decision = data.get("decision")
    if isinstance(decision, dict):
        config.decision = (decision.get("url") or None, key_of(decision, f"{path}: [decision]"))
    aip = data.get("aip") if isinstance(data.get("aip"), dict) else {}
    config.server, config.console = aip.get("server") or None, aip.get("console") or None
    return config


def export_server(config: Config) -> None:
    """Have aip record runs where the file says, for this process and the scripts it starts.
    An `AIP_SERVER` already in the environment wins."""
    if config.server and not os.environ.get("AIP_SERVER"):
        os.environ["AIP_SERVER"] = config.server


def export_decision(config: Config) -> None:
    """Hand the file's decision model to aip, for this process and the scripts it starts (the
    runs an agent starts are started by a script)."""
    if config.decision is None:
        return
    url, key = config.decision
    if url:
        os.environ["AIP_DECISION_MODEL"] = url
    if key:
        os.environ["AIP_DECISION_MODEL_KEY"] = key
