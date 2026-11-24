from sidekick_brain.dictation.guards import check_cleanup, choose, finalize
from sidekick_brain.dictation.vocab import Dictionary, learn_from_edit


def test_wrapper_rejected():
    ok, reason = check_cleanup("um send it to sam tomorrow", "Here is the cleaned text: Send it to Sam tomorrow.")
    assert not ok


def test_sure_wrapper_rejected():
    ok, reason = check_cleanup("send it now", "Sure! Send it now.")
    assert not ok and reason == "wrapper"


def test_quoted_rejected():
    ok, reason = check_cleanup("send it to sam tomorrow", '"Send it to Sam tomorrow."')
    assert not ok and reason == "quoted"


def test_length_bounds():
    raw = "can you um send the report to the team by friday"
    assert check_cleanup(raw, "Can you send the report to the team by Friday?")[0]
    assert not check_cleanup(raw, "Send it.")[0]  # too short
    assert not check_cleanup(raw, "Can you send the quarterly sales report to the whole engineering team by Friday afternoon?")[0]


def test_newline_and_tags_rejected():
    assert not check_cleanup("hello there friend", "Hello there,\nfriend.")[0]
    assert not check_cleanup("hello there friend", "<p>Hello there friend.</p>")[0]
    assert not check_cleanup("hello there friend", "[Hello] there friend.")[0]


def test_finalize_collapses_newlines_and_em_dash():
    assert finalize("rm -rf build\nls\r\n") == "rm -rf build ls"
    assert finalize("wait — really") == "wait, really"
    assert finalize("a\x07b") == "ab"
    assert finalize("Dear Sam,\nThanks.", allow_newlines=True) == "Dear Sam,\nThanks."


def test_choose_falls_back_to_raw():
    text, used, _ = choose("um hello world again", "Sure, here you go: Hello world again.")
    assert not used and text == "Hello world again"


def test_diff_to_vocab_entries():
    common = frozenset(["ask", "about", "it", "the", "deploy", "to"])
    pairs = learn_from_edit("Ask shivon about it.", "Ask Siobhan about it.", common)
    assert pairs == [("shivon", "Siobhan")]
    # case-only change ignored
    assert learn_from_edit("ask siobhan", "Ask Siobhan", common) == []
    # common word replacement ignored
    assert learn_from_edit("deploy to it", "deploy to the", common) == []


def test_dictionary_apply(tmp_path):
    d = Dictionary(tmp_path / "dictionary.json")
    d.add("shivon", "Siobhan")
    assert d.apply("tell Shivon and SHIVON hi") == "tell Siobhan and Siobhan hi"
    assert d.prompt_words() == ["Siobhan"]
    d2 = Dictionary(tmp_path / "dictionary.json")
    assert d2.find("Siobhan").heard_as == ["shivon"]


def test_drop_fillers():
    from sidekick_brain.dictation.guards import drop_fillers

    assert drop_fillers("Um, so I think we should go.") == "So I think we should go."
    assert drop_fillers("The numbers look um better. Uh, thanks.") == "The numbers look better. Thanks."
    assert drop_fillers("Umbrella and Uber stay.") == "Umbrella and Uber stay."


def test_drop_fillers_leaves_other_text():
    from sidekick_brain.dictation.guards import drop_fillers

    assert drop_fillers("see e.g. this and i.e. that") == "see e.g. this and i.e. that"
