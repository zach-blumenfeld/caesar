"""Profiles: a name, a line about it, and the AIP server its catalog and run records live on.

A profile is one memory. `~/.config/caesar/profiles.toml` (beside the configuration) lists them
and names the default; caesar writes that file itself. What a profile needs on this machine, a
server configuration, its log and, for the file backend, the store, is under
`~/.local/share/caesar/profiles/<name>/`.

Four kinds of memory, all an `aip server` on some store:

    relate   one file on this machine, written by the profile's own server
    neo4j    a Neo4j database in a container on this machine, started by caesar
    aura     a Neo4j Aura database; the server still runs here
    server   an AIP server that is already running somewhere; caesar starts nothing
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from caesar.config import ConfigError, config_path

KINDS = ("relate", "neo4j", "aura", "server")
APES = ("koba", "maurice", "rocket", "cornelius", "zira", "nova", "luca", "ash", "blue-eyes", "bright-eyes", "lake", "bad-ape")


class ProfileError(Exception):
    pass


@dataclass
class Profile:
    name: str
    about: str = ""
    memory: str = "server"        # one of KINDS
    server: str = ""              # the AIP server's URL
    console: str = ""             # a console open on that server, when one is
    container: str = ""           # neo4j: the container caesar started
    engine: str = ""              # neo4j: docker or podman
    browser: str = ""             # neo4j: where Neo4j Browser answers

    @property
    def home(self) -> Path:
        return data_home() / self.name

    @property
    def managed(self) -> bool:    # caesar starts its server
        return self.memory in ("relate", "neo4j", "aura")


def profiles_path() -> Path:
    return config_path().parent / "profiles.toml"


def data_home() -> Path:
    return Path(os.environ.get("CAESAR_DATA") or Path.home() / ".local" / "share" / "caesar" / "profiles")


def quoted(value: str) -> str:
    return json.dumps(str(value), ensure_ascii=False)     # a JSON string is a TOML basic string


def read() -> tuple[dict[str, Profile], str]:
    """Every profile, and the default's name ("" when there is none)."""
    path = profiles_path()
    if not path.is_file():
        return {}, ""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    known = Profile.__dataclass_fields__
    found = {name: Profile(name, **{k: str(v) for k, v in block.items() if k in known and k != "name"})
             for name, block in (data.get("profiles") or {}).items() if isinstance(block, dict)}
    return found, str(data.get("default") or "")


def write(profiles: dict[str, Profile], default: str) -> None:
    lines = ["# Caesar's profiles. Caesar writes this file; `caesar --setup` adds one.", f"default = {quoted(default)}", ""]
    for p in profiles.values():
        lines.append(f"[profiles.{quoted(p.name)}]")
        lines += [f"{key} = {quoted(getattr(p, key))}" for key in Profile.__dataclass_fields__ if key != "name" and getattr(p, key)]
        lines.append("")
    path = profiles_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def save(profile: Profile, default: bool = False) -> None:
    profiles, current = read()
    profiles[profile.name] = profile
    write(profiles, profile.name if default or not current else current)


def choose(wanted: str | None, legacy_server: str | None = None, legacy_console: str | None = None) -> Profile | None:
    """The profile to run on: the one named, else `CAESAR_PROFILE`, else the default. With no
    profiles file, the configuration's old `[aip]` table stands in as a profile called `default`.
    None when there is nothing to choose."""
    profiles, default = read()
    wanted = wanted or os.environ.get("CAESAR_PROFILE") or default
    if wanted and wanted in profiles:
        return profiles[wanted]
    if wanted and profiles:
        raise ProfileError(f"there is no profile {wanted}; there are: {', '.join(profiles)}")
    if profiles:
        return next(iter(profiles.values()))
    if legacy_server and wanted in ("", "default"):
        return Profile("default", "The server the configuration's [aip] table names.", "server", legacy_server, legacy_console or "")
    if wanted:
        raise ProfileError(f"there is no profile {wanted}; `caesar --setup` makes one")
    return None


