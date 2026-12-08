"""Dawn: caesar reads what the person has already done and builds procedures from it, unattended.

What keeps it safe is here, not in a prompt:

- No model is shown a transcript. `prepare` writes digests: the person's own words and the
  agent's prose, cut short, with tool output left out and every secret-shaped string replaced
  (`redact`). Projects are lettered, not named, and home folders are `~`.
- The agent works in a folder of its own with the shell verb off, so it reads the digests and
  nothing else on the machine.
- `Approver` stands in for the person: it allows a procedure in that folder to be tried and
  published, and nothing else. A folder that `scan` finds a secret-shaped string in is not
  published.
- Past its time (the effort's, and a quarter more) the models stop answering.

`record` keeps, per profile, what each dawn read up to, so the next one reads only what is new.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from pathlib import Path

from caesar.profile import Profile

# name: (what the menu says, minutes, sessions read, procedures at most, sub-agents in all)
EFFORTS = {
    "taste": ("A taste", 12, 8, 1, 6),
    "lunch": ("Lunch break", 45, 25, 3, 12),
    "afternoon": ("An afternoon", 150, 60, 6, 24),
    "overnight": ("Overnight", 360, 150, 12, 48),
}
SOURCES = {
    "claude": ("Claude Code sessions", Path.home() / ".claude" / "projects"),
    "codex": ("Codex sessions", Path.home() / ".codex" / "sessions"),
}
OWN = "caesar"                       # the source that is this profile's own record: what the person asked caesar, and what it did

SECRET_SHAPES = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(r"\b(sk|pk|rk)-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"\bnams_[A-Za-z0-9_-]{8,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(://[^/\s:@]+:)[^@\s/]+@"),                                   # a password in a URL
    re.compile(r"(?i)\b([\w.-]*(passw(or)?d|secret|token|api[_-]?key|apikey|credential|auth)[\w.-]*\s*[:=]\s*)(\"[^\"\n]*\"|'[^'\n]*'|[^\s,;]+)"),
    re.compile(r"\b(?=[A-Za-z0-9+/_=-]*\d)(?=[A-Za-z0-9+/_=-]*[A-Za-z])[A-Za-z0-9+/_=-]{32,}"),   # any long run of key-like characters
]
PERSONAL = [
    (re.compile(r"\b[\w.+-]+@[\w-]+(\.[\w-]+)+\b"), "[email]"),
    (re.compile(r"(/Users|/home)/[^/\s\"']+"), "~"),
    (re.compile(r"\b(?!127\.|0\.|10\.0\.0\.)\d{1,3}(\.\d{1,3}){3}\b"), "[address]"),
]
GONE = "[removed]"


def redact(text: str) -> tuple[str, int]:
    """The text with every secret-shaped string and personal detail replaced. How many were."""
    found = 0
    for shape in SECRET_SHAPES:
        keep = shape.groups and shape.pattern.startswith("(?i)") and ("://" in shape.pattern or "passw" in shape.pattern)
        text, n = shape.subn((lambda m: m.group(1) + GONE + ("@" if "://" in m.group(1) else "")) if keep else GONE, text)
        found += n
    for shape, put in PERSONAL:
        text, n = shape.subn(put, text)
        found += n
    return text, found


def scan(folder: Path) -> list[str]:
    """The files of a folder that hold a secret-shaped string (personal details aside)."""
    hits = []
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.stat().st_size < 2_000_000:
            text = path.read_text(encoding="utf-8", errors="replace")
            if leaks(text):
                hits.append(str(path.relative_to(folder)))
    return hits


ASSIGNED = next(shape for shape in SECRET_SHAPES if "passw" in shape.pattern)
LITERAL = re.compile(r"""["']?(?=[^"'\s]*\d)[A-Za-z0-9+/_=.!@#%^&*-]{8,}["']?$""")      # eight or more key-like characters with a digit


def leaks(text: str) -> bool:
    """Whether a file a procedure is made of holds a secret. Stricter about `name = value` than
    `redact` is: code and prose say `token = args.token` and `Credentials: none` honestly, so
    there only a literal value that looks like a key counts."""
    if any(shape.search(text) for shape in SECRET_SHAPES if shape is not ASSIGNED):
        return True
    return any(LITERAL.match(found.group(found.lastindex)) for found in ASSIGNED.finditer(text))


NOISE = re.compile(r"<(system-reminder|command-[\w-]+|local-command-[\w-]+|pasted_content[^>]*|task-notification)>.*?</\1>|<[\w-]+>.*?</[\w-]+>", re.S)


def said(row: dict) -> list[tuple[str, str]]:
    """What one line of a session file carries that is safe to keep: (who, text). The person's
    typed words and the agent's prose and the names of the tools it used. Never a tool's output,
    a file's contents, the agent's private thinking, or a harness note."""
    if row.get("type") not in ("user", "assistant") or row.get("isMeta") or row.get("isSidechain") or row.get("isCompactSummary"):
        return []
    who = "person" if row["type"] == "user" else "agent"
    content = (row.get("message") or {}).get("content")
    parts = [{"type": "text", "text": content}] if isinstance(content, str) else [p for p in content or [] if isinstance(p, dict)]
    out = []
    for part in parts:
        if part.get("type") == "text":
            text = redact(" ".join(NOISE.sub(" ", str(part.get("text") or "")).split()))[0]    # before it is cut: half a key is still a key
            if text:
                out.append((who, text[:600 if who == "person" else 300]))
        elif part.get("type") == "tool_use" and who == "agent":
            out.append(("tool", str(part.get("name") or "")[:40]))
    return out


def digest(path: Path, cap: int = 5000) -> str:
    """One session as a short, redacted outline; "" when the person said nothing in it."""
    lines, tools, spoke = [], [], False
    with path.open(encoding="utf-8", errors="replace") as rows:
        for line in rows:
            if len(line) > 400_000:                      # a blob, not a message
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            for who, text in said(row) if isinstance(row, dict) else []:
                if who == "tool":
                    tools.append(text)
                    continue
                if tools:
                    lines.append("  (tools: " + ", ".join(dict.fromkeys(tools)) + ")")
                    tools = []
                spoke = spoke or who == "person"
                lines.append(f"{who}: {text}")
    text = "\n".join(lines)
    return (text if len(text) <= cap else text[:cap] + "\n(this outline stops here on purpose; the session went on)") if spoke else ""


def sessions(source: str, since: float = 0.0) -> list[Path]:
    """The source's session files changed after `since`, newest first. A source is a name in
    `SOURCES` or a path: a folder is searched for .jsonl, .md and .txt files."""
    root = SOURCES[source][1] if source in SOURCES else Path(source).expanduser()
    if root.is_file():
        found = [root]
    else:
        found = [p for kind in ("*.jsonl", "*.md", "*.txt") for p in root.rglob(kind)] if root.is_dir() else []
    found = [p for p in found if p.stat().st_mtime > since and "/subagents/" not in str(p)]
    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)


def own_runs(since: float = 0.0, cap: int = 5000):
    """This profile's own sessions with caesar, newest first, each as (when, outline): what the
    person asked and how it ended, turn by turn, with the verbs it took. Dawn's own sessions are
    left out. Redacted like any other source."""
    from datetime import datetime

    from aip import Client

    from caesar import show
    client = Client()
    for name, began, _, _, _ in show.sessions(client, 500):
        try:
            when = datetime.fromisoformat(began).timestamp()
        except ValueError:
            when = 0.0
        if name.startswith("dawn-") or when <= since:
            continue
        lines = []
        for run in show.session(client, name):
            if run["depth"]:
                continue
            lines.append("person: " + redact(" ".join(str(run["task"]).split()))[0][:600])
            verbs = [f"{verb} ({status})" for verb, _, status, _ in run["steps"]]
            if verbs:
                lines.append("  (verbs: " + ", ".join(verbs[:40]) + ")")
            if run["end"]:
                lines.append("agent: " + redact(" ".join(str(run["end"]).split()))[0][:300])
        text = "\n".join(lines)
        yield when, text if len(text) <= cap else text[:cap] + "\n(this outline stops here on purpose; the session went on)"


def outlines(source: str, since: float):
    """A source's sessions, newest first, each as (what groups it, when, outline)."""
    if source == OWN:
        for when, text in own_runs(since):
            yield "caesar", when, text
        return
    for path in sessions(source, since):
        text = digest(path) if path.suffix == ".jsonl" else redact(path.read_text(encoding="utf-8", errors="replace")[:6000])[0]
        yield str(path.parent), path.stat().st_mtime, text


