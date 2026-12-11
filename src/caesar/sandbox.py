"""A sandbox around everything the procedure runs: its scripts, the shell commands they start,
and the scripts of any procedure they run.

On macOS each script aip starts for a run is started under `sandbox-exec`, and what a script
starts inherits it. Inside:

- files are written only under the run's working directory, temporary folders, tool caches and
  aip's own run files (and, in evolve mode, caesar's repository);
- key stores, caesar's configuration (it holds API keys), the profiles' database passwords and
  other agents' transcripts cannot be read;
- the network is open: a model, a package index and a git remote all need it.

The harness and the terminal stay outside, so they can read the configuration and start a
profile's server. Elsewhere than macOS there is no sandbox, and `caesar` says so.

aip has no setting for how a script is started, so `install` wraps its `run_script`; a test
fails if that stops taking effect.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = Path.home()
WRITABLE = ["/private/tmp", "/tmp", "/private/var/folders", "/dev", HOME / ".aip", HOME / ".cache", HOME / "Library" / "Caches", HOME / ".npm",
            HOME / ".local" / "share" / "uv", HOME / ".local" / "share" / "aip", HOME / ".local" / "share" / "caesar" / "memory"]
UNREADABLE = [HOME / ".aws", HOME / ".gnupg", HOME / ".kube", HOME / ".netrc", HOME / ".docker", HOME / "Library" / "Keychains",
              HOME / ".config" / "gh", HOME / ".claude", HOME / ".codex", HOME / ".npmrc", HOME / ".pypirc"]
STATE = {"on": False}


def available() -> bool:
    return sys.platform == "darwin" and shutil.which("sandbox-exec") is not None


def real(path) -> str:
    return str(Path(path).expanduser().resolve())


def quoted(path) -> str:
    return '"' + real(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


def profile(workdir) -> str:
    """The rules for one script, in the sandbox's own language."""
    from caesar.config import config_path
    from caesar.profile import data_home
    writable = [workdir, *WRITABLE]
    if os.environ.get("CAESAR_EVOLVE") == "1" and os.environ.get("CAESAR_SELF"):
        writable.append(Path(os.environ["CAESAR_SELF"]).parents[3])          # the repository: its own folder, and what its tests write
    config = config_path()
    unreadable = [*UNREADABLE, config, config.with_suffix(".toml.bak")]
    rules = ["(version 1)", "(allow default)",
             "(deny file-write*)",
             "(allow file-write* " + " ".join(f"(subpath {quoted(p)})" for p in writable) + ")",
             "(deny file-read* " + " ".join(f"(subpath {quoted(p)})" for p in unreadable) + ")",
             f'(deny file-read* (regex #"^{real(HOME / ".ssh")}/id_[^.]*$"))',                    # private keys; the agent socket still signs
             f'(deny file-read* (regex #"^{real(data_home())}/[^/]+/server\\.toml$"))']            # a profile's database password
    return "\n".join(rules)


def wrap(argv: list[str], workdir) -> list[str]:
    return ["sandbox-exec", "-p", profile(workdir), *argv] if STATE["on"] else argv


def install() -> bool:
    """Start every script of every run in the sandbox from now on. False where there is none."""
    if not available():
        return False
    from aip.model import steps
    if not getattr(steps.run_script, "sandboxed", False):
        inner = steps.run_script

        def run_script(step, script, argv, stdin, root, timeout, workdir, env=None):
            return inner(step, script, wrap(list(argv), Path(workdir or Path.cwd()).resolve()), stdin, root, timeout, workdir, env)

        run_script.sandboxed = True
        steps.run_script = run_script
    give_gh_token()
    STATE["on"] = True
    os.environ["CAESAR_SANDBOX"] = "1"                   # the scripts say so when a command is stopped by it
    return True


def off() -> None:
    STATE["on"] = False
    os.environ["CAESAR_SANDBOX"] = "0"


def give_gh_token() -> None:
    # gh cannot read its own folder in the sandbox, so the harness, which sits outside it, asks
    # `gh auth token` and hands the token on, with an empty config folder for gh to use.
    if os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or not shutil.which("gh"):
        return
    try:
        done = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return
    token = done.stdout.strip()
    if done.returncode or not token:
        return
    os.environ["GH_TOKEN"] = token
    os.environ["GH_CONFIG_DIR"] = tempfile.mkdtemp(prefix="caesar-gh-")