# --- what a profile runs on this machine -------------------------------------------------------

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def answers(url: str, timeout: float = 1.5) -> bool:
    """Whether an AIP server answers at this URL."""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/health", timeout=timeout) as reply:
            return reply.status == 200
    except (OSError, urllib.error.URLError, ValueError):
        return False


def listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def engine() -> str:
    """The container engine that is running here: docker, else podman, else ""."""
    for name in ("docker", "podman"):
        if shutil.which(name) and subprocess.run([name, "info"], capture_output=True, timeout=30).returncode == 0:
            return name
    return ""


def aip_command() -> list[str]:
    beside = Path(sys.executable).parent / "aip"
    found = str(beside) if beside.exists() else shutil.which("aip")
    if not found:
        raise ProfileError("the `aip` command is not installed beside caesar")
    return [found]


def write_server_config(profile: Profile, port: int, backend: dict[str, str]) -> Path:
    """The profile's `aip server` configuration; it may hold a database password, so only the
    person may read it."""
    profile.home.mkdir(parents=True, exist_ok=True)
    path = profile.home / "server.toml"
    lines = ["[server]", 'host = "127.0.0.1"', f"port = {port}", "localhost_open = true", 'log_level = "info"', "", "[backend]"]
    lines += [f"{key} = {quoted(value)}" for key, value in backend.items()]
    path.touch(mode=0o600)
    path.chmod(0o600)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def create(name: str, about: str, memory: str, given: dict[str, str], say=lambda text: None) -> Profile:
    """Make a profile's memory and save the profile. `given` carries what the person typed: for
    `server` its `url`; for `aura` its `uri`, `user` and `password`."""
    profile = Profile(name, about, memory)
    if memory == "server":
        profile.server = given["url"].rstrip("/")
        if not answers(profile.server, 5):
            raise ProfileError(f"no AIP server answers at {profile.server}")
    else:
        port = free_port()
        profile.server = f"http://127.0.0.1:{port}"
        if memory == "relate":
            backend = {"kind": "relate", "path": str(profile.home / "store.rl")}
        elif memory == "aura":
            backend = {"kind": "neo4j", "uri": given["uri"], "user": given.get("user") or "neo4j", "password": given["password"],
                       "database": given.get("database") or "neo4j"}
        else:
            backend = start_neo4j(profile, say)
        write_server_config(profile, port, backend)
    try:
        ensure(profile, say)
    except ProfileError:
        if profile.container:                            # leave nothing half-made behind
            subprocess.run([profile.engine, "rm", "-f", "-v", profile.container], capture_output=True, timeout=120)
            subprocess.run([profile.engine, "volume", "rm", profile.container], capture_output=True, timeout=120)
        raise
    save(profile, default=bool(given.get("default")))
    return profile


def start_neo4j(profile: Profile, say) -> dict[str, str]:
    """A Neo4j container for this profile, its data on a named volume. The backend table for it."""
    profile.engine = engine()
    if not profile.engine:
        raise ProfileError("neither Docker nor Podman is running here; start one, or choose the local file")
    profile.container = f"caesar-{profile.name}-neo4j"
    http, bolt, password = free_port(), free_port(), secrets.token_urlsafe(18)
    profile.browser = f"http://localhost:{http}"
    say(f"starting Neo4j in {profile.engine} as {profile.container} (the first time pulls the image)")
    made = subprocess.run([profile.engine, "run", "-d", "--name", profile.container, "--restart", "unless-stopped",
                           "-p", f"127.0.0.1:{http}:7474", "-p", f"127.0.0.1:{bolt}:7687", "-v", f"{profile.container}:/data",
                           "-e", f"NEO4J_AUTH=neo4j/{password}", "neo4j:5"], capture_output=True, text=True, timeout=900)
    if made.returncode != 0:
        raise ProfileError(f"{profile.engine} could not start Neo4j: {made.stderr.strip()[-400:]}")
    return {"kind": "neo4j", "uri": f"bolt://127.0.0.1:{bolt}", "user": "neo4j", "password": password, "database": "neo4j"}


