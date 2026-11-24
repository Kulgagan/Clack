from sidekick_brain.tts.chunker import SentenceChunker


def run(pieces):
    c = SentenceChunker()
    out = []
    for p in pieces:
        out += c.push(p)
    out += c.flush()
    return out


def test_first_chunk_needs_four_words_and_boundary():
    c = SentenceChunker()
    assert c.push("Sure, ") == []  # only 1 word before the comma
    out = c.push("open the menu, then click it.")
    assert out and out[0].text == "Sure, open the menu,"
    assert out[0].idx == 0


def test_first_chunk_at_twelve_words():
    c = SentenceChunker()
    out = c.push("one two three four five six seven eight nine ten eleven twelve thirteen")
    assert out and out[0].text.split() == "one two three four five six seven eight nine ten eleven twelve".split()


def test_later_chunks_split_on_sentences():
    out = run(["Click the blue button now. Then pick ", "Export. Finally choose PNG!"])
    assert [c.text for c in out] == ["Click the blue button now.", "Then pick Export.", "Finally choose PNG!"]
    assert [c.idx for c in out] == [0, 1, 2]


def test_decimals_and_abbreviations():
    out = run(["You need macOS 14.2 or newer, e.g. Sonoma. Version 3.5 works too."])
    texts = [c.text for c in out]
    assert texts[0] == "You need macOS 14.2 or newer,"
    assert "e.g. Sonoma." in texts[1]
    assert texts[-1] == "Version 3.5 works too."


def test_streaming_dot_waits_for_next_char():
    c = SentenceChunker()
    c.push("First you open the settings app. ")  # first chunk emitted
    assert c.push("Use version 3.") == []
    out = c.push("5 now. ")
    assert out[0].text == "Use version 3.5 now."


def test_thirty_word_cap():
    words = " ".join(f"w{i}" for i in range(70))
    out = run(["Okay, here we go now. ", words])
    later = out[1:]
    assert all(len(c.text.split()) <= 30 for c in later)
    assert sum(len(c.text.split()) for c in later) == 70


def test_pending_idx_for_tags():
    c = SentenceChunker()
    assert c.pending_idx == 0  # a tag before any text gets idx 0
    c.push("Open the Display settings now. ")
    assert c.pending_idx == 1
    c.push("Then click")
    assert c.pending_idx == 1
    c.flush()
    assert c.next_idx == 2


def test_mr_abbreviation():
    out = run(["Ask Mr. Smith about the file today. Then send it."])
    assert out[0].text.startswith("Ask Mr. Smith")
