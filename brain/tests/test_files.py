"""Clack's own files in every bad state (files.py), what reaches the log and the user when something breaks, the token, and a
connection that drops. Each case here stopped Clack, or showed a raw error, before 2026-12-22."""

import asyncio
import errno
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest

from clack_brain import files
from clack_brain import protocol as P
from clack_brain.actions import ShellRequests
from clack_brain.memory.store import MemoryStore
from clack_brain.settings import DEFAULTS, Settings


def put(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.mark.parametrize("data, speed, kept_aside", [
    (b'[voice]\nspeed = 1.2\nvoice = "af_\xff"\n', 1.2, False), (b"[voice\nspeed", 1.0, True), (b'[voice]\nspeed = "fast"\n', 1.0, False), (b"[voice]\nspeed = nan\n", 1.0, False),
    (b"voice = 3\n", 1.0, False), (b"", 1.0, False), (b"[conversation]\nhistory_turns = [1]\n", 1.0, False)])
def test_no_settings_file_keeps_clack_from_starting(tmp_path, data, speed, kept_aside):
    s = Settings(put(tmp_path / "settings.toml", data))
    assert s.get("voice.speed") == speed and isinstance(s.get("conversation.history_turns"), int)
    assert (tmp_path / "settings.toml.damaged").exists() is kept_aside
    for section, values in DEFAULTS.items():  # every setting has the kind its users expect
        for k, v in values.items():
            assert type(s.get(f"{section}.{k}")) is type(v), k
    s.set("voice.speed", 1.3)
    assert Settings(s.path).get("voice.speed") == 1.3
    with pytest.raises(ValueError):
        s.set("voice.speed", None)


def test_memory_and_logs_survive_damage(tmp_path):
    put(tmp_path / "memory/PROFILE.md", b"# Profile\n- likes \xff tea\n")
    put(tmp_path / "metrics/turns.jsonl", b'{"a": 1}\n{"b": 2, "c')
    put(tmp_path / "conversations/2026-12-01/x.jsonl", b'{"ts": "1"}\n\x00\x00\n[1]\n{"ts": "2", "us')
    put(tmp_path / "daily/2026-12-01.md", b"walked \xff\n")
    m = MemoryStore(tmp_path)
    assert "likes" in m.read("profile") and m.recent_metrics() == [{"a": 1}] and m.conversations("2026-12-01")[0]["turns"] == [{"ts": "1"}] and "walked" in m.recent_daily(1)[0]
    m.log_metrics({"d": 4})  # not glued to the line that was cut off
    assert m.recent_metrics() == [{"a": 1}, {"d": 4}]


def test_a_crash_while_writing_leaves_the_old_file(tmp_path, monkeypatch):
    f = tmp_path / "PROFILE.md"
    files.write_text(f, "old\n")

    def full(*a):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(files.os, "fsync", full)
    with pytest.raises(OSError):
        files.write_text(f, "new\n")
    assert f.read_text() == "old\n" and os.listdir(tmp_path) == ["PROFILE.md"]


def test_a_full_disk_costs_a_log_line_not_the_turn(tmp_path, caplog):
    m = MemoryStore(tmp_path)
    (tmp_path / "metrics").chmod(0o500)
    try:
        with caplog.at_level(logging.WARNING):
            for _ in range(5):
                m.log_metrics({"a": 1})
        assert len([r for r in caplog.records if "could not write" in r.message]) == 1
    finally:
        (tmp_path / "metrics").chmod(0o700)


def test_a_log_never_passes_its_size_and_keeps_the_newest(tmp_path):
    f = tmp_path / "turns.jsonl"
    for i in range(3000):
        files.append_json(f, {"n": i, "x": "y" * 40}, cap=50_000)
    rows = files.read_json_lines(f)
    assert f.stat().st_size <= 50_100 and rows[-1]["n"] == 2999 and [r["n"] for r in rows] == list(range(rows[0]["n"], 3000))


def test_only_the_user_can_read_what_is_written(tmp_path):
    before = os.umask(0o022)
    try:
        files.private(tmp_path)
        files.write_text(tmp_path / "a.txt", "x")
        assert (tmp_path / "a.txt").stat().st_mode & 0o077 == 0 and tmp_path.stat().st_mode & 0o077 == 0
    finally:
        os.umask(before)


# ------------------------------------------------------------------ errors
def test_errors_reach_the_user_as_sentences():
    from clack_brain.runtime import load_error_text
    from clack_brain.turn import TurnOrchestrator

    for exc in (RuntimeError("[metal::malloc] Attempting to allocate 1073741824 bytes"), MemoryError(), OSError(errno.ENOSPC, "No space left"), KeyError("x"),
                AttributeError("'NoneType' object has no attribute 'open_conversation'"), RuntimeError("Models are still loading.")):
        for s in (TurnOrchestrator._why(exc), load_error_text(exc)):
            assert s[0].isupper() and s.endswith(".") and not any(w in s for w in ("NoneType", "metal", "Errno", "KeyError", "malloc", "'"  "x'")), s
    assert "memory" in TurnOrchestrator._why(MemoryError()) and "disk is full" in TurnOrchestrator._why(OSError(errno.ENOSPC, "x"))


def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CLACK_HOME", str(tmp_path))
    from fastapi.testclient import TestClient

    from clack_brain.server import Brain, create_app

    b = Brain(token="s3cret", load_models=False)
    return b, TestClient(create_app(b))


def test_a_message_that_is_wrong_is_not_quoted_anywhere(monkeypatch, tmp_path, caplog):
    b, c = client(monkeypatch, tmp_path)
    with caplog.at_level(logging.DEBUG), c, c.websocket_connect("/ws", headers={"Authorization": "Bearer s3cret"}) as ws:
        ws.send_text('{"type": "turn.text", "turn_id": 5, "text": ["my password is hunter2"]}')
        m = ws.receive_json()
    assert m["code"] == "bad_message" and "hunter2" not in m["message"] and "hunter2" not in caplog.text and "turn_id" in caplog.text


def test_nobody_gets_in_without_the_token(monkeypatch, tmp_path):
    from starlette.websockets import WebSocketDisconnect

    b, c = client(monkeypatch, tmp_path)
    with c:
        for path in ("/home", "/api/state", "/api/memory", "/api/conversations", "/api/metrics", "/api/dictionary", "/home?token=wrong", "/home?token=%C3%A9"):
            assert c.get(path).status_code == 401, path
        assert c.get("/home?token=s3cret").status_code == 200
        for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": "Bearer "}):
            with pytest.raises(WebSocketDisconnect):
                with c.websocket_connect("/ws", headers=headers) as ws:
                    ws.receive_text()


def test_a_dropped_connection_answers_everything_that_waits():
    async def go():
        async def send(m):
            return None

        r = ShellRequests(send)
        waiting = [asyncio.create_task(r.ask(P.DriveAction(request_id="a", action="click"), 60)), asyncio.create_task(r.ask(P.DirectRequest(request_id="b", op="volume"), 60)),
                   asyncio.create_task(r.ask(P.PermissionRequest(request_id="c", title="t", detail="d"), 60)), asyncio.create_task(r.ask(P.ActionRequest(request_id="d", kind="controls"), 60))]
        await asyncio.sleep(0)
        r.drop()
        got = await asyncio.wait_for(asyncio.gather(*waiting), 1)
        assert [getattr(g, "ok", None) for g in got] == [False, False, None, False] and got[2].decision == "deny"

    asyncio.run(go())


def test_the_token_is_never_on_the_command_line_and_the_log_has_a_size(tmp_path):
    """The brain as the app starts it: the token through stdin, the log to a file, the end when stdin closes."""
    log = tmp_path / "logs" / "brain.log"
    p = subprocess.Popen([sys.executable, "-m", "clack_brain", "--no-models", "--port", "0", "--token-stdin", "--exit-on-stdin-eof", "--log-file", str(log)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         env={**os.environ, "CLACK_HOME": str(tmp_path / "home")}, cwd=Path(__file__).parents[1])
    try:
        p.stdin.write(b"tok3n\n")
        p.stdin.flush()
        port = int(p.stdout.readline().split(b"port=")[1])
        import urllib.request

        for _ in range(50):
            try:
                body = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state?token=tok3n", timeout=5).read()
                break
            except OSError:
                import time

                time.sleep(0.1)
        assert b'"state"' in body
        args = subprocess.run(["ps", "-o", "args=", "-p", str(p.pid)], capture_output=True, text=True).stdout
        assert "clack_brain" in args and "tok3n" not in args
        assert log.exists() and "tok3n" not in log.read_text() and (tmp_path / "home").stat().st_mode & 0o077 == 0
    finally:
        p.stdin.close()
        assert p.wait(10) == 0  # the app is gone: so is the brain


# ------------------------------------------------------------------ what the Mac does around it
def test_sleep_audio_and_memory(monkeypatch, tmp_path):
    monkeypatch.setenv("CLACK_HOME", str(tmp_path))
    from clack_brain.server import Brain

    async def go():
        b = Brain(token="t", load_models=False)
        did = []

        async def interrupt(reason, quiet=False):
            did.append(("interrupt", reason))

        async def run(fn, *a):
            fn()

        b.turns.interrupt, b.models.player.device_changed, b.worker.run = interrupt, lambda: did.append("device"), run
        monkeypatch.setattr("clack_brain.runtime.gpu_memory.trim", lambda: did.append("trim"))
        for kind in ("sleep", "wake", "away", "back", "audio_output", "memory_low"):
            await b.handle(P.SystemEvent(kind=kind))
        assert did == [("interrupt", "system"), "device", ("interrupt", "system"), "device", "trim"]

    asyncio.run(go())


def test_an_incomplete_request_changes_nothing(tmp_path, monkeypatch):
    """bench/fuzz.py: a dictionary request without entries emptied the dictionary, and others were an "internal error"."""
    from fastapi.testclient import TestClient

    monkeypatch.setenv("CLACK_HOME", str(tmp_path))
    from clack_brain.server import Brain, create_app

    b = Brain(token="t", load_models=False)
    b.dictionary.replace_all([{"word": "Clack", "sounds_like": []}])
    before = [e.word for e in b.dictionary.entries]
    with TestClient(create_app(b), headers={"X-Clack-Token": "t"}) as c:
        for path, method, body in (("/api/dictionary", "put", {}), ("/api/dictionary", "put", {"entries": "Clack"}), ("/api/dictionary", "put", {"entries": ["Clack"]}), ("/api/memory", "put", {"kind": "profile"}), ("/api/memory", "put", {"text": "x"}),
                                   ("/api/memory", "put", {"kind": "../settings", "text": "x"}), ("/api/settings", "post", {"value": 1}), ("/api/settings", "post", {"key": ["voice.speed"], "value": 1})):
            r = getattr(c, method)(path, json=body)
            assert r.status_code == 400 and "can't be saved" in r.json()["error"], (path, body, r.status_code)
    assert before == ["Clack"] == [e.word for e in b.dictionary.entries]
