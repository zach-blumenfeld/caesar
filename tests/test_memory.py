from caesar import cli, memory


def test_remember_recall_search_forget(tmp_path, monkeypatch):
    monkeypatch.setenv("CAESAR_MEMORY", str(tmp_path / "m.rl"))
    assert memory.recall() == ""
    key = memory.add("I work at Neo4j")
    assert memory.add("I work  at Neo4j") == key
    memory.add("Prefer short plain sentences")
    assert memory.recall() == "- I work at Neo4j\n- Prefer short plain sentences"
    assert [t for _, t in memory.search("neo4j")] == ["I work at Neo4j"]
    assert memory.forget(key) and not memory.forget(key)
    assert memory.recall() == "- Prefer short plain sentences"


def test_ids_keep_counting_after_a_forget(tmp_path, monkeypatch):
    monkeypatch.setenv("CAESAR_MEMORY", str(tmp_path / "m.rl"))
    first = memory.add("one")
    second = memory.add("two")
    assert memory.forget(first)
    assert memory.add("three") == second + 1
    assert [t for _, t in memory.everything()] == ["two", "three"]


def test_memory_survives_a_new_connection(tmp_path, monkeypatch):
    monkeypatch.setenv("CAESAR_MEMORY", str(tmp_path / "m.rl"))
    memory.add("I like dry, short notes")
    assert (tmp_path / "m.rl").exists()
    assert memory.everything()[0][1] == "I like dry, short notes"


def test_empty_text_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("CAESAR_MEMORY", str(tmp_path / "m.rl"))
    try:
        memory.add("   ")
    except ValueError:
        return
    raise AssertionError("an empty memory was stored")


def test_recall_keeps_to_the_cap_and_matches_the_task_first(tmp_path, monkeypatch):
    monkeypatch.setenv("CAESAR_MEMORY", str(tmp_path / "m.rl"))
    monkeypatch.setattr(memory, "CAP", 120)
    memory.add("Uses Relate for hackathon entries")
    for i in range(10):
        memory.add(f"filler preference number {i}")
    shown = memory.recall("relate hackathon")
    assert len(shown) <= 120
    assert shown.splitlines()[0] == "- Uses Relate for hackathon entries"


def test_recall_answers_nothing_when_the_file_cannot_open(tmp_path, monkeypatch):
    monkeypatch.setenv("CAESAR_MEMORY", str(tmp_path))      # a folder, not a Relate file
    assert memory.recall("anything") == ""


def test_the_prompt_commands_keep_and_drop(tmp_path, monkeypatch):
    monkeypatch.setenv("CAESAR_MEMORY", str(tmp_path / "m.rl"))
    assert cli.command("/remember Keep replies short", lambda: None)
    assert [t for _, t in memory.everything()] == ["Keep replies short"]
    assert cli.command("/memory", lambda: None)
    assert cli.command("/forget 1", lambda: None)
    assert memory.everything() == []
