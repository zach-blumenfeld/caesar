"""The `caesar` command: a task in, the answer or a question out. It builds the chat models from
Caesar's configuration (`caesar.config`; with none, the one model `aip config agent` names),
hands aip the decision model, counts what each model's calls spend, and reads a session's earlier
turns from the record. The agent is `caesar.agent`; this file is the terminal around it."""

from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import os
import secrets
import sys
import threading
import webbrowser
from pathlib import Path
import time

from aip import AipError, Client, Done
from aip.chat import ChatError
from rich.console import Console
from rich.markdown import Markdown
from rich.padding import Padding
from rich.text import Text

from caesar.agent import AGENT, GENERAL, PROCEDURE, Caesar, Limits
from caesar.chat import Chat, cached_of
from caesar import dawn, memory, sandbox
from caesar import profile as profiles
from caesar import setup, show
from caesar.config import USES, ConfigError, config_path, export_decision, init, load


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
        self.calls = self.prompt = self.completion = self.cached = 0      # cached: prompt tokens the provider had kept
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
            self.cached += cached_of(reply)
        return reply


def models_of(config, name: str | None) -> tuple[dict[str, Counted], dict[str, str], dict[str, str]]:
    """The chat of every configured model, what each is for, and its model id. With no
    `general` in the file it is the model `aip config agent` names; `name` is asked of it instead."""
    chats = {m.name: Chat(m.uri, m.key, m.model, timeout=m.timeout, retries=1) for m in config.models.values()}
    uses = {m.name: m.use for m in config.models.values()}
    if GENERAL not in chats:
        chats, uses = {GENERAL: Client().chat(), **chats}, {GENERAL: USES[GENERAL], **uses}
    if name and name not in chats:                       # not a configured name: a model id for `general`
        chats[GENERAL].model = name
    return {n: Counted(c) for n, c in chats.items()}, uses, {n: str(getattr(c, "model", "") or "") for n, c in chats.items()}


OUT, ERR = Console(highlight=False), Console(stderr=True, highlight=False)   # colour only on a terminal, none under NO_COLOR
LOOKS = {False: ("#e0a84a", (242, 193, 78), (217, 98, 43)),       # the accent; the ape, head to foot
         True: ("#d0342c", (214, 58, 44), (96, 14, 18))}           # evolve mode: blood red going dark
ACCENT, TOP, BOTTOM = LOOKS[False]


def evolving() -> bool:
    return os.environ.get("CAESAR_EVOLVE") == "1"


def look() -> None:
    """Dress the terminal for the mode it is in."""
    global ACCENT, TOP, BOTTOM
    ACCENT, TOP, BOTTOM = LOOKS[evolving()]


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


SHOWN = {"shell": "command", "read": "path", "write": "path", "run": "procedure", "search": "query", "resume": "run_id", "publish": "path",
         "fetch": "url", "web_search": "query"}


PHASE = {"text": ""}                 # what the turn is in the middle of, for the spinner: building, publishing
BUILDERS = ("build_procedure", "make_procedure", "edit_procedure")


