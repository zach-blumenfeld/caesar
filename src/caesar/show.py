"""What an agent did, read back from the run records: a session's runs, sub-agents included, each
as its task, the verbs it carried out with what came of them, and how it ended. Nothing is kept
for this; it is a view of the records aip already holds (`caesar --history`, `/history`)."""

from __future__ import annotations

import json

from aip import Client

AGENT = "caesar"
SHOWN = {"shell": "command", "read": "path", "write": "path", "run": "procedure", "search": "query", "resume": "run_id", "publish": "path"}


def one_line(text, most: int = 160) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[:most] + " ..."


def session_of(row) -> str:
    return str((row.identity or {}).get("session") or "")


def runs_of(client: Client, limit: int = 500) -> list:
    """The agent's runs, oldest first."""
    return sorted(client.runs(agent=AGENT, limit=limit), key=lambda r: r.started or r.created or "")


def sessions(client: Client, most: int = 30) -> list[tuple[str, str, int, str, str]]:
    """Every first-agent session, newest first: its id, when it began, how many runs it and its
    sub-agents made, the status of its last turn, and its first task."""
    found: dict[str, list] = {}
    rows = runs_of(client)
    roots = {session_of(r).split(".")[0] for r in rows}
    for row in rows:
        found.setdefault(session_of(row).split(".")[0], []).append(row)
    out = []
    for root in roots:
        own = [r for r in found[root] if session_of(r) == root] or found[root]
        out.append((root, own[0].started or "", len(found[root]), own[-1].status, own[0].run_id))
    out = sorted(out, key=lambda s: s[1], reverse=True)[:most]
    return [(root, began, count, status, one_line((client.run_record(run_id).data.get("state") or {}).get("task") or "", 70))
            for root, began, count, status, run_id in out]


def outcome_line(outcome: str) -> tuple[str, str]:
    """An outcome's status, and the part of it worth one line."""
    try:
        data = json.loads(outcome)
    except ValueError:
        return "", one_line(outcome)
    if not isinstance(data, dict):
        return "", one_line(outcome)
    status = str(data.get("status") or "")
    for key in ("message", "stdout", "text", "reports", "result", "hits", "tasks", "stderr"):
        if data.get(key):
            value = data[key]
            return status, one_line(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))
    return status, ""


def steps(record) -> list[tuple[str, str, str, str]]:
    """The verbs a run carried out, in order: verb, what it was given, status, what came of it."""
    out = []
    for step in record.history:
        if step.get("step") not in ("act", "gather"):
            continue
        given = step.get("input") or {}
        verb = given.get("verb")
        verb = verb.get("value") if isinstance(verb, dict) else verb
        if step["step"] == "gather":
            verb, detail = "delegate", f"{len(given.get('subtasks') or [])} sub-tasks"
        else:
            args = given.get("args") if isinstance(given.get("args"), dict) else {}
            detail = one_line(args.get(SHOWN.get(str(verb), "")) or json.dumps(args, ensure_ascii=False))
        status, came = outcome_line(str((step.get("result") or {}).get("outcome") or ""))
        out.append((str(verb), detail, status, came))
    return out


def session(client: Client, wanted: str) -> list[dict]:
    """The runs of `wanted` and of its sub-agents, oldest first, each with its steps and its end."""
    out = []
    for row in runs_of(client):
        name = session_of(row)
        if name != wanted and not name.startswith(wanted + "."):
            continue
        record = client.run_record(row.run_id)
        state = record.data.get("state") or {}
        end = (record.result or {}).get("note") or (record.error or {}).get("message") or ""
        out.append({"session": name, "depth": name[len(wanted):].count("."), "run_id": row.run_id, "status": record.status,
                    "started": record.started or "", "task": str(state.get("task") or ""), "steps": steps(record), "end": str(end)})
    return out
