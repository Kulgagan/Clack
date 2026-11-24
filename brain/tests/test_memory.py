from datetime import date

from sidekick_brain.memory.store import ANSWER_STYLE_HEADING, VOLATILE_CAP, MemoryStore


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
