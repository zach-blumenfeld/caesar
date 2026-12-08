"""The `caesar` command: a task in, the answer or a question out. It builds the chat models from
Caesar's configuration (`caesar.config`; with none, the one model `aip config agent` names),
hands aip the decision model, counts what each model's calls spend, and reads a session's earlier
turns from the record. The agent is `caesar.agent`; this file is the terminal around it."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import sys
import threading
from pathlib import Path
import time

from aip import AipError, Client, Done
from aip.chat import ChatClient, ChatError
from rich.console import Console
from rich.markdown import Markdown
from rich.text import Text

from caesar.agent import AGENT, GENERAL, PROCEDURE, Caesar, Limits
from caesar import show
from caesar.config import USES, ConfigError, config_path, export_decision, export_server, init, load


def new_session() -> str:
    return f"caesar-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"


MOST_EARLIER = 40_000      # characters of the session so far an agent is shown


def history(client: Client, session: str, text: str) -> str:
    """The procedure's `earlier` input: this session's earlier runs of the first agent, oldest
    first, each as what the person asked and the note it ended with. Empty when the session has
    no runs. Past `MOST_EARLIER` characters the oldest turns are dropped."""
    runs = client.runs(name=AGENT, session=session)
    if not runs:
        return ""
    lines = []
    for row in reversed(runs):
        record = client.run_record(row.run_id)
        note = (record.result or {}).get("note") or (record.error or {}).get("message") or ""
        turn = f"The person: {(record.data.get('state') or {}).get('task') or ''}"
        lines.append(turn + (f"\nYou: {note}" if note else ""))
    while len(lines) > 1 and sum(map(len, lines)) > MOST_EARLIER:
        lines.pop(0)
    return "\n\n".join(lines)


class Counted:
    """A chat model that counts its calls and tokens, across the agents that share it."""

    def __init__(self, chat):
        self.chat, self.lock = chat, threading.Lock()
        self.calls = self.prompt = self.completion = 0
        self.name, self.on_reply = "", None              # set by `main` to show each verb as it is chosen
        self.waiting: dict[int, float] = {}              # the calls under way, each with when it began

    def __call__(self, messages):
        mine = threading.get_ident()
        self.waiting[mine] = time.monotonic()
        try:
            reply = self.chat(messages)
        finally:
            self.waiting.pop(mine, None)
        if self.on_reply:
            self.on_reply(self.name, reply)
        with self.lock:
            self.calls += 1
            self.prompt += reply.prompt_tokens
            self.completion += reply.completion_tokens
        return reply


def models_of(config, name: str | None) -> tuple[dict[str, Counted], dict[str, str], dict[str, str]]:
    """The chat of every configured model, what each is for, and its model id. With no
    `general` in the file it is the model `aip config agent` names; `name` is asked of it instead."""
    chats = {m.name: ChatClient(m.uri, m.key, m.model, timeout=m.timeout, retries=1) for m in config.models.values()}
    uses = {m.name: m.use for m in config.models.values()}
    if GENERAL not in chats:
        chats, uses = {GENERAL: Client().chat(), **chats}, {GENERAL: USES[GENERAL], **uses}
    if name and name not in chats:                       # not a configured name: a model id for `general`
        chats[GENERAL].model = name
    return {n: Counted(c) for n, c in chats.items()}, uses, {n: str(getattr(c, "model", "") or "") for n, c in chats.items()}


OUT, ERR = Console(highlight=False), Console(stderr=True, highlight=False)   # colour only on a terminal, none under NO_COLOR
ACCENT, TOP, BOTTOM = "#e0a84a", (242, 193, 78), (217, 98, 43)                # the prompt and commands; the ape, head to foot


def say(console: Console, *parts) -> None:
    """One line of plain strings and (text, style) pairs, never wrapped or read as markup."""
    console.print(Text.assemble(*parts), soft_wrap=True)


def problem(message: str, console: Console = ERR) -> None:
    say(console, ("caesar: ", "bold red"), message)


def progress(event: dict) -> None:
    indent = "  " * event["depth"]
    if event["event"] == "agent" and event["depth"] and event["model"] == "builder":
        phase("building, on a sub-agent", event["task"])
    if event["event"] == "agent" and event["depth"]:
        say(ERR, indent, ("sub-agent ", "cyan"), (event["session"], "dim"), " on ", (str(event["model"]), "magenta"),
            ": " + " ".join(event["task"].split())[:100])
    elif event["event"] == "report":
        say(ERR, indent, ("report ", "green"), (event["session"], "dim"), ": " + " ".join(event["report"].split())[:100])


SHOWN = {"shell": "command", "read": "path", "write": "path", "run": "procedure", "search": "query", "resume": "run_id", "publish": "path"}


PHASE = {"text": ""}                 # what the turn is in the middle of, for the spinner: building, publishing
BUILDERS = ("build_procedure", "make_procedure", "edit_procedure")


def phase(text: str, detail: str = "") -> None:
    """Say once that the turn has gone into building (or publishing), and keep it in the spinner."""
    if PHASE["text"] != text:
        PHASE["text"] = text
        say(ERR, ("  * ", f"bold {ACCENT}"), (text, "bold"), (("  " + show.one_line(detail, 90)) if detail else "", "dim"))


def building(verb: str, args: dict) -> None:
    mine = str(PROCEDURE)
    path = str((Path.cwd() / str(args.get("path") or ".")).resolve()) if verb in ("write", "publish") else ""
    if verb == "run" and str(args.get("procedure") or "").split("@")[0] in BUILDERS:
        given = args.get("inputs") if isinstance(args.get("inputs"), dict) else {}
        phase("building a procedure", str(given.get("brief") or given.get("instruction") or given.get("description") or args.get("procedure")))
    elif verb == "write" and path.startswith(mine):
        phase("rebuilding caesar itself", str(args.get("path")))
    elif verb == "publish":
        phase("publishing caesar itself" if path == mine else "publishing a procedure", str(args.get("path")))


def activity(name: str, reply) -> None:
    """One line for the verb a model just chose, so a long task is seen to move."""
    text = reply.content or ""
    try:
        answer = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError:
        return
    verb = answer.get("verb") if isinstance(answer, dict) else None
    if not isinstance(verb, str) or verb == "finish":
        return
    args = answer.get("args") if isinstance(answer.get("args"), dict) else {}
    building(verb, args)
    detail = f"{len(answer.get('subtasks') or [])} sub-tasks" if verb == "delegate" else str(args.get(SHOWN.get(verb, "")) or "")
    say(ERR, ("  > ", "dim"), (verb, f"bold {ACCENT}"), " " + " ".join(detail.split())[:100], (f"  [{name}]", "dim"))


def forget_last_line(typed: str) -> None:
    """Keep an answer to a question out of the prompt's history."""
    readline = sys.modules.get("readline")
    if readline and typed and readline.get_current_history_length():
        readline.remove_history_item(readline.get_current_history_length() - 1)