def phase(text: str, detail: str = "") -> None:
    """Say once that the turn has gone into building (or publishing), and keep it in the spinner."""
    if PHASE["text"] != text:
        PHASE["text"] = text
        say(ERR, ("  * ", f"bold {ACCENT}"), (text, "bold"), (("  " + show.one_line(detail, 90)) if detail else "", "dim"))
        if PHASE.get("console") and not PHASE.get("linked"):      # once a turn: where to watch it being built
            PHASE["linked"] = True
            say(ERR, ("    watch it step by step: ", "dim"), (PHASE["console"], "cyan"))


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
        if ".bg" in str(asked.get("session")):          # a background agent has nobody to ask, whatever --yes says
            say(ERR, ("  ! ", "yellow"), (str(verb), f"bold {ACCENT}"), " " + show.one_line(what, 100), ("  not allowed in the background", "yellow"))
            return False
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
    began, PHASE["text"], PHASE["linked"] = time.monotonic(), "", False
    for job in [j for j in caesar.background if j["report"] is not None and not j.get("told")]:    # what finished in the background goes in with this message
        job["told"] = True
        text = f"[The background agent {job['session']}, asked to: {show.one_line(job['task'], 200)}\nreported: {job['report']}]\n\n{text}"
        if not quiet:
            say(ERR, ("  + ", "green"), ("background ", "green"), (job["session"], "dim"), " is in; caesar has its report with this message")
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
    spent = "; ".join(f"{name} {chat.calls} calls, {chat.prompt} + {chat.completion} tokens" + (f" ({100 * chat.cached // max(1, chat.prompt)}% of input cached)" if chat.cached else "")
                      for name, chat in caesar.models.items() if chat.calls)
    say(ERR, (f"[{time.monotonic() - began:.0f}s; session {session}; {spent or 'no model calls'}; {caesar.started} sub-agents; /history or caesar --history {session}{'; console ' + console_url if console_url else ''}]", "dim"))
    return 0 if isinstance(result, Done) else 1


COMMANDS = ("/backup", "/forget", "/memory", "/remember", "/bg", "/help", "/models", "/session", "/history", "/profile", "/setup", "/console", "/evolve", "/dawn", "/init", "/exit", "/quit")


def line_reader():
    """What reads one line at the prompt. At a terminal: the prompt in the mode's colour, a
    /command coloured as it is typed (red when there is no such command) and completed with Tab,
    and up and down for earlier lines, kept between sessions beside the configuration. Piped, it
    is plain `input`."""
    words = lambda: "caesar/evolve> " if evolving() else "caesar> "       # the mode shows before the `>`
    if not (sys.stdin.isatty() and OUT.is_terminal):
        return lambda: input(words())
    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import Completer, Completion
    from prompt_toolkit.history import FileHistory
    from prompt_toolkit.lexers import Lexer
    from prompt_toolkit.output import ColorDepth
    from prompt_toolkit.patch_stdout import patch_stdout
    from prompt_toolkit.styles import Style

    class Slash(Lexer):
        def lex_document(self, document):
            def line(number):
                text = document.lines[number]
                if number or not text.startswith("/"):
                    return [("", text)]
                name, gap, rest = text.partition(" ")
                return [("class:command" if name in COMMANDS else "class:unknown", name), ("class:argument", gap + rest)]
            return line

    class Commands(Completer):
        def get_completions(self, document, event):
            typed = document.text_before_cursor
            if typed.startswith("/") and " " not in typed:
                for name in COMMANDS:
                    if name.startswith(typed):
                        yield Completion(name, start_position=-len(typed))

    kept = config_path().parent / "prompts"
    kept.parent.mkdir(parents=True, exist_ok=True)
    old = kept.parent / "history"                        # what the earlier line editor kept: carry it over once
    if not kept.exists() and old.is_file():
        lines = [line.replace("\\040", " ") for line in old.read_text(errors="replace").splitlines() if line and not line.startswith("_HiStOrY")]
        kept.write_text("".join(f"\n# carried over\n+{line}\n" for line in lines), encoding="utf-8")
    from prompt_toolkit.key_binding import KeyBindings
    keys = KeyBindings()

    @keys.add("enter")
    def _enter(event):
        """A backslash before Enter starts a new line; plain Enter sends."""
        buffer = event.current_buffer
        if buffer.document.text_before_cursor.endswith("\\"):
            buffer.delete_before_cursor(1)
            buffer.insert_text("\n")
        else:
            buffer.validate_and_handle()

    @keys.add("escape", "enter")
    def _newline(event):
        event.current_buffer.insert_text("\n")

    session = PromptSession(history=FileHistory(str(kept)), lexer=Slash(), completer=Commands(), complete_while_typing=True, key_bindings=keys,
                            color_depth=ColorDepth.DEPTH_1_BIT if OUT.no_color else None)

    def read() -> str:
        style = Style.from_dict({"prompt": f"bold {ACCENT}", "command": f"bold {ACCENT}", "unknown": "bold #d0342c underline",
                                 "argument": "#8a8a8a", "bottom-toolbar": "noreverse #8a8a8a"})
        with patch_stdout(raw=True):                     # a background agent's lines land above the prompt, not in it
            return session.prompt([("class:prompt", words())], style=style)

    return read


