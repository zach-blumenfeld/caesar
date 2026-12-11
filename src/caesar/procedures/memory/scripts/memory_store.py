"""The person's rules and preferences, kept between sessions in one local Relate file.

This one file holds ALL the Relate code of the `memory` procedure, so another procedure can copy
it into its own scripts/ folder (or call it) to recall the memories at its start. It needs the
standard library and `relate` (the `relate-db` package AIP already runs on), nothing else.

What it touches: one file, the path in the CAESAR_MEMORY environment variable when that is set,
else ~/.local/share/caesar/memory/memory.rl, which is OUTSIDE the working directory; its parent folder
is made when missing. Each memory is a `(:Memory {id, text, added})` node. No network, no
credentials, no other file.

Relate lets one process hold a single-file store at a time, so every call opens the file, does
its work and closes it.

Three ways to use it:

- from a script beside it: `import memory_store; memory_store.recall('the task')`
- from a shell: `python memory_store.py recall the task` prints the lines, and
  `python memory_store.py path` prints the store file
- as an Execute step, `Run_Script scripts/memory_store.py`: it reads the step's JSON on stdin,
  takes the string values the step Reads as the task, and prints the recall under every key the
  step Produces (make that one string key).
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from contextlib import closing
from pathlib import Path

CAP = 4_000      # characters of memory an agent is shown on one turn


def path() -> Path:
    """The store file: $CAESAR_MEMORY when set, else ~/.local/share/caesar/memory/memory.rl."""
    return Path(os.environ.get('CAESAR_MEMORY') or Path.home() / '.local' / 'share' / 'caesar' / 'memory' / 'memory.rl')


def connect():
    import relate      # here, not at the top: without it a recall is empty instead of a crash

    file = path()
    if str(file) != ':memory:':
        file.parent.mkdir(parents=True, exist_ok=True)
    return relate.connect(str(file), read_only=False)


def _rows(db, cypher: str, **params) -> list[dict]:
    return [dict(r) for r in db.execute(cypher, params)]


def add(text: str) -> int:
    """Remember `text`; the id it has (the same id when it was already remembered)."""
    text = ' '.join(text.split())
    if not text:
        raise ValueError('nothing to remember')
    with closing(connect()) as db:
        found = _rows(db, 'MATCH (m:Memory {text: $text}) RETURN m.id AS id', text=text)
        if found:
            return found[0]['id']
        top = _rows(db, 'MATCH (m:Memory) RETURN coalesce(max(m.id), 0) AS top')[0]['top']
        db.execute('CREATE (:Memory {id: $id, text: $text, added: $added})',
                   {'id': top + 1, 'text': text, 'added': time.time()})
        return top + 1


def forget(key: int) -> bool:
    """Forget memory `key`; False when there is none."""
    with closing(connect()) as db:
        if not _rows(db, 'MATCH (m:Memory {id: $id}) RETURN m.id AS id', id=key):
            return False
        db.execute('MATCH (m:Memory {id: $id}) DELETE m', {'id': key})
        return True


def everything() -> list[tuple[int, str]]:
    """Every memory as (id, text), in id order."""
    with closing(connect()) as db:
        return [(r['id'], r['text']) for r in
                _rows(db, 'MATCH (m:Memory) RETURN m.id AS id, m.text AS text ORDER BY m.id')]


def search(query: str, limit: int = 10) -> list[tuple[int, str]]:
    """The memories sharing the most words with `query`, best first."""
    words = {w.lower() for w in re.findall(r'\w+', query)}
    if not words:
        return []
    scored = []
    for key, text in everything():
        score = len(words & {w.lower() for w in re.findall(r'\w+', text)})
        if score:
            scored.append((-score, key, text))
    scored.sort()
    return [(key, text) for _, key, text in scored[:limit]]


def recall_lines(task: str = '') -> list[str]:
    """The lines an agent is shown for `task`; raises when the store cannot be opened."""
    rows = everything()
    if sum(len(t) + 3 for _, t in rows) > CAP:
        first = search(task, 50)
        seen = {i for i, _ in first}
        rows = first + [r for r in reversed(rows) if r[0] not in seen]
    lines, used = [], 0
    for _, text in rows:
        if used + len(text) + 3 > CAP:
            break
        lines.append(f'- {text}')
        used += len(text) + 3
    return lines


def recall(task: str = '') -> str:
    """What an agent is shown for `task`: every memory when they fit in CAP characters, else the
    ones sharing the most words with the task, then the newest. Empty, never an error, when the
    store cannot be opened."""
    try:
        return '\n'.join(recall_lines(task))
    except Exception:      # a locked or unreadable file must not stop a turn
        return ''


def main(argv: list[str]) -> int:
    if len(argv) > 1:
        if argv[1] == 'recall':
            print(recall(' '.join(argv[2:])))
            return 0
        if argv[1] == 'path':
            print(path())
            return 0
        print('usage: memory_store.py recall [task words] | path', file=sys.stderr)
        return 2
    # No arguments: run as an Execute step, the step's JSON on stdin.
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    state = payload.get('state') or {}
    task = ' '.join(v for v in state.values() if isinstance(v, str))
    found = recall(task)
    print(json.dumps({key: found for key in (payload.get('expects') or {'memory': 'string'})}))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