class Asker:
    """Answers the procedure's `approve` pause by asking the person at the terminal: y, n, or a
    for yes to everything until caesar exits. Agents run at once, so one question at a time; the
    spinner stops while it waits. With no terminal to ask at the answer is no; `--yes` is yes."""

    def __init__(self, yes: bool = False):
        self.yes, self.lock, self.spinner = yes, threading.Lock(), None

    def __call__(self, asked: dict) -> bool:
        verb = asked.get("verb")
        verb = verb.get("value") if isinstance(verb, dict) else verb
        args = asked.get("args") if isinstance(asked.get("args"), dict) else {}
        what = str(args.get(SHOWN.get(str(verb), "")) or json.dumps(args, ensure_ascii=False))
        if self.yes:
            return True
        if not (sys.stdin.isatty() and ERR.is_terminal):
            say(ERR, ("  ! ", "yellow"), (str(verb), f"bold {ACCENT}"), " " + show.one_line(what, 100), ("  not allowed: nobody to ask (--yes allows without asking)", "yellow"))
            return False
        with self.lock:
            if self.yes:                                 # a said while this one waited
                return True
            if self.spinner:
                self.spinner.stop()
            try:
                say(ERR, ("\n  caesar wants to ", "bold yellow"), (str(verb), f"bold {ACCENT}"), (f"  [{asked.get('session')}]", "dim"))
                ERR.print(Text(what, style="bold"), soft_wrap=True)
                say(ERR, ("  asked because " + str(asked.get("reason") or "of what it does"), "dim"))
                answer = input("  allow? [y]es  [n]o  [a]ll until caesar exits: ").strip().lower()
                forget_last_line(answer)
            except (EOFError, KeyboardInterrupt):
                answer = "n"
            finally:
                if self.spinner:
                    self.spinner.start()
            self.yes = answer in ("a", "all")
            return self.yes or answer in ("y", "yes")