HELP = """\
/help     this list
/models   the configured models and the decision model
/session  this session's name, and how to come back to it
/history  what this session did: every verb and what came of it, sub-agents included
          `/history all` lists the sessions; `/history SESSION` shows another one
/profile  the profile you are on, and the others
/setup    the walk-through again: models, memory, a new profile
/bg       what caesar is doing in the background, and what has come back
/backup   copy this profile's procedures and runs out to plain files (`/backup DIR` says where)
/remember keep a rule or preference for every later task (`/remember I work at Neo4j; keep replies short`)
/memory   list what is kept, with the number each has
/forget   drop one kept item by its number (`/forget 3`)
/console  open the console in the browser: every run on this profile, step by step (or ask caesar to; outside: caesar --console)
/evolve   turn evolve mode on or off: on, caesar may change and republish its own procedure, asking each time
/dawn     build procedures from your past work (Claude or Codex sessions, a folder), unattended; again later, it goes on from there
/init     write a commented configuration file to edit by hand, if there is none
/exit     leave (also /quit, or Ctrl-D); Ctrl-C drops the line being typed, or stops a task
Any other line is a task, or the reply to what caesar last asked.
Before it changes anything, runs unreviewed code or reads a file of secrets, caesar asks: y, n, or a for all.
Models are in ~/.config/caesar/config.toml (/setup writes it); profiles in profiles.toml beside it.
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


MASCOT_EVOLVE = r'''
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⡀⣠⣤⣤⣄⣀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣰⣿⣿⣿⣿⣿⣿⣿⣯⣄⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⣴⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣦⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⡴⠋⣽⠀⠀⢀⣤
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⣾⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡿⠿⠶⣤⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢸⡃⠀⢧⣀⣀⡼⠙⡇
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣸⣿⣿⣿⣿⣿⡟⠉⠀⣀⠀⠉⠉⠁⠀⠀⠀⣈⣷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠘⢧⡀⠀⠈⠉⠀⣰⠇
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⠁⠀⠀⠀⣉⣑⠒⠀⠒⣊⣉⠀⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢸⡇⠀⠀⡶⠛⠁
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣰⠏⣠⣈⠹⣿⣿⣆⠀⠀⠀⠉⠉⠀⠀⠀⠉⠉⠐⣿⣆⠀⠀⠀⠀⠀⠀⠀⠀⠀⣼⠁⠀⢸⡇
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢿⡀⠰⣿⣾⣿⣿⣿⠀⠀⠀⠀⠀⠉⠀⠉⠀⠀⠀⠘⢻⣦⠀⠀⠀⠀⠀⠀⣠⠞⠛⠛⠳⢾⣅
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠈⢳⣤⣨⣿⣿⣿⣿⣿⡟⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣻⣇⠀⠀⠀⠀⠀⣻⠶⠶⢦⣄⠀⠈⠻⣆
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣼⣿⣿⣿⣿⣿⣿⣿⡇⠀⠒⠉⠉⠉⠉⠉⠉⠒⠀⠀⢸⣿⠀⠀⠀⠀⢸⣧⣄⣀⡀⠀⠀⠀⠀⣿⡆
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
    rows = (MASCOT_EVOLVE if evolving() else MASCOT).strip("\n").splitlines()
    width = max(map(len, rows)) + 4
    labels = ({11: ("CAESAR IS EVOLVING", f"bold {ACCENT}"), 12: ("it may rewrite itself. it asks first.", "dim"), 13: ("/evolve again to stand down", "dim")}
              if evolving() else {11: ("caesar", "bold"), 12: ("a task, or /help", "dim")})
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


def ask_terminal(prompt: str, secret: bool = False) -> str:
    typed = getpass.getpass(prompt) if secret else input(prompt)
    if not secret:
        forget_last_line(typed.strip())
    return typed


def tell(text: str, style: str = "") -> None:
    say(ERR, (text, style.replace("accent", ACCENT)))


def run_setup() -> profiles.Profile | None:
    """The walk-through at the terminal; None when the person left it."""
    try:
        return setup.walk(ask_terminal, tell, PROCEDURE)
    except (EOFError, KeyboardInterrupt):
        say(ERR, ("\nleft the walk-through; `caesar --setup` comes back to it", "dim"))
        return None


def show_profiles(current: profiles.Profile | None) -> None:
    known, default = profiles.read()
    if current and current.name not in known:
        known = {current.name: current, **known}
    for p in known.values():
        say(OUT, ("> " if current and p.name == current.name else "  ", f"bold {ACCENT}"), (p.name, f"bold {ACCENT}"),
            (" (default)" if p.name == default else "", "dim"), (f"  {p.memory}  {p.server}", "cyan"))
        if p.about:
            OUT.print(Padding(Text(p.about, style="dim"), (0, 0, 0, 4)))    # on its own lines, wrapped and indented, never cut
    if not known:
        say(OUT, "caesar: no profiles yet; /setup makes one")
    say(OUT, ("run on another: caesar --profile NAME    make one: /setup", "dim"))


def show_backup(profile: profiles.Profile, where: str = "") -> int:
    """Copy the profile's procedures and runs out to plain files, and say where."""
    try:
        folder, written, runs = profiles.backup(profile, Path(where).expanduser() if where else None)
    except (profiles.ProfileError, OSError) as exc:
        problem(str(exc), OUT)
        return 1
    say(OUT, f"caesar: {len(written)} procedure(s) and ", "the runs" if runs else ("NOT the runs (the export failed)", "bold red"), " of profile ",
        (profile.name, f"bold {ACCENT}"), " copied to ", (str(folder), "cyan"))
    say(OUT, (f"  put the procedures back on a profile with: caesar --restore {folder}", "dim"))
    return 0


