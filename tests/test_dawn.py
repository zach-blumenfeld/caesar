"""Dawn's safety: what a model may be shown of a session, and what dawn may do unattended."""

import json
import os

import pytest

from caesar import dawn
from caesar.profile import Profile

KEY = "sk-ant-" + "a1b2c3d4e5f6g7h8i9j0"


def test_secrets_and_personal_details_are_taken_out():
    text, found = dawn.redact(f'use {KEY} and password = "hunter2" at https://bob:pw9@host.test/x, mail a.b@c.io, see /Users/someone/dev/x, '
                              "TOKEN=abc123 Authorization: Bearer abcdefgh12345 commit 4f1c9a2e7b3d50684f1c9a2e7b3d5068 from 192.168.1.20 not 127.0.0.1")
    for gone in (KEY, "hunter2", "pw9", "a.b@c.io", "someone", "abc123", "abcdefgh12345", "4f1c9a2e7b3d5068", "192.168.1.20"):
        assert gone not in text, gone
    assert "password = [removed]" in text and "~/dev/x" in text and "127.0.0.1" in text and found >= 8
    assert dawn.redact("count the lines of every .txt file")[0] == "count the lines of every .txt file"


def session_file(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return path


def test_a_digest_keeps_what_was_said_and_never_a_tools_output(tmp_path):
    rows = [
        {"type": "user", "message": {"content": f"deploy the site, my key is {KEY} <system-reminder>harness note</system-reminder>"}},
        {"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": "private thoughts"}, {"type": "text", "text": "Deploying now."},
                                                     {"type": "tool_use", "name": "Bash", "input": {"command": "cat .env"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "DB_PASSWORD=swordfish and the whole file"}]}},
        {"type": "user", "isMeta": True, "message": {"content": "a meta line"}},
        {"type": "user", "isSidechain": True, "message": {"content": "a sub-agent's line"}},
        {"type": "user", "message": {"content": "x" * 5000 + " tail-marker"}},
        {"type": "api-request", "body": "swordfish"},
    ]
    text = dawn.digest(session_file(tmp_path / "s.jsonl", rows))
    assert "person: deploy the site, my key is [removed]" in text and "agent: Deploying now." in text and "(tools: Bash)" in text
    for gone in (KEY, "swordfish", "cat .env", "private thoughts", "harness note", "meta line", "sub-agent", "tail-marker"):
        assert gone not in text, gone
    assert dawn.digest(session_file(tmp_path / "quiet.jsonl", rows[1:3])) == ""       # the person said nothing


def test_prepare_writes_lettered_digests_and_the_next_dawn_reads_only_what_is_new(tmp_path, monkeypatch):
    monkeypatch.setenv("CAESAR_DATA", str(tmp_path / "data"))
    source = tmp_path / "work" / "secret-client-name"
    source.mkdir(parents=True)
    for n in range(3):
        session_file(source / f"{n}.jsonl", [{"type": "user", "message": {"content": f"please rebuild the weekly report number {n} " + "and check it " * 30}}])
        os.utime(source / f"{n}.jsonl", (1000 + n, 1000 + n))
    profile = Profile("koba", memory="relate")
    work, count, newest = dawn.prepare(profile, str(source), "taste")
    sheet = (work / "digests" / "001.md").read_text()
    assert count == 3 and newest == 1002 and "project A" in sheet and "secret-client-name" not in sheet and "weekly report number 2" in sheet
    assert dawn.prepare(profile, str(source), "taste", since=newest)[1] == 0
    dawn.record(profile, {"source": str(source), "until": newest, "built": ["weekly_report"]})
    assert dawn.record(profile)[0]["built"] == ["weekly_report"]
    brief = dawn.brief(str(source), "taste", 3, 1, ["weekly_report"])
    assert "Nobody is watching" in brief and "weekly_report" in brief and "PROFILE: name |" in brief and "references/README.md" in brief
    assert "PROFILE:" not in dawn.brief(str(source), "taste", 3, 1, [], naming=False) and "what the outlines show" in brief


def test_dawn_allows_trying_and_publishing_its_own_clean_folders_and_nothing_else(tmp_path):
    work = tmp_path / "dawn"
    (work / "good").mkdir(parents=True)
    (work / "good" / "procedure.aip").write_text("Procedure good")
    (work / "bare").mkdir()
    (work / "bare" / "procedure.aip").write_text("Procedure bare")
    (work / "bare" / "README.md").write_text("## Provenance\nat the top of the folder, where it is not published")
    for name in ("good", "leaky"):
        (work / name / "references").mkdir(parents=True)
        (work / name / "references" / "README.md").write_text("# It\n\n## Provenance\nBuilt at dawn.")
    (work / "leaky" / "assets").mkdir(parents=True)
    (work / "leaky" / "procedure.aip").write_text("Procedure leaky")
    (work / "leaky" / "assets" / "prompt.md").write_text(f"call it with {KEY}")
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "procedure.aip").write_text("Procedure outside")
    said = []
    allow = dawn.Approver(work, lambda text, style="": said.append(text))
    assert allow({"verb": "run", "args": {"procedure": "good"}}) and allow({"verb": {"value": "publish"}, "args": {"path": "good"}})
    assert not allow({"verb": "publish", "args": {"path": "leaky"}}) and "shaped like a secret" in said[-1]
    assert not allow({"verb": "publish", "args": {"path": "bare"}}) and "no references/README.md" in said[-1]
    assert not allow({"verb": "publish", "args": {"path": "../outside"}}) and not allow({"verb": "publish", "args": {"path": "."}})
    assert not allow({"verb": "shell", "args": {"command": "rm -rf x"}}) and not allow({"verb": "read", "args": {"path": ".env"}})
    assert not allow({"verb": "run", "args": {"procedure": "missing"}}) and allow.published == ["good"]


def test_honest_code_is_not_mistaken_for_a_leak():
    for fine in ("Credentials: none.", "token = args.token", "password = os.environ['DB_PASSWORD']", "api_key: str = \"\"", "auth = None  # no secret here"):
        assert not dawn.leaks(fine), fine
    for leak in ('password = "hunter2hunter2"', "api_key=Zx9kQ2mLp0aa", f"key {KEY}", "see https://u:p4ss@h.test/"):
        assert dawn.leaks(leak), leak


def test_the_note_names_the_profile_and_time_runs_out():
    assert dawn.named("Built two.\nPROFILE: koba | Ships data pipelines and argues with CI.") == ("koba", "Ships data pipelines and argues with CI.")
    assert dawn.named("no such line") == ("", "") and dawn.named("PROFILE: Not Valid | x") == ("", "")
    from aip.chat import ChatError
    assert dawn.Timed(lambda messages: "ok", 1e18)([]) == "ok"
    with pytest.raises(ChatError, match="out of time"):
        dawn.Timed(lambda messages: "ok", 0.0)([])