def prepare(profile: Profile, source: str, effort: str, since: float = 0.0) -> tuple[Path, int, float]:
    """Write the digests the agent will read, under a new folder of the profile's. The folder,
    how many sessions went in, and the newest one's time."""
    most = EFFORTS[effort][2]
    work = profile.home / "dawn" / (time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2))
    (work / "digests").mkdir(parents=True)
    projects, kept, newest, sheet, sheets = {}, 0, since, "", 0

    def flush() -> None:
        nonlocal sheet, sheets
        if sheet:
            sheets += 1
            (work / "digests" / f"{sheets:03}.md").write_text(sheet + "(end of this file: nothing is missing after this line)\n", encoding="utf-8")
            sheet = ""

    for group, when, text in outlines(source, since):
        if kept >= most:
            break
        if len(text) < (60 if source == OWN else 200):
            continue
        kept, newest = kept + 1, max(newest, when)
        project = projects.setdefault(group, chr(ord("A") + len(projects) % 26) + (str(len(projects) // 26) if len(projects) > 25 else ""))
        entry = f"## Session {kept}, project {project}, {time.strftime('%Y-%m-%d', time.localtime(when))}\n\n{text}\n\n"
        if len(sheet) + len(entry) > 16_000:            # the read verb shows 20,000 characters of a file
            flush()
        sheet += entry
    flush()
    return work, kept, newest


README = "references/README.md"       # where a procedure's own account of itself goes: a file at the folder's top is not published with it


def brief(source: str, effort: str, count: int, sheets: int, earlier: list[str], naming: bool = True) -> str:
    """The task dawn gives the agent."""
    title, minutes, _, most, _ = EFFORTS[effort]
    kind = SOURCES[source][0] if source in SOURCES else "of this person's earlier sessions with you" if source == OWN else "files the person pointed at"
    before = (f"Earlier dawns on this profile built: {', '.join(earlier)}. Do not build those again; when the digests show one of them "
              "falling short, change it with `edit_procedure` and publish it with `revise: true`.\n\n") if earlier else ""
    naming_line = (" It ends with one line exactly like\n   `PROFILE: name | one line about this person's work` (one sentence, twenty words at most) where name is one lower-case word, "
                   "a name with some edge to it for an ape that does this work.\n   Both come from what the outlines show this person doing, "
                   "not from the procedures you happened to build, and neither names a person, company or product.") if naming else ""
    return f"""This is dawn. Nobody is watching and nobody will answer: do not finish with a question. You have about {minutes} minutes.

The folder `digests/` holds {sheets} file(s), `001.md` on, outlining {count} of this person's past work sessions ({kind}): what
they asked for, what the agent said, which tools it used. They are redacted and cut short on purpose. Your job is to find the
work this person does again and again and build a procedure for each, so that next time it is one run. At most {most}; fewer, and good, beats more.

{before}How:
1. Read every digest file (`read`; each fits in one read, and the shell verb is off). When you may delegate, hand each file to a sub-agent on the small model to report the kinds of work that recur in it.
2. Choose what recurs across sessions and would be the same steps each time. Skip one-off work, and skip anything the catalog already does (`search`).
3. For each, build it with `build_procedure` (on the builder model when there is one): `out` is a folder named for it, `documents` is "".
   Its pauses that ask a person are yours to answer from the digests; where they do not say, choose the plain, safe option.
4. Try it: `run` the folder with small made-up inputs. Fix what fails, and try again. A procedure that never reached `done` is not published.
5. Write `{README}` in its folder (below), then `publish` the folder. Only files under `references/`, `assets/` and `scripts/` travel
   with a published procedure, so the README goes there and nowhere else. A publish that comes back refused means either that file is
   missing or has no Provenance section, or a file in the folder holds something shaped like a key or password: put it right and publish
   again; if you cannot, leave the procedure unpublished and say so.
6. `finish`. The note says what you built and why, and what you tried and dropped.{naming_line}

What must never go into a procedure, its prompts, its scripts, its README or your note: a key, password, token or anything like one;
a person's, company's, customer's or product's name; an email address, host name, internal URL or file path from the digests; figures or
facts about the person's business; any sentence quoted from a session. A procedure is general: it takes those things as inputs when it
needs them. `[removed]` in a digest marks where something was taken out; never guess what it was. If a kind of work cannot be made
general without such details, do not build it, and say so in the note.

`{README}` for each procedure, written for a stranger on another machine who never saw the sessions: what it does and when to use it;
its inputs with an example of each (made up); how it was tried and what came of it; what it does not handle; and a Provenance section
saying only this much: that caesar built it at dawn on {time.strftime('%Y-%m-%d')} from the outline of {count} {kind}, that the sessions
are not part of it and are not quoted, and which recurring kind of work it was distilled from, in general terms."""


class Approver:
    """Dawn's answer to the procedure's `approve` pause, in the person's place: a procedure in
    the dawn folder may be tried and published; nothing else that needs asking is allowed."""

    def __init__(self, work: Path, tell=lambda text, style="": None):
        self.work, self.tell, self.published = work.resolve(), tell, []

    def __call__(self, asked: dict) -> bool:
        verb = asked.get("verb")
        verb = str(verb.get("value") if isinstance(verb, dict) else verb)
        args = asked.get("args") if isinstance(asked.get("args"), dict) else {}
        named = str(args.get("path") or args.get("procedure") or "")
        folder = (self.work / named).resolve() if named else None
        inside = folder is not None and folder != self.work and self.work in folder.parents and (folder / "procedure.aip").is_file()
        if verb == "run" and inside:
            return True
        if verb == "publish" and inside:
            readme = folder / README
            if not readme.is_file() or "provenance" not in readme.read_text(encoding="utf-8", errors="replace").lower():
                self.tell(f"  ! not published: {named} has no {README} with a Provenance section", "red")
                return False
            hits = scan(folder)
            if hits:
                self.tell(f"  ! not published: {named} holds something shaped like a secret in {', '.join(hits[:4])}", "red")
                return False
            self.published.append(named)
            return True
        self.tell(f"  ! dawn does not allow: {verb} {named or json.dumps(args)[:80]}", "yellow")
        return False


class Timed:
    """A model that stops answering once dawn is out of time."""

    def __init__(self, chat, until: float):
        self.chat, self.until = chat, until

    def __getattr__(self, name):
        return getattr(self.chat, name)

    def __call__(self, messages):
        if time.monotonic() > self.until:
            from aip.chat import ChatError
            raise ChatError("dawn is out of time; what it published stays published")
        return self.chat(messages)


NAMED = re.compile(r"^PROFILE:\s*([a-z][a-z0-9-]{1,30})\s*\|\s*(.+)$", re.M)


def named(note: str) -> tuple[str, str]:
    """The profile name and line the agent's note ends with, or ("", "")."""
    found = NAMED.findall(note or "")
    return (found[-1][0], " ".join(found[-1][1].split())) if found else ("", "")       # the whole line: a cut one reads as broken


def record(profile: Profile, entry: dict | None = None) -> list[dict]:
    """The profile's dawns so far; with `entry`, after adding it."""
    path = profile.home / "dawn.json"
    runs = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    if entry is not None:
        runs.append(entry)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(runs, indent=2), encoding="utf-8")
    return runs