def show_console(profile: profiles.Profile) -> int:
    """Open the console on the profile's server in the browser, starting one when none is up."""
    try:
        url = profiles.open_console(profile, lambda t: say(ERR, (t, "dim")))
    except profiles.ProfileError as exc:
        problem(str(exc), OUT)
        return 1
    say(OUT, "console: ", (url, "cyan"), ("   every run on profile " + profile.name + ", step by step", "dim"))
    if os.environ.get("CAESAR_BROWSER") != "0":
        webbrowser.open(url)
    return 0


DAWN = {}                            # `run`: what /dawn calls, set by `main` once the models are built


def run_dawn(profile: profiles.Profile, chats, uses, first: str, quiet: bool = False, source: str = "", effort: str = "") -> int:
    """Ask what to read and for how long (unless told), then let caesar work alone: digests
    written by `dawn.prepare`, the shell verb off, `dawn.Approver` in the person's place."""
    asked, home = not source or not effort, os.environ.get("AIP_SERVER")
    if asked and sys.stdin.isatty() and not getattr(profile, "dawn", False):
        say(ERR, ("\nDawn", f"bold {ACCENT}"), ("  where should the procedures it builds go?", "dim"))
        if setup.pick(ask_terminal, tell, [(f"This profile ({profile.name})", "they join its catalog; its history stays"),
                                           ("A new profile", "its own memory; dawn names it. This one is left as it is.")], 0) == 1:
            try:
                kind, given = setup.choose_memory(ask_terminal, tell)
                profile = profiles.create("dawn-" + secrets.token_hex(2), "", kind, given, lambda t: say(ERR, ("  " + t, "dim")))
                profiles.publish_caesar(profile, PROCEDURE)
            except profiles.ProfileError as exc:
                problem(str(exc), OUT)
                return 1
            os.environ["AIP_SERVER"] = profile.server    # for this dawn; put back after
    say(ERR, ("dawn: ", f"bold {ACCENT}"), "on profile ", (profile.name, f"bold {ACCENT}"), (f"   {profile.memory}  {profile.server}", "dim"))
    if not source:
        say(ERR, ("\nDawn", f"bold {ACCENT}"), ("  caesar reads what you have done and builds procedures from it. Nobody has to watch.", "dim"))
        say(ERR, ("  No model sees a transcript: only short outlines with keys, addresses, emails and paths taken out,", "dim"))
        say(ERR, ("  and never a tool's output or a file's contents. What should it read?", "dim"))
        options = ([(title, str(root) + ("" if root.is_dir() else "  (not found here)")) for title, root in dawn.SOURCES.values()]
                   + [("Your past runs with caesar", f"what you asked caesar on profile {profile.name}, and what it did"), ("A file or folder", "you give the path")])
        names = list(dawn.SOURCES) + [dawn.OWN]
        chosen = setup.pick(ask_terminal, tell, options, 0)
        source = names[chosen] if chosen < len(names) else ask_terminal("  path: ").strip()
    if not effort:
        say(ERR, ("  How long may it take?", "dim"))
        efforts = list(dawn.EFFORTS)
        effort = efforts[setup.pick(ask_terminal, tell, [(t, f"about {m} minutes; reads up to {n} sessions, builds at most {k} procedures") for t, m, n, k, _ in dawn.EFFORTS.values()], 1)]
    before = dawn.record(profile)
    since = max((run["until"] for run in before if run["source"] == source), default=0.0)
    work, count, newest = dawn.prepare(profile, source, effort, since)
    sheets = len(list((work / "digests").glob("*.md")))
    if not count:
        say(OUT, "dawn: nothing new to read there" + (" since the last dawn" if since else ""))
        return 0
    earlier = sorted({name for run in before for name in run.get("built", [])})
    minutes, agents = dawn.EFFORTS[effort][1], dawn.EFFORTS[effort][4]
    until = time.monotonic() + minutes * 60 * 1.25
    approver = dawn.Approver(work, tell)
    timed = {name: Counted(dawn.Timed(chat.chat, until)) for name, chat in chats.items()}
    if not quiet:
        for name, chat in timed.items():
            chat.name, chat.on_reply = name, activity
    session = "dawn-" + work.name
    say(ERR, ("dawn: ", f"bold {ACCENT}"), f"{count} sessions outlined in {work / 'digests'}; working alone for up to {minutes} minutes", (f"   session {session}", "dim"))
    try:                                                 # somewhere to watch the procedures being built
        PHASE["console"] = profiles.open_console(profile, lambda t: say(ERR, (t, "dim")))
        say(ERR, ("dawn: ", f"bold {ACCENT}"), "watch every run as it happens: ", (PHASE["console"], "cyan"))
        if asked and sys.stdin.isatty() and not ask_terminal("  open it in the browser now? [Y/n]: ").strip().lower().startswith("n"):
            webbrowser.open(PHASE["console"])
    except profiles.ProfileError as exc:
        say(ERR, (f"dawn: no console to watch in ({exc}); /history shows it afterwards", "dim"))
    shell, here = os.environ.get("CAESAR_SHELL"), Path.cwd()
    os.environ["CAESAR_SHELL"] = "0"
    try:
        os.chdir(work)                                   # the status lines read paths against the working directory
        caesar = Caesar(timed, Limits(2, 4, agents), workdir=str(work), on_event=None if quiet else progress, uses=uses, approve=approver)
        code = turn(caesar, first, dawn.brief(source, effort, count, sheets, earlier), session, quiet)
    finally:
        os.chdir(here)
        os.environ.pop("CAESAR_SHELL") if shell is None else os.environ.__setitem__("CAESAR_SHELL", shell)
    switched = home is not None and os.environ.get("AIP_SERVER") != home
    note = next((((Client().run_record(row.run_id).result or {}).get("note") or "") for row in Client().runs(name=AGENT, session=session)), "")
    dawn.record(profile, {"when": time.strftime("%Y-%m-%dT%H:%M:%S"), "source": source, "effort": effort, "until": newest, "sessions": count,
                          "built": approver.published, "session": session})
    name, about = dawn.named(note)
    if name and profile.name.startswith("dawn-"):
        profiles.rename(profile, name, about)
        say(OUT, "dawn named the new profile ", (profile.name, f"bold {ACCENT}"), (f"  {about}", "dim"))
    elif name and name != profile.name and profile.name in profiles.read()[0]:    # a profile the person named: theirs to change
        say(OUT, "from what it read, dawn would call this profile ", (name, f"bold {ACCENT}"), (f"  {about}", "dim"))
        if asked and sys.stdin.isatty() and ask_terminal(f"  rename {profile.name} to {name} and use that line? [y/N]: ").strip().lower().startswith("y"):
            profiles.rename(profile, name, about)
            say(OUT, "this profile is now ", (profile.name, f"bold {ACCENT}"))
        else:
            if about and not profile.about:
                profiles.rename(profile, profile.name, about)
            say(OUT, ("  keep the name and take it later with: ", "dim"), (f"caesar --rename {name}", f"bold {ACCENT}"))
    say(OUT, (f"dawn published {len(approver.published)} procedure(s) to profile {profile.name}: " + (", ".join(approver.published) or "none"), "bold"),
        ("   their folders: " + str(work), "dim"))
    if switched:
        os.environ["AIP_SERVER"] = home
        say(OUT, ("you are still on the profile you started on. Run on the new one: ", "dim"), (f"caesar --profile {profile.name}", f"bold {ACCENT}"),
            ("   make it the default: ", "dim"), (f"caesar --default {profile.name}", f"bold {ACCENT}"))
    return code


