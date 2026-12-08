"""The walk-through a new person gets, and `caesar --setup` after: the models, where to remember,
how to start. It asks with `ask(prompt, secret)` and prints with `tell(text, style)`, so a test
can stand in for the terminal. It writes the configuration file and makes one profile."""

from __future__ import annotations

import json
import random
import re
import shutil
import urllib.error
import urllib.request

from caesar import profile as profiles
from caesar.config import BUILDER, GENERAL, config_path, load

SMALL = "small"

# (what the menu says, the endpoint, whether it takes a key, words that mark each role's model in
# the endpoint's own list). No model id is written here: the list is asked of the endpoint, so it
# is never out of date. A role with no words is chosen from the list by the person.
PROVIDERS = [
    ("Anthropic", "https://api.anthropic.com/v1", True, {BUILDER: ["opus"], GENERAL: ["sonnet"], SMALL: ["haiku"]}),
    ("OpenAI", "https://api.openai.com/v1", True, {SMALL: ["nano", "mini"]}),
    ("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", True, {BUILDER: ["pro"], GENERAL: ["flash"], SMALL: ["flash-lite"]}),
    ("OpenRouter (many providers, one key)", "https://openrouter.ai/api/v1", True, {}),
    ("Ollama (models on this machine, no key)", "http://localhost:11434/v1", False, {}),
    ("Something else", "", True, {}),
]

ROLES = [
    (BUILDER, "Evolve and building", "The strongest model you have. It writes new procedures and, in evolve mode, rewrites caesar. Called rarely; worth paying for.",
     "Building and fixing procedures."),
    (GENERAL, "General", "The one you talk to. It plans every step of a task, so it is called the most.", "Everyday planning and work."),
    (SMALL, "Small tasks and sub-agents", "Fast and cheap. Caesar hands it the simple parts of a job.", "Small, simple sub-tasks; fast and cheap."),
]

MEMORY = [
    ("relate", "A file on this machine (Relate)", "Relate is a graph database that lives in one file. Nothing to install or keep running, and the file is easy "
                                                   "to copy or back up. One writer at a time, so one person on one machine. No Neo4j Browser."),
    ("neo4j", "A database on this machine (Neo4j in a container)", "Real Neo4j: open it in Neo4j Browser, query it, room to grow. Needs Docker or Podman running. Caesar sets it up."),
    ("aura", "A managed database (Neo4j Aura)", "Neo4j runs it for you, so several machines and people can share one memory. The free instance is for trying it: "
                                                "it is small, pauses when nothing is written for a few days and is deleted if left paused. Real use means a paid tier."),
    ("server", "An AIP server that already exists", "Yours or your team's, already running. You give the URL; caesar starts nothing."),
]


class Stop(Exception):
    """The person left the walk-through."""


def models_at(url: str, key: str) -> list[str]:
    """The model ids the endpoint lists, newest first; empty when it would not say."""
    for headers in ({"Authorization": f"Bearer {key}"} if key else {}, {"x-api-key": key, "anthropic-version": "2023-06-01"}):
        try:
            request = urllib.request.Request(url.rstrip("/") + "/models", headers={**headers, "User-Agent": "caesar"})
            with urllib.request.urlopen(request, timeout=15) as reply:
                rows = json.loads(reply.read()).get("data") or []
        except (OSError, urllib.error.URLError, ValueError):
            continue
        rows = [r for r in rows if isinstance(r, dict) and r.get("id")]
        rows.sort(key=lambda r: str(r.get("created") or r.get("created_at") or ""), reverse=True)
        return [str(r["id"]) for r in rows]
    return []


DATED = re.compile(r"\d{8}|\d{4}-\d{2}-\d{2}")


