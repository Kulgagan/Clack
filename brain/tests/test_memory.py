from datetime import date

from clack_brain.memory.store import ANSWER_STYLE_HEADING, VOLATILE_CAP, MemoryStore


def test_remember_and_dedupe_replace(tmp_path):
    m = MemoryStore(tmp_path)
    assert m.remember("profile", "Name is Sam") == "added"
    assert m.remember("profile", "Name is Sam.") == "replaced"
    assert m.facts("profile") == ["Name is Sam."]


def test_answer_style_section(tmp_path):
    m = MemoryStore(tmp_path)
    m.remember("profile", "Prefers short answers")
    m.remember("profile", "Lives in Lisbon")
    text = m.read("profile")
    style_idx = text.index(ANSWER_STYLE_HEADING)
    assert text.index("Prefers short answers") > style_idx
    assert text.index("Lives in Lisbon") < style_idx


def test_forget_threshold(tmp_path):
    m = MemoryStore(tmp_path)
    m.remember("volatile", "Working on the quarterly tax report")
    m.remember("volatile", "Learning Blender")
    assert m.forget("volatile", "the tax report") == "Working on the quarterly tax report."
    assert m.forget("volatile", "something unrelated entirely") is None
    assert m.facts("volatile") == ["Learning Blender."]


def test_volatile_cap(tmp_path):
    m = MemoryStore(tmp_path)
    import random

    rng = random.Random(1)
    words = "apple river engine violin cactus planet ladder pencil harbor orbit tundra magnet saddle quartz".split()
    added = []
    for i in range(VOLATILE_CAP + 5):
        fact = " ".join(rng.sample(words, 6)) + f" {i}"
        m.remember("volatile", fact)
        added.append(fact + ".")
    facts = m.facts("volatile")
    assert len(facts) == VOLATILE_CAP
    assert facts == added[-VOLATILE_CAP:]


def test_daily_and_logs(tmp_path):
    m = MemoryStore(tmp_path)
    m.log_turn("c1", {"ts": "2026-11-22T10:00:00", "user": "hi"}, day=date(2026, 11, 22))
    assert m.days_needing_summary(today=date(2026, 11, 23)) == [date(2026, 11, 22)]
    m.write_daily(date(2026, 11, 22), "Worked on taxes.")
    assert m.days_needing_summary(today=date(2026, 11, 23)) == []
    assert "Worked on taxes." in m.recent_daily(before=date(2026, 11, 23))[0]
    assert m.turns_for_day(date(2026, 11, 22))[0]["user"] == "hi"


def test_full_history_drops_a_few_turns_at_once():
    """Dropping a turn re-reads all of L2, so a full history drops to 15 and then appends 5 turns before the
    next rebuild, instead of rebuilding on every turn."""
    from clack_brain.prompt.builder import HistoryTurn, trim_history

    turns = [HistoryTurn(user=f"question {i}", assistant="answer") for i in range(21)]
    assert len(trim_history(turns, 20)) == 20  # without headroom: drops one, every turn
    kept = trim_history(turns, 20, headroom=0.25)
    assert [t.user for t in kept] == [f"question {i}" for i in range(6, 21)]
    assert trim_history(turns[:20], 20, headroom=0.25) == turns[:20]  # nothing has to go: untouched
    long = [HistoryTurn(user="word " * 400, assistant="answer") for _ in range(12)]  # ~ 7,000 tokens
    budget_kept = trim_history(long, 20, budget=6000, headroom=0.25)
    assert sum(t.approx_tokens() for t in budget_kept) <= 4500


def test_daily_summaries_run_once_soon_after_startup(tmp_path, monkeypatch):
    """With frequent restarts neither 30 idle minutes nor midnight came within one brain run, so no summary
    was ever written; now the first quiet check after startup runs them."""
    import asyncio

    from clack_brain.memory import summarize

    ran = []

    class FakeBrain:  # quiet for longer than STARTUP_IDLE_S
        turns = type("T", (), {"busy": False, "last_activity": summarize.time.monotonic() - 2 * summarize.STARTUP_IDLE_S})()
        models = type("M", (), {"ready": None})()

    b = FakeBrain()
    s = summarize.DailySummarizer(b)
    sleeps = []

    async def no_wait(sec):
        sleeps.append(sec)
        if len(sleeps) > 3:
            raise asyncio.CancelledError

    async def fake_maybe_run(force=False):
        ran.append(force)
        return force

    monkeypatch.setattr(summarize.asyncio, "sleep", no_wait)
    s.maybe_run = fake_maybe_run

    async def go():
        try:
            await s.run_forever()
        except asyncio.CancelledError:
            pass

    asyncio.run(go())
    assert ran == [True, False, False]  # forced once (quiet since startup), then only when due


def test_history_day_is_checked_before_it_names_a_folder(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from clack_brain.home_api import mount

    m = MemoryStore(tmp_path)
    m.log_turn("101500-abc123", {"ts": "2026-11-24T10:15:00", "user": "hi", "spoken": "hello"})
    brain = type("B", (), {"token": "tok", "memory": m})()
    app = FastAPI()
    mount(app, brain)
    c = TestClient(app)
    h = {"x-clack-token": "tok"}
    assert c.get("/api/conversations", params={"day": "../../etc"}, headers=h).status_code == 400
    assert c.get("/api/conversations", params={"day": "yesterday"}, headers=h).status_code == 400
    days = c.get("/api/conversations", headers=h).json()["days"]
    r = c.get("/api/conversations", params={"day": days[0]}, headers=h)
    assert r.status_code == 200 and r.json()["day"] == days[0] and len(r.json()["conversations"]) == 1