def wait(what, seconds: float) -> bool:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if what():
            return True
        time.sleep(0.5)
    return False


def ensure(profile: Profile, say=lambda text: None) -> None:
    """Have the profile's memory answer: start its container and its server when they are down.
    The server keeps running after caesar exits; `caesar --stop` stops it."""
    if answers(profile.server):
        return
    if not profile.managed:
        raise ProfileError(f"profile {profile.name}: no AIP server answers at {profile.server}")
    config = profile.home / "server.toml"
    if not config.is_file():
        raise ProfileError(f"profile {profile.name}: {config} is gone; make the profile again with `caesar --setup`")
    backend = tomllib.loads(config.read_text(encoding="utf-8")).get("backend") or {}
    if profile.container:
        subprocess.run([profile.engine or "docker", "start", profile.container], capture_output=True, timeout=120)
        bolt = int(str(backend.get("uri", ":7687")).rsplit(":", 1)[1])
        say("waiting for Neo4j")
        if not wait(lambda: listening(bolt), 120):
            raise ProfileError(f"profile {profile.name}: Neo4j in {profile.container} did not come up")
    say(f"starting the memory server for profile {profile.name}")
    until = time.monotonic() + (180 if profile.container else 0)     # Neo4j takes a login a while after its port opens
    while True:
        with open(profile.home / "server.log", "ab") as log:
            started = subprocess.Popen(aip_command() + ["server", "--config", str(config)], stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                                       start_new_session=True, cwd=profile.home)
        (profile.home / "server.pid").write_text(str(started.pid))
        wait(lambda: answers(profile.server) or started.poll() is not None, 90)
        if started.poll() is None and answers(profile.server):
            return
        if started.poll() is None:
            started.terminate()
        if time.monotonic() > until:
            tail = (profile.home / "server.log").read_text(errors="replace")[-600:]
            raise ProfileError(f"profile {profile.name}: its server did not start:\n{tail}")
        time.sleep(3)


def stop(profile: Profile) -> list[str]:
    """Stop what caesar started for the profile. What was stopped."""
    stopped = []
    for kind in ("server", "console"):
        pid = profile.home / f"{kind}.pid"
        if pid.is_file():
            try:
                os.killpg(int(pid.read_text()), 15)
                stopped.append(kind)
            except (OSError, ValueError):
                pass
            pid.unlink(missing_ok=True)
    if profile.container and subprocess.run([profile.engine or "docker", "stop", profile.container], capture_output=True, timeout=120).returncode == 0:
        stopped.append(profile.container)
    return stopped


def rename(profile: Profile, name: str, about: str = "") -> Profile:
    """Give a profile another name (dawn names the one it wakes). Its server is stopped, its
    folder moved and its server started again; a container keeps the name it was made with."""
    profiles, default = read()
    if name == profile.name or name in profiles or profile.name not in profiles:
        if about and profile.name in profiles:
            profile.about = about
            profiles[profile.name] = profile
            write(profiles, default)
        return profile
    pid, old = profile.home / "server.pid", profile.home
    if pid.is_file():
        try:
            os.killpg(int(pid.read_text()), 15)
        except (OSError, ValueError):
            pass
        pid.unlink(missing_ok=True)
        wait(lambda: not answers(profile.server), 30)
    was = profile.name
    profile.name, profile.about = name, about or profile.about
    if old.is_dir():
        old.rename(profile.home)
        config = profile.home / "server.toml"
        if config.is_file():
            config.write_text(config.read_text(encoding="utf-8").replace(str(old), str(profile.home)), encoding="utf-8")
    profiles = {(name if key == was else key): (profile if key == was else value) for key, value in profiles.items()}
    write(profiles, name if default == was else default)
    if profile.managed:
        ensure(profile)
    return profile


