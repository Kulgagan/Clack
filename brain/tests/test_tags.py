from clack_brain.parse.tags import (
    Tag,
    TagParser,
    Text,
    TypeBlock,
    parse_all,
    parse_tag,
    sanitize_for_speech,
    strip_tags,
)


def feed_all(chunks):
    p = TagParser()
    evs = []
    for c in chunks:
        evs += p.feed(c)
    evs += p.finish()
    return evs


def texts(evs):
    return "".join(e.text for e in evs if isinstance(e, Text))


def tags(evs):
    return [e for e in evs if isinstance(e, Tag)]


def test_tag_split_across_chunks():
    evs = feed_all(["Click ", "[PO", "INT:12,40:Save]", " the button."])
    t = tags(evs)
    assert len(t) == 1 and t[0].name == "POINT" and t[0].args == "12,40:Save"
    assert texts(evs) == "Click  the button."


def test_card_body_with_colon_and_comma():
    evs = parse_all("[CARD:Shortcut|Press Cmd+Shift+4, then drag: done]")
    p = parse_tag(tags(evs)[0])
    assert p.title == "Shortcut"
    assert p.body == "Press Cmd+Shift+4, then drag: done"


def test_malformed_numeric_dropped():
    evs = parse_all("[POINT:12:Save] [CIRCLE:1,2,3:x]")
    assert all(parse_tag(t) is None for t in tags(evs))


def test_literal_brackets_kept():
    evs = feed_all(["See note [1] and [sic", "] here."])
    assert texts(evs) == "See note [1] and [sic] here."
    assert tags(evs) == []


def test_type_block_many_chunks():
    chunks = ["Here's a draft. [TY", "PE]Hi Sam,", "\nI can make ", "Thursday.", "[/TY", "PE] Done."]
    evs = feed_all(chunks)
    blocks = [e for e in evs if isinstance(e, TypeBlock)]
    assert len(blocks) == 1
    assert blocks[0].text == "Hi Sam,\nI can make Thursday."
    assert "Hi Sam" not in texts(evs)
    assert texts(evs).strip().startswith("Here's a draft.")


def test_type_block_unclosed():
    evs = feed_all(["[TYPE]Dear team, the release", " is delayed"])
    blocks = [e for e in evs if isinstance(e, TypeBlock)]
    assert blocks and blocks[0].text == "Dear team, the release is delayed"


def test_seen_never_spoken():
    evs = feed_all(["It is on the left. ", "[SEEN:Safari showing ", "a recipe page]"])
    assert "Safari" not in texts(evs)
    assert tags(evs)[-1].name == "SEEN"


def test_think_stripped():
    evs = feed_all(["<thi", "nk>reasoning here</th", "ink>Hello there."])
    assert texts(evs) == "Hello there."


def test_lenient_spaces_and_missing_label():
    p = parse_tag(tags(parse_all("[POINT: 12 , 40 ]"))[0])
    assert p.numbers == [12, 40] and p.label == ""
    p = parse_tag(tags(parse_all("[POINT:12 40:Save]"))[0])
    assert p.numbers == [12, 40] and p.label == "Save"
    p = parse_tag(tags(parse_all("[point:5,6:x]"))[0])
    assert p.name == "POINT"


def test_box_and_decimal():
    p = parse_tag(tags(parse_all("[CIRCLE:0.1,0.2,0.5,0.6:chart]"))[0])
    assert p.numbers == [0.1, 0.2, 0.5, 0.6] and p.label == "chart"


def test_remember_forget():
    p = parse_tag(tags(parse_all("[REMEMBER:profile:Prefers short answers]"))[0])
    assert p.kind == "profile" and p.text == "Prefers short answers"
    p = parse_tag(tags(parse_all("[FORGET:volatile:the tax project]"))[0])
    assert p.kind == "volatile"


def test_ax_ref():
    p = parse_tag(tags(parse_all("[POINT:#12]"))[0])
    assert p.ax_ref == 12


