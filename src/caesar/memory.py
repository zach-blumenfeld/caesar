"""Caesar's memory: the person's rules and preferences (where they work, how they like things
written, what to avoid), kept between sessions in one local SQLite file. Free and local: the
standard library's `sqlite3` with its FTS5 search, no service, no key, no extra dependency.

The harness (which sits outside the sandbox) reads and writes the file: `/remember`, `/forget`
and `/memory` in the prompt loop, and what is stored is handed to the procedure as its `memory`
input, so `plan` sees it on every turn. The file is `$CAESAR_MEMORY`, or
`~/.local/share/caesar/memory.db`.
"""

from __future__ import annotations

import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

CAP = 4_000      # characters of memory an agent is shown on one turn


def path() -> Path:
    return Path(os.environ.get("CAESAR_MEMORY") or Path.home() / ".local" / "share" / "caesar" / "memory.db")


def connect() -> sqlite3.Connection:
    file = path()
    file.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(file)
    db.execute("CREATE TABLE IF NOT EXISTS memory (id INTEGER PRIMARY KEY, text TEXT NOT NULL UNIQUE, added REAL NOT NULL)")
    try:
        db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(text)")
    except sqlite3.OperationalError:          # a build of SQLite without FTS5: search falls back to LIKE
        pass
    return db


def has_fts(db: sqlite3.Connection) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE name = 'memory_fts'").fetchone() is not None


def add(text: str) -> int:
    """Remember `text`; the id it has (the same id when it was already remembered)."""
    text = " ".join(text.split())
    if not text:
        raise ValueError("nothing to remember")
    with closing(connect()) as db, db:
        row = db.execute("SELECT id FROM memory WHERE text = ?", (text,)).fetchone()
        if row:
            return row[0]
        key = db.execute("INSERT INTO memory (text, added) VALUES (?, ?)", (text, time.time())).lastrowid
        if has_fts(db):
            db.execute("INSERT INTO memory_fts (rowid, text) VALUES (?, ?)", (key, text))
        return key


def forget(key: int) -> bool:
    with closing(connect()) as db, db:
        gone = db.execute("DELETE FROM memory WHERE id = ?", (key,)).rowcount > 0
        if has_fts(db):
            db.execute("DELETE FROM memory_fts WHERE rowid = ?", (key,))
        return gone


def everything() -> list[tuple[int, str]]:
    with closing(connect()) as db:
        return db.execute("SELECT id, text FROM memory ORDER BY id").fetchall()


def search(query: str, limit: int = 10) -> list[tuple[int, str]]:
    """The memories that best match the words of `query`, best first."""
    words = re.findall(r"\w+", query)
    if not words:
        return []
    with closing(connect()) as db:
        if has_fts(db):
            match = " OR ".join(f'"{w}"' for w in words)
            return db.execute("SELECT m.id, m.text FROM memory_fts f JOIN memory m ON m.id = f.rowid "
                              "WHERE memory_fts MATCH ? ORDER BY bm25(memory_fts) LIMIT ?", (match, limit)).fetchall()
        like = " OR ".join("text LIKE ?" for _ in words)
        return db.execute(f"SELECT id, text FROM memory WHERE {like} LIMIT ?", [f"%{w}%" for w in words] + [limit]).fetchall()


def recall(task: str = "") -> str:
    """What the agent is shown: every memory when they fit in `CAP` characters; past that, the
    ones that match `task` first, then the newest. Empty when nothing is stored."""
    try:
        rows = everything()
    except (OSError, sqlite3.Error):
        return ""
    if not rows:
        return ""
    if sum(len(t) + 3 for _, t in rows) > CAP:
        first = search(task, 50)
        seen = {i for i, _ in first}
        rows = first + [r for r in reversed(rows) if r[0] not in seen]
    lines, used = [], 0
    for _, text in rows:
        if used + len(text) + 3 > CAP:
            break
        lines.append(f"- {text}")
        used += len(text) + 3
    return "\n".join(lines)
