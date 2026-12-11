"""The one step of the `memory` procedure: carry out `action` on the memory store.

Reads the step's JSON on stdin (`state.action`, `state.text`) and prints `memories`,
`confirmation`, `store` and `ok` as one JSON object. It never exits non-zero for a bad action, a
bad number or a store that cannot be opened: each is reported in `confirmation` with `ok` false.

All storage is in memory_store.py beside this file; this is only the routing and the wording.
What it touches: the store file alone, the path in the CAESAR_MEMORY environment variable when
set, else ~/.local/share/caesar/memory/memory.rl (outside the working directory; its parent folder is
made when missing). No network, no credentials.
"""

from __future__ import annotations

import json
import sys
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
missing = ''
try:
    import memory_store as store
except Exception as error:      # reported by run(), so the step still answers
    store, missing = None, f'{type(error).__name__}: {error}'

ACTIONS = ('remember', 'list', 'forget', 'recall')


def count(n: int) -> str:
    return '1 memory' if n == 1 else f'{n} memories'


def why(error: Exception) -> str:
    return f'{type(error).__name__}: {error}'


def run(action: str, text: str) -> dict:
    """Carry out one action; the step's four Produce keys."""
    action = action.strip().lower()
    try:
        where = str(store.path())
    except Exception:
        where = ''

    def out(memories: str, confirmation: str, ok: bool) -> dict:
        return {'memories': memories, 'confirmation': confirmation, 'store': where, 'ok': ok}

    if action not in ACTIONS:
        return out('', f"unknown action '{action}': the actions are remember, list, forget, recall", False)
    if store is None:
        return out('', f'memory_store.py could not be loaded ({missing}): nothing was read or written', False)

    if action == 'remember':
        clean = ' '.join(text.split())
        if not clean:
            return out('', 'nothing to remember', False)
        try:
            known = {t: i for i, t in store.everything()}
            if clean in known:
                return out(f'{known[clean]}. {clean}', f'already remembered as {known[clean]}', True)
            key = store.add(clean)
        except Exception as error:
            return out('', f'could not open or write the store file {where}: not remembered ({why(error)})', False)
        return out(f'{key}. {clean}', f'remembered as {key}', True)

    if action == 'list':
        try:
            rows = store.everything()
        except Exception as error:
            return out('', f'could not open the store file {where}: nothing listed ({why(error)})', False)
        if not rows:
            return out('', 'nothing stored', True)
        return out('\n'.join(f'{i}. {t}' for i, t in rows), count(len(rows)), True)

    if action == 'forget':
        number = text.strip()
        if not re.fullmatch(r'[0-9]+', number):
            return out('', f"forget takes the number of a memory, got '{number}'", False)
        key = int(number)
        try:
            texts = dict(store.everything())
            gone = store.forget(key)
        except Exception as error:
            return out('', f'could not open or write the store file {where}: not forgotten ({why(error)})', False)
        if not gone:
            return out('', f'no memory {key}', False)
        return out(f'{key}. {texts.get(key, "")}', f'forgot {key}', True)

    # recall
    try:
        lines = store.recall_lines(text)
    except Exception as error:
        return out('', f'could not open the store file {where}: nothing recalled ({why(error)})', False)
    if not lines:
        return out('', 'nothing stored', True)
    return out('\n'.join(lines), f'recalled {count(len(lines))}', True)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    state = payload.get('state') or {}
    result = run(str(state.get('action') or ''), str(state.get('text') or ''))
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    sys.exit(main())
