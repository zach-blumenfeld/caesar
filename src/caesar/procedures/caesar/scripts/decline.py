"""caesar's `decline` step: the outcome of a verb the person did not allow. Nothing was carried out.

stdin `{"state": {"verb": ..., "reason": "..."}}`; stdout `{"outcome": "<JSON>"}`.
"""

from __future__ import annotations

import json
import sys


def main() -> None:
    state = json.load(sys.stdin)["state"]
    verb = state.get("verb")
    verb = verb.get("value") if isinstance(verb, dict) else verb
    message = (f"Not carried out. It needed the person's permission because {state.get('reason') or 'of what it does'}, and it was not given: "
               "they said no, or there was nobody at a terminal to ask. Do not try to get the same thing done another way. "
               "Go on with what does not need it, or finish and say what you need and why.")
    print(json.dumps({"outcome": json.dumps({"verb": verb, "status": "refused", "message": message}, indent=1)}))


if __name__ == "__main__":
    main()
