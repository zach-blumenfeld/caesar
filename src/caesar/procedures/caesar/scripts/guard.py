"""caesar's `guard` step: does the person have to allow this verb before `act` carries it out?

No model is called here, and nothing is carried out: this script only reads the verb `plan` said
and answers `ask`. When it is true the run pauses at `approve`, which whoever drives the run
answers; Caesar's harness answers it by asking the person at the terminal. This file is the
whole of the policy, and changing the policy is editing it.

Asked first:

    shell     any command that is not, in every part, one of the read-only commands below; and any
              command that names a file that usually holds secrets
    read      a file that usually holds secrets
    write     a file that usually holds secrets, or anything under .git
    run       a procedure given as a folder (its scripts are code nobody has reviewed)
    publish   always: it changes the catalog
    write     also any file of caesar's own procedure (and `act` refuses it unless evolve mode is on)

Never asked: search, runs, resume, a published procedure's run, and reads and writes of ordinary
files under the working directory.

The secrets check goes by names (`.env`, `*.pem`, `~/.ssh`, ...). A command that reads such a
file without naming it (`cat *`, `grep -r KEY .`) is not caught by it, though a recursive or
wildcard read of that kind is still only run unasked when every command in it is read-only.

stdin `{"state": {"verb": ..., "args": {...}}}`; stdout `{"ask": true|false, "reason": "..."}`.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

READ_ONLY = {"ls", "pwd", "cat", "head", "tail", "wc", "echo", "printf", "grep", "egrep", "fgrep", "rg", "find", "stat", "file",
             "du", "df", "tree", "sort", "uniq", "cut", "tr", "date", "which", "basename", "dirname", "realpath", "diff", "cmp",
             "true", "test", "[", "git"}
GIT_READ_ONLY = {"status", "log", "diff", "show", "rev-parse", "ls-files", "check-ignore", "describe", "blame", "shortlog", "remote", "branch"}
FIND_ACTS = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
SECRET = re.compile(r"""(^|[\s/'"=])\.env(\.[\w.-]+)?($|[\s'"])|\.pem\b|\.key\b|\.p12\b|\.pfx\b|\bid_(rsa|dsa|ecdsa|ed25519)\b|\.netrc\b|\.npmrc\b|\.pypirc\b
                        |credentials|\.ssh\b|\.aws\b|\.gnupg\b|\.kube\b|keychain|\.config/(caesar|aip|gh)\b|neo4j\.env|server\.toml|secrets?\.(json|ya?ml|toml|txt)""", re.I | re.X)
PARTS = re.compile(r"\|\||&&|[;|\n]")
QUIET = re.compile(r"\s*(\d?>\s*/dev/null|2>&1)")        # throwing output away, or folding stderr into stdout, changes nothing


def secret(text: str) -> bool:
    return bool(SECRET.search(text))


def outside(word: str) -> bool:
    """Whether a word of a command names a place outside the working directory."""
    piece = word.split("=", 1)[-1] if word.startswith("-") else word
    if piece == "/dev/null" or not (piece.startswith(("/", "~")) or ".." in piece.split("/")):
        return False
    here = Path.cwd().resolve()
    try:
        there = Path(os.path.expanduser(piece))
        there = (there if there.is_absolute() else here / there).resolve()
    except (OSError, RuntimeError, ValueError):
        return True
    return there != here and here not in there.parents


def shell_reason(command: str) -> str:
    """Why a command is asked about, or "" when every part of it only reads."""
    if secret(command):
        return "it names a file that usually holds secrets, and what it prints goes to the model and into the run record"
    command = QUIET.sub("", command)
    if any(mark in command for mark in (">", "`", "$(", "<(")) or re.search(r"(^|[^&])&($|[^&])", command):
        return "it redirects output, substitutes a command or runs in the background"
    for part in PARTS.split(command):
        if not part.strip():
            continue
        try:
            words = shlex.split(part)
        except ValueError:
            return "it could not be read as a command"
        if not words:
            continue
        name = words[0]
        if words == ["caesar", "--console"]:              # opens the record of the runs for the person: nothing is changed
            continue
        if "=" in name or name not in READ_ONLY:
            return f"`{name}` is not one of the read-only commands"
        beyond = next((w for w in words[1:] if outside(w)), "")
        if beyond:
            return f"it reads {beyond}, which is outside the working directory, and what it prints goes to the model and into the run record"
        if name == "find" and FIND_ACTS & set(words):
            return "`find` is given an action that runs or deletes"
        if name == "git":
            sub = next((w for w in words[1:] if not w.startswith("-")), "")
            if words[1:2] != [sub] or sub not in GIT_READ_ONLY:
                return f"`git {sub or words[1] if len(words) > 1 else ''}`".strip() + " is not one of the read-only git commands"
            rest = words[2:]
            if sub == "branch" and any(w.startswith("-") and w not in ("-a", "-r", "-v", "-vv", "--list", "--show-current", "--all") or not w.startswith("-") for w in rest):
                return "`git branch` is given more than a listing"
            if sub == "remote" and any(w not in ("-v", "show", "get-url", "origin") for w in rest):
                return "`git remote` is given more than a listing"
    return ""


def reason_of(verb: str, args: dict) -> str:
    if verb == "shell":
        return shell_reason(str(args.get("command") or ""))
    own = os.environ.get("CAESAR_SELF")
    if verb in ("write", "publish") and own:
        target, mine = (Path.cwd() / str(args.get("path") or ".")).resolve(), Path(own).resolve()
        if target == mine or mine in target.parents:
            return "it changes caesar's own procedure" if verb == "write" else "it publishes a new revision of caesar itself"
    if verb in ("read", "write"):
        path = str(args.get("path") or "")
        if secret(" " + path + " "):
            return "the file usually holds secrets" + (", and what is read goes to the model and into the run record" if verb == "read" else "")
        if verb == "write" and ".git" in path.replace("\\", "/").split("/"):
            return "it writes inside .git"
        return ""
    if verb == "run":
        name = str(args.get("procedure") or "")
        return "it runs a procedure from a folder, whose scripts nobody has reviewed" if ("/" in name or name.startswith(".")) else ""
    if verb == "publish":
        return "it publishes a new revision over a procedure the catalog already has" if args.get("revise") else "it changes the catalog"
    return ""


def main() -> None:
    state = json.load(sys.stdin)["state"]
    verb, args = state.get("verb"), state.get("args")
    if isinstance(verb, dict):
        verb = verb.get("value")
    reason = reason_of(str(verb), args if isinstance(args, dict) else {})
    print(json.dumps({"ask": bool(reason), "reason": reason}))


if __name__ == "__main__":
    main()