def turn(caesar: Caesar, first: str, text: str, session: str, quiet: bool = False, console_url: str | None = None) -> int:
    """One task or one reply: print the note, and on stderr what it took. On a terminal the note
    is rendered as Markdown, its code highlighted; piped, it is the note's own text."""
    began, PHASE["text"] = time.monotonic(), ""
    working = ERR.status("working, Ctrl-C stops", spinner="dots") if ERR.is_terminal and not quiet else contextlib.nullcontext()
    if isinstance(caesar.approve, Asker):
        caesar.approve.spinner = working if ERR.is_terminal and not quiet else None
    over = threading.Event()

    def tick() -> None:                                  # say what is being waited on, and for how long
        while not over.wait(1.0):
            now = time.monotonic()
            calls = [f"{name} {now - min(chat.waiting.values()):.0f}s" for name, chat in caesar.models.items() if getattr(chat, "waiting", None)]
            doing = (PHASE["text"] + ": " if PHASE["text"] else "") + ("waiting on " + ", ".join(calls) if calls else "working")
            working.update(doing + f"  ({now - began:.0f}s, Ctrl-C stops)")

    if ERR.is_terminal and not quiet:
        threading.Thread(target=tick, daemon=True).start()
    try:
        with working:
            result = caesar.ask(text, session, history(Client(), session, text), first)
    except (AipError, ChatError) as exc:
        over.set()
        problem(str(exc))
        return 1
    except KeyboardInterrupt:
        over.set()
        problem(f"stopped; what it had done is in aip runs --session {session}")
        return 1
    over.set()
    if isinstance(result, Done):
        note = result.result.get("note") or ""
        OUT.print(Markdown(note)) if OUT.is_terminal else print(note)
    else:
        problem(f"left paused at {result.step} (run {result.run_id}): {caesar.gave_up}")
    spent = "; ".join(f"{name} {chat.calls} calls, {chat.prompt} + {chat.completion} tokens"
                      for name, chat in caesar.models.items() if chat.calls)
    say(ERR, (f"[{time.monotonic() - began:.0f}s; session {session}; {spent or 'no model calls'}; {caesar.started} sub-agents; /history or caesar --history {session}{'; console ' + console_url if console_url else ''}]", "dim"))
    return 0 if isinstance(result, Done) else 1


def line_editing():
    """Up and down recall earlier lines, kept between sessions beside the configuration. Returns
    the readline module, or None where there is none (the prompt then has no history)."""
    try:
        import atexit
        import readline
    except ImportError:
        return None
    kept = config_path().parent / "history"
    try:
        readline.read_history_file(kept)
    except OSError:
        pass
    readline.set_history_length(2000)

    def keep() -> None:
        try:
            kept.parent.mkdir(parents=True, exist_ok=True)
            readline.write_history_file(kept)
        except OSError:
            pass

    atexit.register(keep)
    return readline


HELP = """\
/help     this list
/models   the configured models and the decision model
/session  this session's name, and how to come back to it
/history  what this session did: every verb and what came of it, sub-agents included
          `/history all` lists the sessions; `/history SESSION` shows another one
/init     write a starting configuration file, if there is none
/build-myself   turn build-myself mode on or off: on, caesar may change and republish its own procedure, asking each time
/exit     leave (also /quit, or Ctrl-D)
Any other line is a task, or the reply to what caesar last asked.
Before it changes anything, runs unreviewed code or reads a file of secrets, caesar asks: y, n, or a for all.
Models are configured in ~/.config/caesar/config.toml (/init writes one to edit), or with `aip config agent`.
Flags, given when starting: `caesar --help`."""