def test_newline_inside_bracket_is_literal():
    evs = feed_all(["[POINT:1,2\n", "more]"])
    assert tags(evs) == []


def test_strip_tags():
    assert strip_tags("Go [POINT:1,2:x]here. [SEEN:y]") == "Go here."


def test_sanitizer():
    s = sanitize_for_speech("**Bold** text — see https://x.com/a and `code`\n- item")
    assert "—" not in s and "*" not in s and "`" not in s
    assert "the link" in s
    assert s == "Bold text, see the link and code item"


def test_xml_tool_call_parsing():
    from clack_brain.llm.engine import parse_xml_tool_calls

    text = ("I'll add that.\n<tool_call>\n<function=add_reminder>\n<parameter=title>\nCall the dentist\n</parameter>\n"
            "<parameter=due>\n2026-11-24T10:00\n</parameter>\n</function>\n</tool_call>")
    clean, calls = parse_xml_tool_calls(text)
    assert clean == "I'll add that."
    assert calls[0].name == "add_reminder"
    assert calls[0].arguments == {"title": "Call the dentist", "due": "2026-11-24T10:00"}
    _, calls = parse_xml_tool_calls("<tool_call><function=scroll><parameter=dy>-300</parameter></function></tool_call>")
    assert calls[0].arguments == {"dy": -300}


# ------------------------------------------------- which sentence a tag belongs to
from clack_brain.turn import sentence_for_tag  # noqa: E402


def test_tag_after_its_sentence_goes_with_it():
    # "The compressor squeezes the air. [POINT:...:compressor]" points during that sentence
    assert sentence_for_tag(1, (0, "The compressor squeezes the air."), "", "POINT", "compressor", set()) == 0


def test_tag_with_next_sentence_started_stays_there():
    assert sentence_for_tag(1, (0, "The compressor squeezes the air."), "Then it", "POINT", "compressor", set()) == 1


def test_label_not_in_previous_sentence_stays_on_next():
    assert sentence_for_tag(1, (0, "Air comes in at the front."), "", "POINT", "compressor", set()) == 1


def test_walkthrough_point_naming_next_part_is_not_pulled_back():
    # "[POINT A] Air enters the intake and goes to the compressor. [POINT B] The compressor..."
    # sentence 0 already points at the intake, so the compressor point waits for sentence 1
    last = (0, "Air enters the intake and goes to the compressor.")
    assert sentence_for_tag(1, last, "", "POINT", "compressor", {0}) == 1


def test_non_point_tag_still_attaches_when_sentence_has_a_point():
    last = (0, "Air enters the intake and goes to the compressor.")
    assert sentence_for_tag(1, last, "", "CIRCLE", "compressor", {0}) == 0


def test_first_tag_and_unlabelled_tag_use_pending_sentence():
    assert sentence_for_tag(0, None, "", "POINT", "intake", set()) == 0
    assert sentence_for_tag(2, (1, "Click Export."), "", "POINT", "", set()) == 2


# ------------------------------------------------------ labels standing in for words
import re  # noqa: E402

import pytest  # noqa: E402

from clack_brain.parse.tags import LABEL_TAGS, InlineLabels  # noqa: E402


def spoken(reply: str, piece: int) -> str:
    """What turn.py would speak: tags out, a tag's label in where the tag stands in for the words."""
    parser, labels, out = TagParser(), InlineLabels(), []

    def take(evs):
        for ev in evs:
            if isinstance(ev, Text):
                out.append(labels.text(ev.text))
            elif isinstance(ev, Tag) and ev.name in LABEL_TAGS:
                p = parse_tag(ev)
                out.append(labels.flush())
                out.append(labels.tag(p.label, "".join(out)))

    for i in range(0, len(reply), piece):
        take(parser.feed(reply[i:i + piece]))
    take(parser.finish())
    out.append(labels.flush())
    return sanitize_for_speech("".join(out))