def publish_caesar(profile: Profile, folder: Path) -> str:
    """Put caesar's own procedure in the profile's catalog, so its runs are of a published
    revision. What `aip publish` said."""
    done = subprocess.run(aip_command() + ["publish", str(folder)], capture_output=True, text=True, timeout=180,
                          env={**os.environ, "AIP_SERVER": profile.server})
    return (done.stdout or done.stderr).strip().splitlines()[-1] if (done.stdout or done.stderr).strip() else ""


def backup(profile: Profile, folder: Path | None = None) -> tuple[Path, list[str], bool]:
    """Copy the profile's memory out to plain files: every published procedure as its program
    folder (`procedures/<name>/`) and every run, with the procedure it ran, as one Relate file
    (`runs.rl`). The folder, the procedures written, and whether the runs were."""
    folder = folder or data_home().parent / "backups" / f"{profile.name}-{time.strftime('%Y%m%d-%H%M%S')}"
    (folder / "procedures").mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "AIP_SERVER": profile.server}
    listed = subprocess.run(aip_command() + ["list", "--json"], capture_output=True, text=True, timeout=120, env=env)
    if listed.returncode != 0:
        raise ProfileError(f"the catalog could not be listed: {listed.stderr.strip()[-300:]}")
    rows = json.loads(listed.stdout or "[]")
    rows = rows.get("procedures", rows) if isinstance(rows, dict) else rows
    names = sorted({str(row["name"]) for row in rows if isinstance(row, dict) and row.get("name")})
    written = [name for name in names if subprocess.run(aip_command() + ["get", name, "--out", str(folder / "procedures" / name), "--force"],
                                                         capture_output=True, timeout=120, env=env).returncode == 0]
    runs = subprocess.run(aip_command() + ["export", "runs", "-o", str(folder / "runs.rl"), "--force"], capture_output=True, timeout=900, env=env)
    return folder, written, runs.returncode == 0


def restore(profile: Profile, folder: Path) -> list[str]:
    """Publish a backup's procedures to the profile. What `aip publish` said of each. Runs are
    not put back: `runs.rl` stays a file to read."""
    env = {**os.environ, "AIP_SERVER": profile.server}
    said = []
    for source in sorted((folder / "procedures").iterdir()) if (folder / "procedures").is_dir() else []:
        if (source / "procedure.aip").is_file():
            done = subprocess.run(aip_command() + ["publish", str(source)], capture_output=True, text=True, timeout=180, env=env)
            said.append(((done.stdout or done.stderr).strip().splitlines() or [source.name + ": nothing said"])[-1])
    return said


def open_console(profile: Profile, say=lambda text: None) -> str:
    """The URL of a console on the profile's server, starting one (with npx) when none is open."""
    if profile.console and listening(int(profile.console.rsplit(":", 1)[1].strip("/"))):
        return profile.console
    if not shutil.which("npx"):
        raise ProfileError("the console needs Node (npx), which is not installed here")
    port = free_port()
    profile.home.mkdir(parents=True, exist_ok=True)
    say("starting the console (the first time downloads it)")
    with open(profile.home / "console.log", "ab") as log:
        started = subprocess.Popen(["npx", "--yes", "aip-console", "--server", profile.server, "--port", str(port)], stdout=log, stderr=log,
                                   stdin=subprocess.DEVNULL, start_new_session=True, cwd=profile.home)
    (profile.home / "console.pid").write_text(str(started.pid))
    if not wait(lambda: listening(port) or started.poll() is not None, 120) or started.poll() is not None:
        raise ProfileError(f"the console did not start; see {profile.home / 'console.log'}")
    profile.console = f"http://localhost:{port}"
    profiles, default = read()
    if profile.name in profiles:
        profiles[profile.name] = profile
        write(profiles, default)
    return profile.console