MASCOT = r'''
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⡀⣠⣤⣤⣄⣀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣰⣿⣿⣿⣿⣿⣿⣿⣯⣄⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⣴⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣦⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⡴⠋⣽⠀⠀⢀⣤
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⣾⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡿⠿⠶⣤⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢸⡃⠀⢧⣀⣀⡼⠙⡇
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣸⣿⣿⣿⣿⣿⡟⠉⠀⢀⠤⠭⡉⠁⢀⠤⠤⡈⣷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠘⢧⡀⠀⠈⠉⠀⣰⠇
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⠁⠀⠀⠀⣴⣦⠀⠀⠀⣴⣦⠀⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢸⡇⠀⠀⡶⠛⠁
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣰⠏⣠⣈⠹⣿⣿⣆⠀⠀⠀⠈⠁⠀⠀⠀⠈⠁⠐⣿⣆⠀⠀⠀⠀⠀⠀⠀⠀⠀⣼⠁⠀⢸⡇
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢿⡀⠰⣿⣾⣿⣿⣿⠀⠀⠀⠀⠀⠉⠀⠉⠀⠀⠀⠘⢻⣦⠀⠀⠀⠀⠀⠀⣠⠞⠛⠛⠳⢾⣅
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠈⢳⣤⣨⣿⣿⣿⣿⣿⡟⠀⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣻⣇⠀⠀⠀⠀⠀⣻⠶⠶⢦⣄⠀⠈⠻⣆
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣼⣿⣿⣿⣿⣿⣿⣿⡇⠈⠉⠓⠦⠤⠤⠤⠤⠖⠚⠉⢸⣿⠀⠀⠀⠀⢸⣧⣄⣀⡀⠀⠀⠀⠀⣿⡆
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣀⣴⣿⣿⣿⣿⡿⣿⣿⣿⣿⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⣾⡇⠀⠀⠀⠀⢸⣀⣀⠀⠈⠀⠀⠀⢰⣿⣇
⠀⠀⠀⠀⠀⠀⠀⣀⣤⣴⣾⣿⣿⣿⣿⣿⣿⣿⣮⣻⣿⣿⣿⣷⣤⣀⡀⠀⠀⢀⣀⣴⣿⣿⣿⣿⣿⣷⣦⣼⣁⠈⠉⠁⠀⠀⠀⣾⣿⣿
⠀⠀⠀⠀⢀⣴⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⠿⢿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡿⠿⠛⠿⣿⣿⣿⣿⣏⠛⢷⡀⠀⠀⣼⣿⣿⣿⣦⡀
⠀⠀⠀⢠⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣧⠀⠀⠀⠀⠀⠀⠉⠉⠙⠛⠿⣿⣿⠟⠁⠀⠀⠀⠀⠀⠙⢿⣿⣿⣿⣮⡻⣶⣾⣿⣿⣿⣿⣿⣿⣆
⠀⠀⠀⣾⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠹⣆⠀⠀⠀⠀⠀⠀⠀⠈⢿⣿⣿⣿⡇⣿⣿⣿⣿⣿⣿⣿⣿⣿⣧
⠀⠀⢀⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡟⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢹⡆⠀⠀⠀⠀⠀⠀⠀⢸⣿⣿⣿⢹⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣧
⠀⢠⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣷⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⣼⣿⣿⣿⣾⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡆
⢀⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⢻⣿⣿⣶⣄⡀⠀⠀⠀⠀⠀⠀⠀⠀⣀⣼⣷⣄⣀⡀⠀⣀⣠⣾⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡟⠇
⢸⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⠿⣡⣿⣿⣿⣿⣿⣿⣿⣷⣶⣶⡶⠶⠛⠛⠉⠉⣿⠉⠉⠛⠻⣿⣿⡿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡇
⢸⣿⣿⣿⣿⣿⣿⣿⣿⣿⣶⣍⠁⠸⣿⣿⣿⣿⣿⣿⣿⣿⣏⠁⠀⠀⠀⠀⠀⠀⠀⡟⠀⠀⠀⢰⣿⣿⠃⠈⠻⢿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡿⠁
⢸⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣷⣄⠈⠻⣿⣿⣿⣿⣿⣿⣿⣷⡄⠀⠀⣀⡠⣤⣼⡧⠤⠀⢠⣿⡿⠃⠀⠀⠀⠀⠈⠛⠻⠿⢿⣿⣿⣿⣿⠿⠉
⠀⢻⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣦⣀⣸⣿⣿⣿⣿⣿⣿⣿⡀⠀⠀⠀⠀⠀⣼⠀⠀⠀⣸⣿⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠉⠁
⠀⠀⠙⢿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⠏⠁⠀⠉⠙⢿⣿⣿⣿⣷⣄⣀⠀⠀⢠⣟⣀⣀⣴⣿⣿⠁
⠀⠀⠀⠀⠈⠙⠿⢿⣿⣿⣿⣿⣿⣿⡏⠀⠀⡀⠈⠲⣄⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⠇
⠀⠀⠀⠀⠀⠀⠀⠀⠈⠉⠛⠛⠿⠿⢄⣀⣀⣈⣳⣄⣽⣿⣿⣿⣿⣿⣿⣿⡿⠿⠿⠿⠛⠛⠋
'''