def suggest(ids: list[str], words: list[str]) -> str:
    """The newest listed model whose id has one of the words, an undated id before a dated one."""
    for word in words:
        fits = [i for i in ids if re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", i.lower())]   # `mini` is not in `gemini`
        if word == "flash":                              # `flash` is not `flash-lite`
            fits = [i for i in fits if "lite" not in i.lower()]
        if fits:
            return next((i for i in fits if not DATED.search(i)), fits[0])
    return ""


def pick(ask, tell, options: list[tuple[str, str]], default: int) -> int:
    """A numbered menu of (title, what it means); the index chosen."""
    for n, (title, means) in enumerate(options, 1):
        tell(f"  {n}. {title}" + ("  (default)" if n - 1 == default else ""), "bold")
        if means:
            tell(f"     {means}", "dim")
    while True:
        typed = ask(f"  choose 1-{len(options)} [{default + 1}]: ").strip()
        if not typed:
            return default
        if typed.isdigit() and 1 <= int(typed) <= len(options):
            return int(typed) - 1
        tell(f"  a number from 1 to {len(options)}", "yellow")


def choose_models(ask, tell) -> dict | None:
    """Step one. The tables of a configuration file, or None to keep what is there."""
    tell("\n1 of 3  Models", "bold accent")
    have = load().models if config_path().is_file() else {}
    if have:
        tell("  configured: " + ", ".join(f"{m.name} = {m.model}" for m in have.values()), "dim")
        if not ask("  set them up again? [y/N]: ").strip().lower().startswith("y"):
            return None
    tell("  Caesar thinks with models you bring. Any endpoint that speaks the OpenAI Chat Completions API works,", "dim")
    tell("  which is nearly all of them. Who is yours?", "dim")
    title, url, keyed, words = PROVIDERS[pick(ask, tell, [(p[0], "") for p in PROVIDERS], 0)]
    if not url:
        url = ask("  endpoint URL (ends in /v1 for most): ").strip()
    key = ask(f"  API key for {title.split(' (')[0]} (typing is hidden): ", True).strip() if keyed else ""
    ids = models_at(url, key)
    if ids:
        tell(f"  {len(ids)} models listed there.", "dim")
    else:
        tell("  The endpoint did not list its models (wrong key, or it has no list). You can still type model names.", "yellow")
    tables = {}
    for name, title, means, use in ROLES:
        tell(f"\n  {title}", "bold")
        tell(f"  {means}", "dim")
        guess = suggest(ids, words.get(name, [])) or (tables.get(GENERAL, {}).get("name", "") if name == SMALL else "")
        if ids and len(ids) <= 30:
            tell("  " + "  ".join(ids), "dim")
        while True:
            typed = ask(f"  model name{f' [{guess}]' if guess else ''}{' (a few letters lists matches)' if len(ids) > 30 else ''}: ").strip() or guess
            near = [i for i in ids if typed and typed.lower() in i.lower()]
            if typed and (not ids or typed in ids):
                break
            if len(near) == 1:
                typed = near[0]
                break
            tell("  " + ("  ".join(near[:30]) if near else "not in the list; type one of the listed names" if ids else "type the model's name"),
                 "yellow" if not near else "dim")
        tables[name] = {"uri": url, "name": typed, "key": key, "use": use}
    return tables


def choose_decision(ask, tell, have: str = "") -> dict | None:
    """The end of step one: the decision model. Its table, or None to leave things as they are.
    `have` says where one is already configured."""
    tell("\n  Decision model", "bold")
    tell("  Some procedures have a step that is a judgement call with a confidence (yes/no, pick one). Those are not", "dim")
    tell("  asked of a chat model but of a decision model: an endpoint with the TypeSafe API. It is a service with a", "dim")
    tell("  URL and a key; there is no model name to pick.", "dim")
    if have:
        tell(f"  One is configured already ({have}). Enter keeps it.", "green")
    else:
        tell("  No key, no problem: only procedures with such a step will stop and say so.", "dim")
    key = ask(f"  TypeSafe API key, or Enter to {'keep it' if have else 'skip'} (typing is hidden): ", True).strip()
    if not key:
        return None
    url = ask("  its URL [https://api.typesafe.ai]: ").strip() or "https://api.typesafe.ai"
    return {"url": url, "key": key}


def decision_there() -> str:
    """Where a decision model is configured already, or ""."""
    if config_path().is_file() and load().decision:
        return str(config_path())
    try:
        from aip import Client
        return "aip config" if getattr(Client().settings, "decision_model_key", None) else ""
    except Exception:
        return ""


def write_decision(table: dict) -> None:
    """Put the decision model in the configuration file, in place of one that is there."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = re.sub(r"(?ms)^\[decision\]\n.*?(?=^\[|\Z)", "", path.read_text(encoding="utf-8") if path.is_file() else "")
    path.touch(mode=0o600)
    path.chmod(0o600)
    path.write_text(text.rstrip("\n") + "\n\n[decision]\n" + "".join(f"{k} = {profiles.quoted(v)}\n" for k, v in table.items()), encoding="utf-8")


def write_models(tables: dict) -> None:
    """Write the configuration file from the walk-through's answers; one that was there is kept
    beside it as `config.toml.bak`. It holds keys, so only the person may read it."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        shutil.copy2(path, path.with_suffix(".toml.bak"))
    lines = ["# Caesar's models. Written by `caesar --setup`; edit it freely, or run that again.", ""]
    for name, table in tables.items():
        lines.append(f"[models.{name}]")
        lines += [f"{k} = {profiles.quoted(v)}" for k, v in table.items() if v]
        lines.append("")
    path.touch(mode=0o600)
    path.chmod(0o600)
    path.write_text("\n".join(lines), encoding="utf-8")


def choose_memory(ask, tell) -> tuple[str, dict]:
    """Step two. The kind of memory and what it needs from the person."""
    tell("\n2 of 3  Memory", "bold accent")
    tell("  Caesar keeps two things: the procedures it knows, and a record of every run. Both live in a graph", "dim")
    tell("  behind an AIP server. Where should that be? You can make another profile somewhere else any time,", "dim")
    tell("  and `caesar --backup` copies a profile's procedures and runs out to plain files whichever you pick.", "dim")
    kind = MEMORY[pick(ask, tell, [(m[1], m[2]) for m in MEMORY], 1)][0]
    given = {}
    if kind == "aura":
        tell("  Make an instance at https://console.neo4j.io (the free one will do), keep the password it shows once,", "dim")
        tell("  and copy its connection URI (it starts neo4j+s://).", "dim")
        given = {"uri": ask("  connection URI: ").strip(), "user": ask("  user [neo4j]: ").strip() or "neo4j",
                 "password": ask("  password (typing is hidden): ", True).strip()}
    elif kind == "server":
        given = {"url": ask("  the server's URL [http://127.0.0.1:8000]: ").strip() or "http://127.0.0.1:8000"}
    return kind, given


NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,30}$")


