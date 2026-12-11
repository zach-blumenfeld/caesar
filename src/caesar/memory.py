"""Caesar's memory: the person's rules and preferences (where they work, how they like things
written, what to avoid), kept between sessions in one local Relate file. Relate is Neo4j's
embedded, single-file Cypher database, the engine AIP already runs on (`relate-db`), so this is
free, local and adds no dependency: each memory is a `(:Memory {id, text, added})` node.

The harness (which sits outside the sandbox) reads and writes the file: `/remember`, `/forget`
and `/memory` in the prompt loop, and what is stored is handed to the procedure as its `memory`
input, so `plan` sees it on every turn. The file is `$CAESAR_MEMORY`, or
`~/.local/share/caesar/memory.rl`.

Relate lets one process hold a single-file store at a time, so every call opens the file, does
its work and closes it. A second Caesar holding it at that moment makes a call fail, and
`recall` then answers with nothing rather than stopping the turn.
"""

from __future__ import annotations

import os
import re
import time
from contextlib import closing
from pathlib import Path

import relate

CAP = 4_000      # characters of memory an agent is shown on one turn


def path() -> Path:
    return Path(os.environ.get("CAESAR_MEMORY") or Path.home() / ".local" / "share" / "caesar" / "memory.rl")


def connect():
    file = path()
    if str(file) != ":memory:":
        file.parent.mkdir(parents=True, exist_ok=True)
    return relate.connect(str(file), read_only=False)


def _rows(db, cypher: str, **params) -> list[dict]:
    return [dict(r) for r in db.execute(cypher, params)]


def add(text: str) -> int:
    """Remember `text`; the id it has (the same id when it was already remembered)."""
    text = " ".join(text.split())
    if not text:
        raise ValueError("nothing to remember")
    with closing(connect()) as db:
        found = _rows(db, "MATCH (m:Memory {text: $text}) RETURN m.id AS id", text=text)
        if found:
            return found[0]["id"]
        top = _rows(db, "MATCH (m:Memory) RETURN coalesce(max(m.id), 0) AS top")[0]["top"]
        db.execute("CREATE (:Memory {id: $id, text: $text, added: $added})",
                   {"id": top + 1, "text": text, "added": time.time()})
        return top + 1


def forget(key: int) -> bool:
    with closing(connect()) as db:
        if not _rows(db, "MATCH (m:Memory {id: $id}) RETURN m.id AS id", id=key):
            return False
        db.execute("MATCH (m:Memory {id: $id}) DELETE m", {"id": key})
        return True


def everything() -> list[tuple[int, str]]:
    with closing(connect()) as db:
        return [(r["id"], r["text"]) for r in
                _rows(db, "MATCH (m:Memory) RETURN m.id AS id, m.text AS text ORDER BY m.id")]


def search(query: str, limit: int = 10) -> list[tuple[int, str]]:
    """The memories that share words with `query`, the most shared first (the oldest first
    among equals)."""
    words = {w.lower() for w in re.findall(r"\w+", query)}
    if not words:
        return []
    scored = []
    for key, text in everything():
        score = len(words & {w.lower() for w in re.findall(r"\w+", text)})
        if score:
            scored.append((-score, key, text))
    scored.sort()
    return [(key, text) for _, key, text in scored[:limit]]


def recall(task: str = "") -> str:
    """What the agent is shown: every memory when they fit in `CAP` characters; past that, the
    ones that match `task` first, then the newest. Empty when nothing is stored, or the file
    cannot be opened."""
    try:
        rows = everything()
        if sum(len(t) + 3 for _, t in rows) > CAP:
            first = search(task, 50)
            seen = {i for i, _ in first}
            rows = first + [r for r in reversed(rows) if r[0] not in seen]
    except Exception:      # a locked or unreadable file must not stop a turn
        return ""
    lines, used = [], 0
    for _, text in rows:
        if used + len(text) + 3 > CAP:
            break
        lines.append(f"- {text}")
        used += len(text) + 3
    return "\n".join(lines)