def greet() -> None:
    """What the prompt loop opens with: on a terminal the ape, shaded head to foot; one line otherwise."""
    if not ERR.is_terminal:
        print("caesar: a task, or /help", file=sys.stderr)
        return
    rows = MASCOT.strip("\n").splitlines()
    width = max(map(len, rows)) + 4
    labels = {11: ("caesar", "bold"), 12: ("a task, or /help", "dim")}
    for i, row in enumerate(rows):
        shade = "#%02x%02x%02x" % tuple(round(a + (b - a) * i / (len(rows) - 1)) for a, b in zip(TOP, BOTTOM))
        say(ERR, (row.ljust(width), shade), labels.get(i, ""))
    ERR.print()


MARK = {"done": "green", "ran": "green", "read": "green", "written": "green", "found": "green", "reported": "green",
        "published": "green", "paused": "yellow", "refused": "red", "failed": "red", "timed_out": "red"}


def show_history(wanted: str, console_url: str | None = None) -> None:
    """A session's runs as an outline, or with `all` the sessions there are."""
    client = Client()
    if wanted == "all":
        rows = show.sessions(client)
        for name, began, count, status, task in rows:
            say(OUT, (name, f"bold {ACCENT}"), (f"  {began[:16].replace('T', ' ')}  {count} run(s)  ", "dim"), (status, MARK.get(status, "")), "  " + task)
        if not rows:
            say(OUT, "caesar: no sessions are recorded here")
        return
    runs = show.session(client, wanted)
    if not runs:
        problem(f"no runs are recorded for session {wanted}; `/history all` lists the sessions", OUT)
    for run in runs:
        pad = "  " * run["depth"]
        say(OUT, pad, ("sub-agent " if run["depth"] else "task ", "cyan"), (run["session"], "dim"), (f"  run {run['run_id']}  ", "dim"),
            (run["status"], MARK.get(run["status"], "")))
        say(OUT, pad, "  " + show.one_line(run["task"], 300))
        for verb, detail, status, came in run["steps"]:
            say(OUT, pad, ("  > ", "dim"), (verb, f"bold {ACCENT}"), " " + detail, ("  " + status, MARK.get(status, "dim")))
            if came:
                say(OUT, pad, ("      " + came, "dim"))
        if run["end"]:
            say(OUT, pad, ("  = ", "dim"), show.one_line(run["end"], 400))
    if runs:
        say(OUT, (f"every step: aip runs RUN_ID" + (f"; the console: {console_url}" if console_url else ""), "dim"))


def show_help() -> None:
    for line in HELP.splitlines():
        name = line.split()[0] if line.startswith("/") else ""
        say(OUT, (name, f"bold {ACCENT}"), line[len(name):])


def show_models(chats, uses, ids, first: str, config) -> None:
    for name in chats:
        say(OUT, (name, f"bold {ACCENT}"), " (the first agent)" if name == first else "", ": ", (ids[name], "cyan"),
            (f"  {uses.get(name)}" if uses.get(name) else "", "dim"))
    decision = Client().settings
    there = getattr(decision, "decision_model_key", None) or os.environ.get("AIP_DECISION_MODEL_KEY")
    say(OUT, "decision model: ", ("configured", "green") if there else ("none", "yellow"),
        (f"  (from {config.path if config.decision else 'aip config'})", "dim"))
    say(OUT, "runs are recorded at: ", (str(Client().settings.server or "this machine only"), "cyan"),
        (f"  console: {config.console}" if config.console else "", "dim"))


def write_config() -> None:
    path, written = init()
    if written:
        say(OUT, "caesar: wrote ", (str(path), "cyan"), "; every table in it is commented out. Edit it, then start caesar again.")
    else:
        say(OUT, "caesar: ", (str(path), "cyan"), " is already there; it was left as it is")


