"""A run of Caesar with a scripted stand-in for the model: no key, no network, the real procedure
and the real harness. It is for looking at how sub-agents are called, in the console or with
`aip runs --session <session>`; the "model" here follows a fixed script, so nothing is decided.

    AIP_SERVER=http://localhost:8010 uv run python examples/scripted.py <folder holding one.txt, two.txt, notes.md>

The first agent lists the folder, then delegates four sub-tasks with a fan-out of three: two line
counts on `general`, one on `builder` that itself delegates once (depth 2), and a fourth that is
past the fan-out and comes back not run. It finishes with the reports.
"""

from __future__ import annotations

import json
import sys
import time

from aip.chat import Completion

from caesar import Caesar, Limits

TOP = "Count the lines of one.txt and two.txt, and say what notes.md is."


def section(message: str, heading: str) -> str:
    return message.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0].strip()


def scripted(name: str):
    def moves(task: str, outcome: str) -> dict:
        last = json.loads(outcome) if outcome.startswith("{") else {}
        if task == TOP:
            if not last:
                return {"verb": "shell", "args": {"command": "ls"}}
            if last.get("verb") == "shell":
                return {"verb": "delegate", "subtasks": [
                    {"task": "Count the lines of one.txt with `wc -l` and report the number.", "model": ""},
                    {"task": "Count the lines of two.txt with `wc -l` and report the number.", "model": ""},
                    {"task": "Say what notes.md is: have a sub-agent read it, and report its one-line summary.", "model": "builder"},
                    {"task": "Count the files in this folder.", "model": ""}]}
            return {"verb": "finish", "note": " | ".join(r["report"] for r in last["reports"])}
        if "have a sub-agent read it" in task:
            if not last:
                return {"verb": "delegate", "subtasks": [{"task": "Read notes.md and report its first line.", "model": "general"}]}
            return {"verb": "finish", "note": "notes.md says: " + last["reports"][0]["report"]}
        if "Read notes.md" in task:
            if not last:
                return {"verb": "read", "args": {"path": "notes.md"}}
            return {"verb": "finish", "note": last["text"].strip().splitlines()[0]}
        if not last:
            return {"verb": "shell", "args": {"command": "wc -l " + ("one.txt" if "one.txt" in task else "two.txt")}}
        return {"verb": "finish", "note": last["stdout"].strip()}

    def chat(messages):
        text = messages[1]["content"]
        answer = {"args": {}, "subtasks": [], "note": "", **moves(section(text, "The task"), section(text, "The last outcome"))}
        answer["done"] = answer["verb"] == "finish"
        return Completion({"role": "assistant", "content": json.dumps(answer)}, "stop", 0, 0, {"model": f"scripted-{name}"}, 0.0)
    return chat


def main() -> None:
    session = f"scripted-{time.strftime('%Y%m%d-%H%M%S')}"
    caesar = Caesar({"general": scripted("general"), "builder": scripted("builder")}, Limits(depth=2, fanout=3),
                    workdir=sys.argv[1] if len(sys.argv) > 1 else None, uses={"builder": "Building and fixing procedures."},
                    on_event=lambda e: print("  " * e["depth"] + f"{e['event']} {e['session']}" + (f" on {e['model']}" if "model" in e else f": {e['report']}")))
    result = caesar.ask(TOP, session)
    print(result.result["note"])
    print(f"session {session}; {caesar.started} sub-agents")


if __name__ == "__main__":
    main()
