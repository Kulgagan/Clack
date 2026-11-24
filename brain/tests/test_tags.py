from sidekick_brain.parse.tags import (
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
    from sidekick_brain.llm.engine import parse_xml_tool_calls

    text = ("I'll add that.\n<tool_call>\n<function=add_reminder>\n<parameter=title>\nCall the dentist\n</parameter>\n"
            "<parameter=due>\n2026-11-24T10:00\n</parameter>\n</function>\n</tool_call>")
    clean, calls = parse_xml_tool_calls(text)
    assert clean == "I'll add that."
    assert calls[0].name == "add_reminder"
    assert calls[0].arguments == {"title": "Call the dentist", "due": "2026-11-24T10:00"}
    _, calls = parse_xml_tool_calls("<tool_call><function=scroll><parameter=dy>-300</parameter></function></tool_call>")
    assert calls[0].arguments == {"dy": -300}