CASES = [
    # the tag was the words: its label is spoken there
    ("Notice the [POINT:1,2:linear line] going up.", "Notice the linear line going up."),
    ("Next, that gas goes to the [POINT:406,207:Compressor], where it gets squeezed.",
     "Next, that gas goes to the Compressor, where it gets squeezed."),
    ("It starts with the [POINT:139,567:Evaporator] which is the outdoor coil.",
     "It starts with the Evaporator which is the outdoor coil."),
    ("Then it flows down to the [POINT:497,624:Expansion valve]. There, the pressure drops.",
     "Then it flows down to the Expansion valve. There, the pressure drops."),
    ("It feeds into the [POINT:138,425:Evaporator (outdoor coil)]. Here, it warms up.",
     "It feeds into the Evaporator (outdoor coil). Here, it warms up."),
    ("[POINT:1,2:The compressor] squeezes the gas.", "The compressor squeezes the gas."),
    ("The key part is [POINT:1,2:the slope].", "The key part is the slope."),
    ("Click [POINT:1,2:Export] to save it.", "Click Export to save it."),
    ("Heat moves between the [POINT:1,2:evaporator] and the [POINT:3,4:condenser].",
     "Heat moves between the evaporator and the condenser."),
    ("Look at the [CIRCLE:1,2,3,4:steep part]", "Look at the steep part"),
    # the words are there already: nothing is added
    ("Notice [POINT:1,2:linear line] the linear line going up.", "Notice the linear line going up."),
    ("Notice the [POINT:1,2:linear line] linear line going up.", "Notice the linear line going up."),
    ("[POINT:605,328:Condenser] This is where the heat goes.", "This is where the heat goes."),
    ("It arrives here from the compressor [POINT:419,222:Compressor].", "It arrives here from the compressor."),
    ("[POINT:587,386:Inside your home] Inside your home, it warms the air.", "Inside your home, it warms the air."),
    ("The compressor squeezes the air. [POINT:1,2:Compressor] Then it moves on.",
     "The compressor squeezes the air. Then it moves on."),
    ("This is [POINT:1,2:Condenser] where it gets hot.", "This is where it gets hot."),
    ("It reaches the outdoor coil [POINT:1,2:Evaporator (outdoor coil)].", "It reaches the outdoor coil."),
    ("Both [POINT:1,2:Compressor] compressors run.", "Both compressors run."),
    ("Open the menu. [HIGHLIGHT:1,2,3,4] It has three items.", "Open the menu. It has three items."),
    ("It curves sharply upward later on [POINT:868,205:exponential line].", "It curves sharply upward later on."),
    ("As you can see [POINT:1,2:linear line], it rises steadily.", "As you can see, it rises steadily."),
    ("First, we start with [POINT:428,536,428,609:Expansion valve] where it gets cold.",
     "First, we start with Expansion valve where it gets cold."),
    ("Then it goes to the [POINT:12,34,56].", "Then it goes to the."),
    ("The gas cools in [POINT:1,2:the condenser].", "The gas cools in the condenser."),
    ("Then it falls as [FOCUS:Rain].", "Then it falls as Rain."),
    ("Just as [FOCUS:Rain], it starts again.", "Just as, it starts again."),
]


@pytest.mark.parametrize("piece", [1, 3, 7])
@pytest.mark.parametrize("reply,expected", CASES)
def test_pointed_thing_is_spoken(reply, expected, piece):
    assert spoken(reply, piece) == expected


def test_point_written_as_a_box_points_at_its_centre():
    p = parse_tag(Tag("POINT", "428,536,428,610:Expansion valve", ""))
    assert p.numbers == [428, 573] and p.label == "Expansion valve"
    p = parse_tag(Tag("POINT", "500,300:Export", ""))
    assert p.numbers == [500, 300] and p.label == "Export"