def choose_start(ask, tell, taken) -> tuple[str, str, bool]:
    """Step three. The new profile's name, the line about it, and whether dawn comes next (it
    then names the profile itself)."""
    tell("\n3 of 3  How to start", "bold accent")
    tell("  This makes a profile: a name for this memory. Make as many as you like; one is the default,", "dim")
    tell("  and `caesar --profile NAME` runs on another.", "dim")
    start = pick(ask, tell, [("Bare", "The stock catalog and nothing else. Caesar learns as you work."),
                             ("Dawn", "Point caesar at what you have already done (Claude or Codex sessions, a folder) and it builds "
                                      "procedures from it, unattended, and names the profile. Secrets are stripped before any model reads a word.")], 0)
    if start == 1:
        return "dawn-" + profiles.secrets.token_hex(2), "", True
    free = [a for a in profiles.APES if a not in taken] or ["ape"]
    guess = random.choice(free)
    while True:
        name = ask(f"  profile name [{guess}]: ").strip().lower() or guess
        if NAME.match(name) and name not in taken:
            break
        tell("  lower-case letters, digits and dashes, and not a name already taken", "yellow")
    about = ask("  one line about it (Enter for none): ").strip()
    return name, about, False


def walk(ask, tell, own_folder=None) -> profiles.Profile:
    """The whole walk-through. The profile it made, which is now the default."""
    tell("\nThree questions and you are in. Ctrl-C leaves; nothing is half-made.", "dim")
    there = decision_there()
    kept = load().decision if config_path().is_file() else None
    tables = choose_models(ask, tell)
    if tables:
        write_models(tables)
        if kept and kept[1]:                             # the file was written afresh: its decision model stays
            write_decision({"url": kept[0] or "https://api.typesafe.ai", "key": kept[1]})
    decision = choose_decision(ask, tell, there)
    if decision:
        write_decision(decision)
    if tables or decision:
        tell(f"  written to {config_path()} (only you can read it). Change it there, or run `caesar --setup` again.", "green")
    taken = profiles.read()[0]
    while True:
        kind, given = choose_memory(ask, tell)
        name, about, dawn = choose_start(ask, tell, taken)
        try:
            made = profiles.create(name, about, kind, {**given, "default": "yes"}, lambda text: tell("  " + text, "dim"))
            break
        except profiles.ProfileError as exc:
            tell(f"  that did not work: {exc}", "red")
            tell("  Choose again.", "dim")
    if own_folder is not None and made.managed:
        said = profiles.publish_caesar(made, own_folder)
        tell(f"  caesar published to its catalog: {said}", "dim")
    tell(f"\nProfile {made.name} is ready and is the default. Memory: {made.server}" + (f"   Neo4j Browser: {made.browser}" if made.browser else ""), "green")
    tell("  /evolve   lets caesar rewrite its own procedure. It asks before every change and its tests must pass.", "dim")
    tell("  /dawn     builds procedures from your past work, unattended; run it again later and it picks up where it stopped.", "dim")
    tell("  /setup    comes back here for another profile.   /console  opens the record of everything it did.", "dim")
    made.dawn = dawn                                     # for the caller: dawn is to run next
    return made
