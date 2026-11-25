from clack_brain.tts.chunker import SentenceChunker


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


def test_first_chunk_without_punctuation_waits_for_a_natural_break():
    c = SentenceChunker()
    # 12 words used to be cut here, mid-clause ("...where water moves around our" / "planet")
    assert c.push("The water cycle is a continuous process where water moves around our planet ") == []
    out = c.push("and it never stops ")
    assert out and out[0].text == "The water cycle is a continuous process where water moves around our planet"
    c = SentenceChunker()
    out = c.push(" ".join(f"w{i}" for i in range(30)) + " ")
    assert out and len(out[0].text.split()) == 24  # the hard cap, only for a run with no break at all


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


def test_long_sentence_cut_at_its_last_comma_else_before_a_joining_word():
    long = ("The compressor squeezes the refrigerant into a hot gas, which then flows through the coil inside "
            "your home where it gives off its heat to the air that the fan blows into the rooms and keeps "
            "going until the house is warm. Done.")
    out = run(["Okay, here we go now. ", long])
    assert out[1].text == "The compressor squeezes the refrigerant into a hot gas,"
    assert out[2].text.startswith("which then flows") and out[2].text.endswith("and keeps going")
    assert out[3].text == "until the house is warm."  # the rest was still long: cut before "until"
    nopunct = ("the fan blows the warm air into every room of the house for as long as the thermostat asks for "
               "heat and the outdoor unit keeps pulling warmth out of the cold air outside the walls of the home")
    out = run(["Okay, here we go now. ", nopunct + ". Done."])
    assert out[1].text.endswith("asks for heat") and out[2].text.startswith("and the outdoor unit")


def test_hard_cap_when_there_is_no_break_at_all():
    words = " ".join(f"w{i}" for i in range(110))
    out = run(["Okay, here we go now. ", words])
    later = out[1:]
    assert all(len(c.text.split()) <= 48 for c in later)
    assert sum(len(c.text.split()) for c in later) == 110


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
