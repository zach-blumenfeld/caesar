"""caesar's `gather` step: each sub-task beside the report its sub-agent gave, as the outcome
`plan` reads next. stdin `{"state": {"subtasks": [...], "reports": [...]}}`; stdout `{"outcome": "<JSON>"}`."""

import json
import sys


def main() -> None:
    state = json.load(sys.stdin)["state"]
    subtasks, reports = state.get("subtasks") or [], state.get("reports") or []
    if not subtasks:
        outcome = {"verb": "delegate", "status": "refused", "message": "delegate needs subtasks: a list of self-contained strings"}
    else:
        pairs = [{"subtask": s, "report": reports[i] if i < len(reports) else None} for i, s in enumerate(subtasks)]
        outcome = {"verb": "delegate", "status": "reported", "reports": pairs}
    print(json.dumps({"outcome": json.dumps(outcome, indent=1, ensure_ascii=False)}))


if __name__ == "__main__":
    main()
