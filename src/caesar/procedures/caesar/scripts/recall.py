"""caesar's `recall` step: what the agent has done so far, read from the record of this run.

`plan` is one model call with no conversation behind it, so what it knows of earlier turns is
what this step hands it. Nothing is kept for that purpose: the run's history already holds every
verb `plan` said and what came of it, and this script is a view of it (`AIP_RUN_ID` names the
run). One entry per verb carried out, oldest first: the verb with its arguments, and the head of
its outcome. The view is held under `MOST` characters by dropping the oldest entries, with a line
saying how many are gone. That is the whole of the agent's context management, and changing it is
editing this file.

A script sees its run's record as of the run's last stop, so the verb carried out since the last
pause is not in it yet: `plan` reads that one whole, as `outcome`.

stdin `{"state": {...}}` (unused); stdout `{"trail": "..."}`.
"""

from __future__ import annotations

import json
import os

ENTRY = 3_000       # characters of one outcome an entry keeps
MOST = 60_000       # characters of trail plan is shown
SEPARATOR = "\n\n---\n\n"
STEPS = {"act": ("verb", "args"), "gather": (None, "subtasks")}     # the steps that carry a verb out, and where what was said is


def entry(step: dict) -> str:
    said_verb, said_args = STEPS[step["step"]]
    given = step.get("input") or {}
    verb = given.get(said_verb) if said_verb else "delegate"
    if isinstance(verb, dict):           # a choice is recorded as its answer object
        verb = verb.get("value")
    outcome = str((step.get("result") or {}).get("outcome") or "")
    head = outcome if len(outcome) <= ENTRY else outcome[:ENTRY] + f"\n... (cut: {len(outcome) - ENTRY} more characters)"
    return f"{verb} {json.dumps(given.get(said_args), ensure_ascii=False)}\n{head}"


def view(history: list[dict]) -> str:
    entries = [entry(step) for step in history if step.get("step") in STEPS]
    dropped = 0
    while len(entries) > 1 and sum(len(e) + len(SEPARATOR) for e in entries) > MOST:
        entries.pop(0)
        dropped += 1
    return SEPARATOR.join(([f"(earlier turns dropped: {dropped})"] if dropped else []) + entries)


def main() -> None:
    from aip import AipError, Client

    try:
        history = Client().run_record(os.environ["AIP_RUN_ID"]).history
    except AipError:                     # before the run's first stop it has no record, here or on the server
        history = []
    print(json.dumps({"trail": view(history)}))


if __name__ == "__main__":
    main()
