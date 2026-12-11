"""The `memory` procedure's scripts, run the way an Execute step runs them: JSON on stdin, JSON out."""

import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "src" / "caesar" / "procedures" / "memory" / "scripts"


def act(store, action, text=""):
    done = subprocess.run(
        [sys.executable, str(SCRIPTS / "memory_step.py")],
        input=json.dumps({"state": {"action": action, "text": text}}),
        capture_output=True, text=True, check=True,
        env={**os.environ, "CAESAR_MEMORY": str(store)},
    )
    return json.loads(done.stdout)


def test_remember_list_forget_recall(tmp_path):
    store = tmp_path / "m.rl"
    assert act(store, "list")["confirmation"] == "nothing stored"
    assert act(store, "remember", "I work  at Neo4j")["confirmation"] == "remembered as 1"
    assert act(store, "remember", "I work at Neo4j")["confirmation"] == "already remembered as 1"
    assert act(store, "remember", "Prefer short plain sentences")["memories"] == "2. Prefer short plain sentences"
    assert act(store, "remember", "No em dashes")["confirmation"] == "remembered as 3"
    assert act(store, "forget", "2")["confirmation"] == "forgot 2"
    assert act(store, "remember", "Reports go in notes/")["confirmation"] == "remembered as 4"
    listed = act(store, "list")
    assert listed["memories"] == "1. I work at Neo4j\n3. No em dashes\n4. Reports go in notes/"
    assert listed["confirmation"] == "3 memories" and listed["ok"] is True
    assert listed["store"] == str(store)
    recalled = act(store, "recall", "write a report")
    assert recalled["memories"] == "- I work at Neo4j\n- No em dashes\n- Reports go in notes/"
    assert recalled["confirmation"] == "recalled 3 memories"


def test_refusals_are_reported_not_raised(tmp_path):
    store = tmp_path / "m.rl"
    for action, text, said in [
        ("remember", "   ", "nothing to remember"),
        ("forget", "abc", "forget takes the number of a memory, got 'abc'"),
        ("forget", "9", "no memory 9"),
        ("purge", "", "unknown action 'purge': the actions are remember, list, forget, recall"),
    ]:
        result = act(store, action, text)
        assert result["confirmation"] == said
        assert result["ok"] is False and result["memories"] == ""


def test_recall_is_empty_when_the_file_cannot_open(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where the store's folder would have to be")
    result = act(blocker / "sub" / "m.rl", "recall", "anything")
    assert result["memories"] == "" and result["ok"] is False
    assert result["confirmation"].startswith("could not open the store file")


def test_recall_of_an_empty_folder_is_empty(tmp_path):
    assert act(tmp_path, "recall", "anything")["memories"] == ""      # a folder, not a Relate file


def test_the_store_file_recalls_on_its_own(tmp_path):
    store = tmp_path / "m.rl"
    act(store, "remember", "Keep replies short")
    done = subprocess.run(
        [sys.executable, str(SCRIPTS / "memory_store.py"), "recall", "a", "reply"],
        capture_output=True, text=True, check=True,
        env={**os.environ, "CAESAR_MEMORY": str(store)},
    )
    assert done.stdout.strip() == "- Keep replies short"
