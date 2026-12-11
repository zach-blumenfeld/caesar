"""Caesar's harness: all of it. A chat model answers the pauses of the `caesar` procedure, a
pause at a step named `subagent` is answered by a fresh agent one level down, on the model the
sub-task names, within the limits, and a pause at `approve` is answered by the person. Everything else the agent is (what it plans from, what it may
do, what it remembers) is in the procedure, `procedures/caesar/`. `tests/test_agent.py` fails if
`Caesar` grows past 60 lines."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from aip import Client, Done, Paused
from aip.chat import answer_once

from caesar import memory

PROCEDURE = Path(__file__).parent / "procedures" / "caesar"
AGENT, SUBAGENT, BATCH = "caesar", "subagent", 64       # the run's agent; the step a sub-agent answers; a delegate is one pause
GENERAL = "general"                                     # the model the first agent runs on
APPROVE = "approve"                                     # the step the person answers, not a model


@dataclass
class Limits:
    """How far delegation goes: `depth` levels of sub-agent under the first agent (0: none),
    `fanout` sub-agents from one pause, `agents` sub-agents in all for one `ask`."""
    depth: int = 2
    fanout: int = 4
    agents: int = 16

    def say(self, depth: int) -> str:
        """The limits as the agent at `depth` reads them (the procedure's `limits` input)."""
        if depth >= self.depth:
            return f"You are a sub-agent at depth {depth}, the deepest allowed: delegate is refused, so do the work yourself."
        return (f"You are at depth {depth} of {self.depth}. You may delegate: at most {self.fanout} sub-tasks in one delegate, "
                f"each to a fresh agent one level down; {self.agents} sub-agents may be started in all for this task.")


class Caesar:
    def __init__(self, models, limits: Limits | None = None, client=Client, workdir=None, on_event=None, uses=None, approve=None):
        self.models = models if isinstance(models, dict) else {GENERAL: models}      # name -> chat; one chat is `general`
        self.uses = uses or {}                                                       # name -> what the model is for
        self.limits, self.client, self.workdir = limits or Limits(), client, workdir
        self.on_event = on_event or (lambda event: None)
        self.approve = approve or (lambda asked: False)  # asked: the verb, its args, the reason, the session; no one to ask is no
        self.started, self.lock = 0, threading.Lock()    # sub-agents started by the `ask` under way
        self.background: list[dict] = []                 # sub-agents not waited for: session, task, and report once done
        self.gave_up: str | None = None                  # why the first agent's run was left paused, else None

    def ask(self, text: str, session: str, earlier: str = "", model: str = GENERAL):
        """Do `text` in `session`, `earlier` being the session so far; returns the run's `Done`, or
        its `Paused` when no answer would hold."""
        self.started, self.gave_up = 0, None
        result, self.gave_up = self.agent(text, session, 0, model, earlier)
        return result

    def agent(self, text: str, session: str, depth: int, model: str, earlier: str = ""):
        """One agent: a run of the procedure, each pause answered by its model or by sub-agents."""
        client = self.client()                           # one per agent: agents run at once, and a client keeps state
        self.on_event({"event": "agent", "session": session, "depth": depth, "model": model, "task": text})
        listed = "\n".join(f"- {name}: {self.uses.get(name) or 'no description'}" + (" (yours)" if name == model else "") for name in self.models)
        inputs = {"task": text, "earlier": earlier, "memory": memory.recall(text), "outcome": "", "limits": self.limits.say(depth), "models": listed}
        r, why = client.run(PROCEDURE, inputs, agent=AGENT, session=session, batch=BATCH, workdir=self.workdir), None
        while isinstance(r, Paused) and why is None:
            if r.step == SUBAGENT or r.step.startswith(SUBAGENT + "_"):
                r = self.delegate(client, r, session, depth, model)
            elif r.step == APPROVE:
                r = client.resume(r, {"approved": bool(self.approve({**r.tasks[0].state, "session": session}))}, agent=AGENT, session=session)
            else:
                r, why = answer_once(client, self.models[model], r, AGENT, session)
        return r, why

    def delegate(self, client, paused, session: str, depth: int, model: str):
        """Answer a `subagent` pause: one fresh agent per task, at once, each within the limits."""
        def one(numbered):
            place, task = numbered
            asked = task.state.get("subtask") if isinstance(task.state.get("subtask"), dict) else {}
            text, wanted = asked.get("task") or task.prompt, asked.get("model") or model
            key, began = next(iter(task.answer_with)), time.monotonic()
            report, name = self.refusal(place, depth, wanted), f"{session}.{'bg' if asked.get('background') else ''}{place + 1}"

            def work(job=None):
                try:
                    r, why = self.agent(text, name, depth + 1, wanted)
                    said = str(r.result.get("note") or "") if isinstance(r, Done) else f"not finished: {why}"
                except Exception as exc:                 # a sub-agent that fails reports it; its parent goes on
                    said = f"failed: {exc}"
                self.on_event({"event": "report", "session": name, "depth": depth + 1, "report": said})
                return said if job is None else job.update(report=said)
            if report is None and asked.get("background"):   # started and not waited for: its report comes with a later message
                self.background.append(job := {"session": name, "task": text, "report": None})
                threading.Thread(target=work, args=(job,), daemon=True).start()
                report = f"started in the background as {name}; its report will reach you with a later message from the person"
            elif report is None:
                report = work()
            return str(task.index), {key: report}, {"seconds": round(time.monotonic() - began, 3)}
        with ThreadPoolExecutor(max_workers=max(1, self.limits.fanout)) as pool:
            done = list(pool.map(one, enumerate(paused.tasks)))
        return client.resume(paused, {i: a for i, a, _ in done}, agent=AGENT, session=session, work={i: w for i, _, w in done})

    def refusal(self, place: int, depth: int, model: str) -> str | None:
        """Why the task at `place` of a pause gets no sub-agent, or None when it gets one."""
        if model not in self.models:
            return f"not run: there is no model named {model!r}; the models are {', '.join(self.models)}"
        if depth >= self.limits.depth:
            return f"not run: the depth limit is {self.limits.depth}, and this agent is at depth {depth}; do it yourself"
        if place >= self.limits.fanout:
            return f"not run: one delegate carries at most {self.limits.fanout} sub-tasks; do it yourself or delegate it again"
        with self.lock:                                  # sub-agents of several agents are counted at once
            if self.started >= self.limits.agents:
                return f"not run: {self.limits.agents} sub-agents have been started for this task, the most allowed; do it yourself"
            self.started += 1
        return None