def command(text: str, models, session: str = "", console_url: str | None = None, profile: profiles.Profile | None = None) -> bool:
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
    elif name == "/evolve":
        os.environ["CAESAR_EVOLVE"] = "0" if evolving() else "1"
        look()
        if evolving():
            greet()
        else:
            say(OUT, "evolve mode is ", ("off", "bold"), (": caesar's own procedure is closed to it again", "dim"))
    elif name == "/bg":
        jobs = DAWN.get("background", lambda: [])()
        for job in jobs:
            say(OUT, (job["session"], f"bold {ACCENT}"), ("  done" if job["report"] is not None else "  working", "green" if job["report"] is not None else "yellow"),
                "  " + show.one_line(job["task"], 90))
            if job["report"] is not None:
                say(OUT, ("    " + show.one_line(job["report"], 600), "dim"))
        if not jobs:
            say(OUT, "caesar: nothing has been started in the background; ask caesar to do something while you talk")
    elif name == "/profile":
        show_profiles(profile)
    elif name == "/setup":
        made = run_setup()
        if made:
            say(OUT, "start caesar again to run on ", (made.name, f"bold {ACCENT}"))
    elif name == "/backup":
        if profile is None or profile.name not in profiles.read()[0] and not profile.server:
            problem("there is no profile to back up; /setup makes one", OUT)
        else:
            show_backup(profile, text.partition(" ")[2].strip())
    elif name == "/remember":
        what = text.partition(" ")[2].strip()
        if what:
            say(OUT, "kept as ", (f"#{memory.add(what)}", f"bold {ACCENT}"), (f"  in {memory.path()}", "dim"))
        else:
            problem("/remember needs the rule or preference to keep", OUT)
    elif name == "/memory":
        rows = memory.everything()
        for key, what in rows:
            say(OUT, (f"#{key}", f"bold {ACCENT}"), "  " + what)
        if not rows:
            say(OUT, "caesar: nothing is kept yet; /remember adds a rule or preference")
    elif name == "/forget":
        number = text.partition(" ")[2].strip().lstrip("#")
        if number.isdigit() and memory.forget(int(number)):
            say(OUT, "dropped ", (f"#{number}", f"bold {ACCENT}"))
        else:
            problem("/forget needs the number of a kept item; /memory lists them", OUT)
    elif name == "/console":
        if profile is None:
            problem("there is no profile to open a console on; /setup makes one", OUT)
        else:
            show_console(profile)
    elif name == "/dawn":
        if profile is None or DAWN.get("run") is None:
            problem("dawn needs a profile; /setup makes one", OUT)
        else:
            DAWN["run"](profile)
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
    parser.add_argument("--profile", metavar="NAME", help="the profile to run on (default: the default profile, or CAESAR_PROFILE)")
    parser.add_argument("--console", action="store_true", help="open the aip console on the profile in the browser: every run, step by step; and stop")
    parser.add_argument("--dawn", nargs="*", metavar="SOURCE EFFORT", help="build procedures from past work, unattended: SOURCE is claude, codex, caesar (this profile's own past runs) or a path; "
                        "EFFORT is taste, lunch, afternoon or overnight. With neither, it asks")
    parser.add_argument("--backup", nargs="?", const="", metavar="DIR", help="copy the profile's procedures and runs out to plain files, and stop")
    parser.add_argument("--restore", metavar="DIR", help="publish a backup's procedures to the profile, and stop")
    parser.add_argument("--default", metavar="NAME", help="make this profile the default, and stop")
    parser.add_argument("--rename", metavar="NEW", help="give the profile in use (or --profile NAME) another name, and stop")
    parser.add_argument("--profiles", action="store_true", help="list the profiles, and stop")
    parser.add_argument("--setup", action="store_true", help="the walk-through: models, memory, a new profile")
    parser.add_argument("--stop", action="store_true", help="stop the server (and container) caesar started for the profile, and stop")
    parser.add_argument("--init", action="store_true", help="write a commented configuration file to edit by hand, if there is none, and stop")
    parser.add_argument("--yes", action="store_true", help="carry out every action without asking; by default a command that does more than read, a file of secrets, unreviewed code and a publish are asked about first")
    parser.add_argument("--evolve", action="store_true", help="let caesar change its own procedure and publish it as a new revision; it asks before each change, and its tests must pass first")
    parser.add_argument("--no-sandbox", action="store_true", help="run commands and procedure scripts with your full access; by default (macOS) they write only under the "
                        "working directory and temporary folders, and cannot read key stores or caesar's configuration")
    parser.add_argument("--no-shell", action="store_true", help="refuse the shell verb; the agent keeps the catalog, read and write")
    parser.add_argument("--workdir", help="where commands run and files are read and written (default the current directory)")
    parser.add_argument("-q", "--quiet", action="store_true", help="no progress lines")
    args = parser.parse_args(argv)
    if args.init:
        write_config()
        return 0
    os.environ["CAESAR_SELF"] = str(PROCEDURE)           # the procedure's scripts read these
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")   # `caesar` itself, for a shell verb
    os.environ["CAESAR_EVOLVE"] = "1" if args.evolve else "0"
    look()
    if args.no_shell:
        os.environ["CAESAR_SHELL"] = "0"                 # the procedure's scripts read it
    sandboxed = False if args.no_sandbox or os.environ.get("CAESAR_SANDBOX") == "0" else sandbox.install()
    interactive = sys.stdin.isatty() and ERR.is_terminal
    greeted = False
    try:
        config = load()
        if args.default:
            known, _ = profiles.read()
            if args.default not in known:
                problem(f"there is no profile {args.default}; there are: {', '.join(known) or 'none'}")
                return 1
            profiles.write(known, args.default)
            say(OUT, "caesar: the default profile is now ", (args.default, f"bold {ACCENT}"))
            return 0
        profile = profiles.choose(args.profile, config.server, config.console)
        if args.profiles:
            show_profiles(profile)
            return 0
        if args.stop:
            stopped = profiles.stop(profile) if profile and profile.managed else []
            say(OUT, "caesar: stopped " + ", ".join(stopped) if stopped else "caesar: nothing of caesar's was running for this profile")
            return 0
        if args.rename:
            if profile is None or profile.name not in profiles.read()[0] or not setup.NAME.match(args.rename) or args.rename in profiles.read()[0]:
                problem("--rename needs a profile of caesar's and a new name of lower-case letters, digits and dashes that is not taken")
                return 1
            was = profile.name
            profiles.rename(profile, args.rename)
            say(OUT, f"caesar: profile {was} is now ", (profile.name, f"bold {ACCENT}"))
            return 0
        if args.console and profile is None:
            problem("there is no profile to open a console on; `caesar --setup` makes one")
            return 1
        if args.setup or (profile is None and not args.task and interactive and not args.history and not args.models):
            if not interactive:
                problem("the walk-through needs a terminal")
                return 1
            greet()
            greeted = True
            profile = run_setup() or profile
            if args.setup and not args.task and not getattr(profile, "dawn", False):
                return 0
            config = load()
        if profile is not None:
            os.environ["CAESAR_PROFILE"] = profile.name      # a `caesar` the agent starts is on the same one
            profiles.ensure(profile, lambda t: say(ERR, (t, "dim")))
            if args.console:
                return show_console(profile)
            if args.backup is not None:
                return show_backup(profile, args.backup)
            if args.restore:
                for line in profiles.restore(profile, Path(args.restore).expanduser()):
                    say(OUT, "  " + line)
                say(OUT, ("  runs are not put back; runs.rl in the backup stays a file to read", "dim"))
                return 0
            if args.profile or not os.environ.get("AIP_SERVER"):
                os.environ["AIP_SERVER"] = profile.server    # aip, and the scripts a run starts, record here
            config.console = profile.console or None
        export_decision(config)
        if args.history:
            show_history(args.history, config.console)
            return 0
        chats, uses, ids = models_of(config, args.model)
    except (AipError, ConfigError, profiles.ProfileError) as exc:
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
    PHASE["console"] = config.console or ""
    DAWN["background"] = lambda: caesar.background
    DAWN["run"] = lambda p, source="", effort="": run_dawn(p, chats, uses, first, args.quiet, source, effort)
    if profile is not None and (args.dawn is not None or getattr(profile, "dawn", False)):
        given = (args.dawn or []) + ["", ""]
        if given[1] and given[1] not in dawn.EFFORTS:
            problem(f"the effort is one of: {', '.join(dawn.EFFORTS)}")
            return 1
        code = DAWN["run"](profile, given[0], given[1])
        if args.dawn is not None:
            return code
    session = args.session or new_session()
    if args.task:
        return turn(caesar, first, " ".join(args.task), session, args.quiet, config.console)
    if not args.quiet:
        if not greeted:
            greet()
        say(ERR, ("profile ", "dim"), (profile.name if profile else "none", ACCENT), ("   session ", "dim"), (session, ACCENT),
            ("  (carried on)" if args.session else "  (new)", "dim"), ("   sandbox ", "dim"),
            ("on", "green") if sandboxed else ("OFF", "bold red"), ("   /console shows every run", "dim"))
    read = line_reader()
    while True:                                          # a prompt loop: one session, each line a task, a reply or a /command
        try:
            text = read().strip()
        except KeyboardInterrupt:                        # Ctrl-C drops the line being typed; Ctrl-D leaves
            continue
        except EOFError:
            print()
            return 0
        if text.startswith("/"):
            if not command(text, lambda: show_models(chats, uses, ids, first, config), session, config.console, profile):
                return 0
        elif text in ("exit", "quit"):
            say(OUT, "caesar: ", (f"/{text}", f"bold {ACCENT}"), " leaves")
        elif text:
            turn(caesar, first, text, session, args.quiet, config.console)


if __name__ == "__main__":
    sys.exit(main())