def command(text: str, models, session: str = "", console_url: str | None = None) -> bool:
    """Carry out one slash command of the prompt loop; False when it is to leave."""
    name = text.split()[0]
    if name in ("/exit", "/quit"):
        return False
    if name == "/help":
        show_help()
    elif name == "/models":
        models()
    elif name == "/init":
        write_config()
    elif name == "/build-myself":
        on = os.environ.get("CAESAR_BUILD_MYSELF") != "1"
        os.environ["CAESAR_BUILD_MYSELF"] = "1" if on else "0"
        say(OUT, "build-myself mode is ", ("on", "bold green") if on else ("off", "bold"),
            (": caesar may change its own procedure and publish it as a new revision; it asks before each change, and its tests must pass" if on
             else ": writes to caesar's own procedure are refused", "dim"))
    elif name == "/session":
        say(OUT, "session ", (session, f"bold {ACCENT}"), (f"   come back to it with: caesar --session {session}", "dim"))
    elif name == "/history":
        show_history((text.split() + [session])[1], console_url)
    else:
        problem(f"there is no command {name}; /help lists them", OUT)
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="caesar", description="An agent whose harness is one loop; the rest is an AIP procedure.")
    parser.add_argument("task", nargs="*", help="what is to be done; with --session, the reply to what it asked. None: a prompt loop")
    parser.add_argument("--session", help="carry on a session (it is printed after each turn)")
    parser.add_argument("--depth", type=int, default=Limits.depth, help="levels of sub-agent under the first agent (default %(default)s; 0: none)")
    parser.add_argument("--fanout", type=int, default=Limits.fanout, help="sub-agents one delegate may start (default %(default)s)")
    parser.add_argument("--agents", type=int, default=Limits.agents, help="sub-agents in all for one task (default %(default)s)")
    parser.add_argument("--model", help="the first agent's model: a name from the configuration, or a model id to ask `general` for")
    parser.add_argument("--models", action="store_true", help="show the configured models and the decision model, and stop")
    parser.add_argument("--history", nargs="?", const="all", metavar="SESSION", help="show what a session did, sub-agents included, and stop; with no session, list the sessions")
    parser.add_argument("--init", action="store_true", help="write a starting configuration file, if there is none, and stop")
    parser.add_argument("--yes", action="store_true", help="carry out every action without asking; by default a command that does more than read, a file of secrets, unreviewed code and a publish are asked about first")
    parser.add_argument("--build-myself", action="store_true", help="let caesar change its own procedure and publish it as a new revision; it asks before each change, and its tests must pass first")
    parser.add_argument("--no-shell", action="store_true", help="refuse the shell verb; the agent keeps the catalog, read and write")
    parser.add_argument("--workdir", help="where commands run and files are read and written (default the current directory)")
    parser.add_argument("-q", "--quiet", action="store_true", help="no progress lines")
    args = parser.parse_args(argv)
    if args.init:
        write_config()
        return 0
    os.environ["CAESAR_SELF"] = str(PROCEDURE)           # the procedure's scripts read these
    os.environ["CAESAR_BUILD_MYSELF"] = "1" if args.build_myself else "0"
    if args.no_shell:
        os.environ["CAESAR_SHELL"] = "0"                 # the procedure's scripts read it
    try:
        config = load()
        export_decision(config)
        export_server(config)
        if args.history:
            show_history(args.history, config.console)
            return 0
        chats, uses, ids = models_of(config, args.model)
    except (AipError, ConfigError) as exc:
        problem(str(exc))
        return 1
    first = args.model if args.model in chats else GENERAL
    if args.models:
        show_models(chats, uses, ids, first, config)
        return 0
    if not args.quiet:
        for name, chat in chats.items():
            chat.name, chat.on_reply = name, activity
    caesar = Caesar(chats, Limits(args.depth, args.fanout, args.agents), workdir=args.workdir,
                    on_event=None if args.quiet else progress, uses=uses, approve=Asker(args.yes))
    session = args.session or new_session()
    if args.task:
        return turn(caesar, first, " ".join(args.task), session, args.quiet, config.console)
    if not args.quiet:
        greet()
        say(ERR, ("session ", "dim"), (session, ACCENT), ("  (carried on)" if args.session else "  (new)", "dim"),
            ("   build-myself mode is on", "bold green") if args.build_myself else "")
    editing = line_editing()
    mark = ("\001", "\002") if editing else ("", "")      # readline must be told which of the prompt takes no room
    plain = not OUT.is_terminal or OUT.no_color or getattr(editing, "backend", "") == "editline"   # editline puts the colour in the wrong place
    prompt = "caesar> " if plain else f"{mark[0]}\033[1;38;2;224;168;74m{mark[1]}caesar>{mark[0]}\033[0m{mark[1]} "
    while True:                                          # a prompt loop: one session, each line a task, a reply or a /command
        try:
            text = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if text.startswith("/"):
            if not command(text, lambda: show_models(chats, uses, ids, first, config), session, config.console):
                return 0
        elif text in ("exit", "quit"):
            say(OUT, "caesar: ", (f"/{text}", f"bold {ACCENT}"), " leaves")
        elif text:
            turn(caesar, first, text, session, args.quiet, config.console)


if __name__ == "__main__":
    sys.exit(main())
