"""The harness with a scripted stand-in for the model: no key, no network. Each test runs the real
`caesar` procedure through aip, scripts included, in a temporary home with no server."""

from __future__ import annotations

import inspect
import json
import os
import sys
import threading
from pathlib import Path

import pytest
from aip import Client, Done
from aip.chat import Completion

from caesar import PROCEDURE, Caesar, Limits
from caesar.agent import Caesar as Harness


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("AIP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AIP_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setenv("AIP_SERVER", "none")
    for name in ("AIP_AGENT", "AIP_SESSION", "CAESAR_SHELL", "CAESAR_SELF", "CAESAR_EVOLVE"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")


def section(message: str, heading: str) -> str:
    """The text under one `## heading` of the plan prompt."""
    return message.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0].strip()


class Model:
    """Answers `plan` from a script: `moves(task, trail, outcome)` gives the next answer. It
    keeps every task it was asked about, so a test can see which agents ran."""

    def __init__(self, moves):
        self.moves, self.tasks, self.lock = moves, [], threading.Lock()

    def __call__(self, messages):
        text = messages[-1]["content"] if len(messages) == 2 else messages[1]["content"]
        task, trail, outcome = section(text, "The task"), section(text, "Earlier verbs"), section(text, "The last outcome")
        with self.lock:
            if task not in self.tasks:
                self.tasks.append(task)
        answer = {"verb": "finish", "args": {}, "subtasks": [], "note": "", "done": False, **self.moves(task, trail, outcome)}
        answer["done"] = answer["verb"] == "finish"
        return Completion({"role": "assistant", "content": json.dumps(answer)}, "stop", 10, 5, {"model": "scripted"})


def finish(note: str) -> dict:
    return {"verb": "finish", "note": note}


def test_the_shell_verb():
    def moves(task, trail, outcome):
        if not outcome:
            return {"verb": "shell", "args": {"command": "echo hello from the shell"}}
        return finish("said: " + json.loads(outcome)["stdout"].strip())

    result = Caesar(Model(moves), Limits(depth=0)).ask("say hello", "s1")
    assert isinstance(result, Done) and result.result["note"] == "said: hello from the shell"


def test_earlier_verbs_are_recalled_from_the_run_record():
    seen = []

    def moves(task, trail, outcome):
        seen.append(trail)
        if len(seen) <= 3:
            return {"verb": "shell", "args": {"command": f"echo turn {len(seen)}"}}
        return finish("done")

    Caesar(Model(moves), Limits(depth=0)).ask("three commands", "s1")
    assert seen[0] == "" and seen[1] == ""                # the last verb is the outcome, not yet the record
    assert "echo turn 1" in seen[2] and "turn 1\\n" in seen[2] and "echo turn 2" not in seen[2]
    assert seen[3].index("echo turn 1") < seen[3].index("echo turn 2")


def test_write_then_read_stays_under_the_working_directory(tmp_path):
    def moves(task, trail, outcome):
        if not outcome:
            return {"verb": "write", "args": {"path": "notes/a.txt", "text": "one"}}
        if '"written"' in outcome:
            return {"verb": "read", "args": {"path": "../../outside.txt"}}
        return finish(json.loads(outcome)["status"])

    result = Caesar(Model(moves), Limits(depth=0)).ask("write and read", "s1")
    assert (tmp_path / "work" / "notes" / "a.txt").read_text() == "one"
    assert result.result["note"] == "refused"


def test_no_shell(monkeypatch):
    monkeypatch.setenv("CAESAR_SHELL", "0")

    def moves(task, trail, outcome):
        if not outcome:
            return {"verb": "shell", "args": {"command": "echo no"}}
        return finish(json.loads(outcome)["status"])

    assert Caesar(Model(moves), Limits(depth=0)).ask("try the shell", "s1").result["note"] == "refused"


def delegating(parts):
    """A first agent that delegates `parts` and finishes with the reports; sub-agents that answer `did <part>`."""
    def moves(task, trail, outcome):
        if task == "the whole job":
            if not outcome:
                return {"verb": "delegate", "subtasks": parts}
            reports = json.loads(outcome)["reports"]
            return finish(" | ".join(r["report"] for r in reports))
        return finish("did " + task.rsplit(": ", 1)[1])
    return moves


def test_sub_agents_answer_a_delegate():
    model, events = Model(delegating(["part a", "part b"])), []
    caesar = Caesar(model, Limits(depth=1, fanout=4), on_event=events.append)
    result = caesar.ask("the whole job", "s1")
    assert result.result["note"] == "did part a | did part b"
    assert caesar.started == 2 and len(model.tasks) == 3
    assert sorted(e["session"] for e in events if e["event"] == "agent") == ["s1", "s1.1", "s1.2"]
    runs = Client().runs(session="s1.1")                                    # each sub-agent's run is its own session's
    assert [r.name for r in runs] == ["caesar"]


def test_fanout_limit():
    caesar = Caesar(Model(delegating(["a", "b", "c"])), Limits(depth=1, fanout=2))
    notes = caesar.ask("the whole job", "s1").result["note"].split(" | ")
    assert notes[:2] == ["did a", "did b"] and notes[2].startswith("not run: one delegate carries at most 2")
    assert caesar.started == 2


def test_depth_limit():
    def moves(task, trail, outcome):                                        # every agent delegates once, however deep
        if not outcome:
            return {"verb": "delegate", "subtasks": ["go deeper"]}
        return finish(json.loads(outcome)["reports"][0]["report"])

    caesar = Caesar(Model(moves), Limits(depth=2, fanout=4))
    note = caesar.ask("the whole job", "s1").result["note"]
    assert note.startswith("not run: the depth limit is 2") and caesar.started == 2


def test_agents_limit():
    caesar = Caesar(Model(delegating(["a", "b", "c"])), Limits(depth=1, fanout=4, agents=1))
    notes = caesar.ask("the whole job", "s1").result["note"].split(" | ")
    assert sum(n.startswith("did ") for n in notes) == 1 and sum("the most allowed" in n for n in notes) == 2


def test_a_failing_sub_agent_reports_and_the_parent_goes_on():
    def moves(task, trail, outcome):
        if task != "the whole job":
            raise RuntimeError("the model is down")
        return delegating(["a"])(task, trail, outcome)

    note = Caesar(Model(moves), Limits(depth=1)).ask("the whole job", "s1").result["note"]
    assert note == "failed: the model is down"


def test_a_sub_task_runs_on_the_model_it_names():
    def first(task, trail, outcome):
        if not outcome:
            return {"verb": "delegate", "subtasks": [{"task": "build it", "model": "builder"}, {"task": "look it up", "model": ""},
                                                     {"task": "guess", "model": "nobody"}]}
        return finish(" | ".join(r["report"] for r in json.loads(outcome)["reports"]))

    general = Model(lambda task, trail, outcome: first(task, trail, outcome) if task == "the whole job" else finish("general did " + task))
    builder = Model(lambda task, trail, outcome: finish("builder did " + task))
    caesar = Caesar({"general": general, "builder": builder}, Limits(depth=1), uses={"builder": "Building procedures."})
    notes = caesar.ask("the whole job", "s1").result["note"].split(" | ")
    assert notes[0] == "builder did build it" and notes[1] == "general did look it up"
    assert notes[2].startswith("not run: there is no model named 'nobody'") and caesar.started == 2
    assert builder.tasks == ["build it"]


def test_the_agent_is_shown_the_models():
    shown = []

    def moves(task, trail, outcome):
        return finish("ok")

    class Seeing(Model):
        def __call__(self, messages):
            shown.append(section(messages[1]["content"], "The models"))
            return super().__call__(messages)

    Caesar({"general": Seeing(moves), "local": Seeing(moves)}, Limits(depth=0), uses={"local": "Simple sub-tasks."}).ask("t", "s1")
    assert "- general: no description (yours)" in shown[0] and "- local: Simple sub-tasks." in shown[0]


def test_the_configuration_file(tmp_path, monkeypatch):
    from caesar.config import ConfigError, export_decision, load

    path = tmp_path / "caesar.toml"
    path.write_text('''
[models.general]
uri = "https://example.test/v1"
name = "small"
key_env = "SOME_KEY"

[models.local]
uri = "http://localhost:11434/v1"
name = "qwen"
use = "Simple sub-tasks."

[decision]
url = "https://decide.test"
key = "d-key"
''')
    with pytest.raises(ConfigError, match="SOME_KEY"):
        load(path)
    monkeypatch.setenv("SOME_KEY", "k")
    config = load(path)
    assert config.models["general"].key == "k" and config.models["general"].use == "Everyday planning and work."
    assert config.models["local"].key is None and config.models["local"].model == "qwen"
    monkeypatch.delenv("AIP_DECISION_MODEL", raising=False)
    monkeypatch.delenv("AIP_DECISION_MODEL_KEY", raising=False)
    export_decision(config)
    settings = Client().settings
    assert settings.decision_model_url == "https://decide.test" and settings.decision_model_key == "d-key"
    assert load(tmp_path / "missing.toml").models == {}


def test_the_prompt_loop_commands(tmp_path, monkeypatch, capsys):
    from caesar import cli

    monkeypatch.setattr(cli, "models_of", lambda config, name: ({"general": Model(lambda *a: finish("ok"))}, {"general": "Everyday."}, {"general": "scripted"}))
    monkeypatch.setattr(cli, "turn", lambda *a: pytest.fail("a command went to the model"))
    monkeypatch.setenv("CAESAR_CONFIG", str(tmp_path / "c" / "config.toml"))
    lines = iter(["/help", "/models", "/nope", "exit", "/init", "/init", "/session", "/quit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(lines))
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    assert "/models   the configured models" in out and "general (the first agent): scripted  Everyday." in out
    assert "there is no command /nope" in out and "/exit leaves" in out
    assert "come back to it with: caesar --session caesar-" in out
    assert out.count("caesar: wrote") == 1 and "is already there" in out
    assert cli.load(tmp_path / "c" / "config.toml").models == {}        # the template changes nothing until edited
    assert cli.main(["--init"]) == 0


def test_the_session_so_far_stays_in_view_for_the_whole_turn():
    """A later turn is shown the earlier ones on every pass, not only until its first verb."""
    seen = []

    def moves(task, trail, outcome):
        return {"verb": "shell", "args": {"command": "echo looked"}} if not outcome else finish("did both")

    class Seeing(Model):
        def __call__(self, messages):
            seen.append(section(messages[1]["content"], "Earlier in this conversation"))
            return super().__call__(messages)

    earlier = "The person: list two fixes\nYou: 1. harden .gitignore 2. add a scanner"
    result = Caesar(Seeing(moves), Limits(depth=0)).ask("do all of those", "s1", earlier)
    assert result.result["note"] == "did both" and len(seen) == 2
    assert all("harden .gitignore" in s for s in seen)


def touching(command="touch made.txt"):
    def moves(task, trail, outcome):
        return {"verb": "shell", "args": {"command": command}} if not outcome else finish(json.loads(outcome)["status"])
    return moves


def test_a_command_that_changes_something_waits_for_the_person(tmp_path):
    asked = []
    assert Caesar(Model(touching()), Limits(depth=0)).ask("make a file", "s1").result["note"] == "refused"      # nobody to ask
    assert not (tmp_path / "work" / "made.txt").exists()
    no = Caesar(Model(touching()), Limits(depth=0), approve=lambda a: asked.append(a) or False)
    assert no.ask("make a file", "s2").result["note"] == "refused" and not (tmp_path / "work" / "made.txt").exists()
    assert asked[0]["args"] == {"command": "touch made.txt"} and "read-only" in asked[0]["reason"] and asked[0]["session"] == "s2"
    yes = Caesar(Model(touching()), Limits(depth=0), approve=lambda a: True)
    assert yes.ask("make a file", "s3").result["note"] == "ran" and (tmp_path / "work" / "made.txt").exists()
    steps = [e["step"] for e in Client().run_record(Client().runs(session="s3")[0].run_id).history]
    assert steps[steps.index("guard"):steps.index("act") + 1] == ["guard", "gate", "approve", "permit", "act"]   # the answer is in the record


def test_a_read_only_command_is_not_asked_about():
    asked = []
    caesar = Caesar(Model(touching("ls -la | head -5; git status")), Limits(depth=0), approve=lambda a: asked.append(a) or False)
    assert caesar.ask("look", "s1").result["note"] == "ran" and asked == []


def test_a_file_of_secrets_is_asked_about(tmp_path):
    (tmp_path / "work" / ".env").write_text("KEY=very-secret")

    def moves(task, trail, outcome):
        return {"verb": "read", "args": {"path": ".env"}} if not outcome else finish(outcome)

    note = Caesar(Model(moves), Limits(depth=0)).ask("read it", "s1").result["note"]
    assert "refused" in note and "very-secret" not in note


def test_the_guard_policy():
    import importlib.util

    spec = importlib.util.spec_from_file_location("guard", PROCEDURE / "scripts" / "guard.py")
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    free = ["ls -la", "cat README.md | wc -l", "git log --oneline | head -3", "find . -name '*.py'", "grep -rn TODO src && echo done",
            "git remote -v", "git branch -a", "git diff HEAD~1",
            "git status --short; ls -la src; grep -rIl -i draft src README.md 2>/dev/null | head -20", "ls nope 2>&1 | head -3", "ls > /dev/null"]
    asked = ["rm -rf build", "python x.py", "git push", "git commit -m x", "echo hi > f.txt", "cat .env", "ls $(pwd)", "find . -delete",
             "git branch -D main", "curl https://example.com", "FOO=1 ls", "cat ~/.ssh/id_rsa", "ls; rm x", "sleep 5 &", "cat ~/.config/caesar/config.toml",
             "gh repo delete x", "sed -i s/a/b/ f", "xargs rm", "env", "ls 2> errors.txt", "rm x 2>/dev/null"]
    assert [c for c in free if guard.shell_reason(c)] == []
    assert guard.shell_reason("caesar --console") == "" and guard.shell_reason("caesar --console --yes") and guard.shell_reason("caesar --evolve")
    assert [c for c in asked if not guard.shell_reason(c)] == []
    beyond = ["cat /etc/hosts", "ls ~", "grep -r key ~/dev", "cat ../other/notes.txt", "ls src/../../..", "find / -name notes", "head --lines=3 /etc/passwd"]
    within = ["cat src/../README.md", "ls ./src", "ls > /dev/null", "grep -rn 'a/b' src"]
    assert [c for c in beyond if "outside the working directory" not in guard.shell_reason(c)] == []
    assert [c for c in within if guard.shell_reason(c)] == []
    assert guard.reason_of("read", {"path": "notes/a.txt"}) == "" and guard.reason_of("read", {"path": "config/.env.local"})
    assert guard.reason_of("write", {"path": ".git/hooks/pre-commit"}) and guard.reason_of("write", {"path": "src/a.py"}) == ""
    assert guard.reason_of("run", {"procedure": "billing_support"}) == "" and guard.reason_of("run", {"procedure": "./built/x"})
    assert guard.reason_of("publish", {"path": "x"}) and guard.reason_of("search", {"query": "x"}) == ""


def test_its_own_procedure_is_changed_only_in_evolve_mode(tmp_path, monkeypatch):
    own = tmp_path / "work" / "me"
    own.mkdir()
    monkeypatch.setenv("CAESAR_SELF", str(own))
    shown, asked = [], []

    def moves(task, trail, outcome):
        return {"verb": "write", "args": {"path": "me/plan.md", "text": "new"}} if not outcome else finish(json.loads(outcome)["status"])

    class Seeing(Model):
        def __call__(self, messages):
            shown.append(section(messages[1]["content"], "The catalog"))
            return super().__call__(messages)

    allow = lambda a: asked.append(a["reason"]) or True
    assert Caesar(Seeing(moves), Limits(depth=0), approve=allow).ask("change yourself", "s1").result["note"] == "refused"
    assert not (own / "plan.md").exists() and "Evolve mode is off" in shown[0] and str(own) in shown[0]
    monkeypatch.setenv("CAESAR_EVOLVE", "1")
    assert Caesar(Seeing(moves), Limits(depth=0)).ask("change yourself", "s2").result["note"] == "refused"       # nobody said yes
    assert Caesar(Seeing(moves), Limits(depth=0), approve=allow).ask("change yourself", "s3").result["note"] == "written"
    assert (own / "plan.md").read_text() == "new" and asked[-1] == "it changes caesar's own procedure" and "Evolve mode is ON" in shown[-1]


def test_the_harness_stays_small():
    """The experiment's measure: what is left outside the procedure. Raise this only on purpose."""
    lines = [line for line in inspect.getsource(Harness).splitlines() if line.strip() and not line.strip().startswith(("#", '"""'))]
    assert len(lines) <= 66, f"the harness is {len(lines)} lines"      # 60 until background sub-agents (2026-12-08)


@pytest.mark.skipif(sys.platform != "darwin", reason="the sandbox is macOS's")
def test_what_the_procedure_runs_is_sandboxed(tmp_path, monkeypatch):
    """A command the person allowed still cannot write outside the working directory or read a
    key store; inside the working directory it works as before."""
    from caesar import sandbox

    stray = Path.home() / f".caesar-sandbox-test-{os.getpid()}"
    monkeypatch.setattr(sandbox, "UNREADABLE", [*sandbox.UNREADABLE, tmp_path / "keys"])
    (tmp_path / "keys").mkdir()
    (tmp_path / "keys" / "id").write_text("very-secret")
    command = f"echo inside > made.txt && cat made.txt; touch {stray}; cat {tmp_path / 'keys' / 'id'}"

    def moves(task, trail, outcome):
        return {"verb": "shell", "args": {"command": command}} if not outcome else finish(outcome)

    assert sandbox.install()
    try:
        note = json.loads(Caesar(Model(moves), Limits(depth=0), approve=lambda asked: True).ask("try the walls", "s1").result["note"])
    finally:
        sandbox.off()
        existed = stray.exists()
        stray.unlink(missing_ok=True)
    assert "inside" in note["stdout"] and (tmp_path / "work" / "made.txt").read_text().strip() == "inside"
    assert not existed and "very-secret" not in note["stdout"] and "not permitted" in note["stderr"] and "sandbox" in note


def test_a_background_sub_task_is_not_waited_for_and_cannot_be_given_permission():
    """`"background": true` starts the agent and goes on; its report is kept for a later message."""
    import time as clock

    release = threading.Event()

    def moves(task, trail, outcome):
        if task == "the slow part":
            release.wait(10)
            return finish("slow part done")
        if not outcome:
            return {"verb": "delegate", "subtasks": [{"task": "the slow part", "model": "", "background": True}]}
        return finish(json.loads(outcome)["reports"][0]["report"])

    caesar = Caesar(Model(moves), Limits())
    note = caesar.ask("start it and carry on", "s1").result["note"]
    assert "started in the background as s1.bg1" in note and caesar.background[0]["report"] is None
    release.set()
    until = clock.monotonic() + 10
    while caesar.background[0]["report"] is None and clock.monotonic() < until:
        clock.sleep(0.05)
    assert caesar.background[0] == {"session": "s1.bg1", "task": "the slow part", "report": "slow part done"}

    from caesar.cli import Asker
    assert Asker(yes=True)({"verb": "shell", "args": {"command": "rm x"}, "session": "s1.bg1"}) is False


def test_the_web_verbs_read_only_public_pages():
    import importlib.util

    spec = importlib.util.spec_from_file_location("act", PROCEDURE / "scripts" / "act.py")
    act = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(act)
    for url in ("http://localhost:7474/", "http://127.0.0.1:8000/catalog", "file:///etc/passwd", "ftp://example.com/x", "http://192.168.1.1/"):
        assert act.fetch({"url": url})["status"] == "refused", url
    title, text = act.text_of("<html><head><title>A &amp; B</title><style>p{}</style></head><body><script>steal()</script><h1>Hi</h1><p>one<br>two</p></body></html>")
    assert title == "A & B" and "steal" not in text and text.splitlines() == ["Hi", "one", "two"]
    assert act.web_search({"query": ""})["status"] == "refused"


def test_a_pause_is_sent_once_and_in_order_of_how_long_it_stays_the_same():
    """The state a prompt already shows is not sent again, and what never changes leads."""
    from types import SimpleNamespace

    from aip.chat import message_for
    from caesar.chat import MARK, arrange

    def pause(prompt, state):
        task = SimpleNamespace(index=0, prompt=prompt, state=state, references=[], answer_with={"verb": "choice"}, labels={}, data={"passes": [{"loop": "work", "pass": 3}]})
        return SimpleNamespace(step="plan", tasks=[task], hint="answer with a verb")

    state = {"task": "count the words", "trail": "read a.md\n12 words"}
    prompt = f"# Rules\n\nSay one verb.\n\n{MARK}\n\n## The task\n\ncount the words\n\n{MARK}\n\n## Earlier verbs\n\nread a.md\n12 words\n"
    parts = arrange(message_for(None, pause(prompt, state))[1]["content"])
    assert len(parts) == 3 and MARK not in "".join(parts)
    assert "Say one verb." in parts[0] and "## Answer with" in parts[0] and "count the words" not in parts[0]
    assert "count the words" in parts[1] and "12 words" in parts[2] and "work pass 3" in parts[2]
    assert "State it reads" not in "".join(parts) and "".join(parts).count("count the words") == 1

    hidden = arrange(message_for(None, pause("# Rules\n\nSay one verb.\n", state))[1]["content"])      # the prompt shows no state: it is kept
    assert "State it reads" in hidden[-1] and "count the words" in hidden[-1] and "## Answer with" in hidden[0]


def test_plan_marks_where_its_parts_end():
    from caesar.chat import MARK

    text = (PROCEDURE / "assets" / "plan.md").read_text(encoding="utf-8")
    fixed, task, step = text.split(MARK)
    assert "{" not in fixed.replace("{}", "") and "{earlier}" in task and "{catalog}" in task and "{trail}" in step and "{outcome}" in step


def test_each_provider_is_asked_in_the_shape_it_caches():
    """Anthropic on its own API with marks, OpenRouter in the OpenAI shape with marks, any other endpoint a plain string."""
    import httpx

    from caesar.chat import MARK, STATE, Chat, cached_of

    seen = {}

    def answer(request):
        seen["path"], seen["body"] = request.url.path, json.loads(request.content)
        if request.url.path.endswith("/messages"):
            return httpx.Response(200, json={"model": "m", "stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": "hm"}, {"type": "text", "text": "{}"}],
                                             "usage": {"input_tokens": 5, "cache_read_input_tokens": 90, "cache_creation_input_tokens": 5, "output_tokens": 2}})
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 100, "completion_tokens": 2, "prompt_tokens_details": {"cached_tokens": 64}}})

    text = f"# Procedure step: plan\n\nRules.\n{MARK}\ntask: t\n{STATE}" + json.dumps({"task": "t"}, indent=1) + "\n```\n\n## Answer with\n```json\n{}\n```\n"
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": text}]
    web = httpx.Client(transport=httpx.MockTransport(answer))

    reply = Chat("https://api.anthropic.com/v1", "k", "m", session=web)(messages)
    parts = seen["body"]["messages"][0]["content"]
    assert seen["path"] == "/v1/messages" and seen["body"]["system"] == "s" and "cache_control" in parts[0] and "cache_control" not in parts[-1]
    assert (reply.content, reply.prompt_tokens, cached_of(reply)) == ("{}", 100, 90)

    Chat("https://openrouter.ai/api/v1", "k", "m", session=web)(messages)
    assert seen["path"].endswith("/chat/completions") and "cache_control" in seen["body"]["messages"][1]["content"][0]

    reply = Chat("http://localhost:11434/v1", None, "m", session=web)(messages)
    sent = seen["body"]["messages"][1]["content"]
    assert isinstance(sent, str) and sent.index("Rules.") < sent.index("task: t") and "State it reads" not in sent and cached_of(reply) == 64
