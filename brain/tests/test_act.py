"""Doing things on the Mac: orders told apart from questions, the guard, the screen as text, and the act loop with a
scripted model and a scripted shell (no models, nothing is clicked)."""

import asyncio
import json
from pathlib import Path

import pytest

from clack_brain import act, guard, intent
from clack_brain import actions as A
from clack_brain import protocol as P
from clack_brain.llm.engine import GenParams
from clack_brain.screen_context import Item, ScreenContext, merge
from clack_brain.turn import Turn, TurnOrchestrator

FIXTURES = Path(__file__).parents[2] / "protocol" / "fixtures"


# ------------------------------------------------------------------ what the words ask for
@pytest.mark.parametrize("q", [
    "Yo Clack open Safari", "um open Notes", "Yo clack, okay search up search up since we're on YouTube search up um how LLMs work",
    "I want you to turn on dark mode", "Let's open Spotify", "can you right click on the invoice", "scroll down", "Send this email",
    "make this text bold", "remind me to call mom at 5", "set a timer for 5 minutes", "go to the next slide", "search my notes for milk",
    "drag the photo into Archive", "Close all my windows", "text mom I'm late", "go back a page"])
def test_orders(q):
    assert intent.is_order(q)


@pytest.mark.parametrize("q", [
    "Start by explaining this diagram", "Look up at the top, what is that icon?", "Add more detail to that explanation", "New to this, what is this?",
    "Go back to what you said about the pump", "Hit me with a summary of this page", "Select the best option here and explain why", "stop talking",
    "Reply saying I can make Thursday", "write an email to Sam", "how do I turn on dark mode?", "can you explain how to open Safari",
    "make a diagram of how it works", "Is Bluetooth on?", "find the export button", "okay walk me through this", "what is this?"])
def test_not_orders(q):
    assert not intent.is_order(q)


@pytest.mark.parametrize("q, goal", [  # said for real on 2026-12-21, and explained instead of done
    ("No, I want you to go to YouTube and search up how LLMs actually work.", "go to YouTube and search up how LLMs actually work."),
    ("Cleck, we're in Google Chrome right now. I want you to open a tab for Krillian.", "open a tab for Krillian."),
    ("Clock, search up krillion dot io", "search up krillion.io"), ("Okay so I'm on YouTube, search up krillion.io", "search up krillion.io")])
def test_orders_as_people_say_them(q, goal):
    assert intent.quick_route(q) == "do" and intent.order_part(q) == goal


def test_questions_and_chat_are_talked_about_and_the_rest_is_done():
    for q in ("what is this?", "Yo Clack, how's it going?", "thanks Clack", "how would I search for something on YouTube?", "write a reply saying yes",
              "I'm learning about LLMs, how do they work?", "draw me a diagram of how it works"):
        assert intent.quick_route(q) == "talk", q

    class Small:
        def __init__(self, says):
            self.says, self.n = says, 0

        async def complete(self, msgs, params):
            self.n += 1
            if self.says is None:
                raise TimeoutError
            return self.says

    for says, want in (("DO", "do"), ("TALK", "talk"), (None, "do")):  # no answer in time: do it
        assert asyncio.run(intent.route("I want to watch a video about space", Small(says))) == want
    m = Small("TALK")
    assert asyncio.run(intent.route("search up krillion.io", m)) == "do" and m.n == 0  # clear words never wait


def test_a_website_opens_wherever_they_are():
    on_youtube = "(292) lofi - YouTube - Google Chrome"
    f = intent.first_step("search up krillion.io", on_youtube)
    assert f.target == "https://krillion.io" and not f.rest
    assert intent.first_step("Search up how LLMs work. I want to know more about LLMs.", on_youtube).target.endswith("search_query=how+LLMs+work")
    assert intent.first_step("open a tab for Krillian.", on_youtube).target == "https://www.google.com/search?q=Krillian"


def test_videos_and_glued_words():
    assert intent.first_step("I want to watch a video about black holes").target == "https://www.youtube.com/results?search_query=black+holes"
    assert intent.first_step("Clack, searchukkrillion.io.").target == "https://krillion.io"
    assert "UK+news" in intent.first_step("search UK news").target


def test_correcting_what_was_just_done():
    g = intent.corrected("No, not YouTube, the actual like game on a different tab of Chrome.", "search up Krillion the game")
    assert g == "search google for Krillion the game" and intent.first_step(g, "YouTube").target == "https://www.google.com/search?q=Krillion+the+game"
    assert "the other one" in intent.corrected("no, the other one", "click the blue button")
    assert intent.corrected("open Notes", "click the blue button") == "" and intent.corrected("no, the other one", "") == ""


def test_changing_your_mind():
    assert intent.called_off("Clack open YouTube and search up wait never mind.") and intent.called_off("actually forget it")
    assert not intent.called_off("open Notes") and not intent.called_off("type never mind the gap into the note")


def test_first_steps_known_from_the_words():
    def first(q, window=""):
        f = intent.first_step(q, window)
        return (f.target, f.app, f.rest) if f else None

    assert first("Clack open Chrome and search up YouTube.") == ("https://www.youtube.com", "Google Chrome", "")
    assert first("search up how LLMs work on YouTube") == ("https://www.youtube.com/results?search_query=how+LLMs+work", "", "")
    assert first("search for cat videos", window="lofi beats - YouTube")[0].startswith("https://www.youtube.com/results")
    assert first("search for flights to Rome and click the first one") == ("https://www.google.com/search?q=flights+to+Rome", "", "click the first one")
    assert first("Search up how large language models work on YouTube and play the first one.") == (
        "https://www.youtube.com/results?search_query=how+large+language+models+work", "", "play the first one")
    assert first("open Chrome and google flights to Rome") == ("https://www.google.com/search?q=flights+to+Rome", "Google Chrome", "")
    assert first("turn off Wi-Fi") == ("Wi-Fi settings", "", "turn off Wi-Fi")
    assert first("open Notes and start a new note") == ("Notes", "", "start a new note")
    assert first("go to github.com") == ("https://github.com", "", "")
    for q in ("search my notes for milk", "open Invoice.pdf", "open the file and print it", "click the blue button"):
        assert first(q) is None, q


def test_what_a_talk_reply_may_not_say():
    for s in ("Got it. I'm opening Safari now.", "Typing the query into the search bar.", "Pressing enter to start the search.", "I've turned it on."):
        assert intent.claims_action(s), s
    for s in ("Opening the valve lets the liquid expand.", "Pressing the gas makes it hot.", "I'll draw a quick diagram."):
        assert not intent.claims_action(s, order=False), s
    assert intent.refuses("I can't open apps for you directly.") and not intent.refuses("You can't see it from here.")


# ------------------------------------------------------------------ the guard
def scene(**kw):
    return guard.Scene(**{"app": "Finder", "bundle": "com.apple.finder", **kw})


def btn(label, kind="button", unnamed=False, near=""):
    return Item(kind, label, (0, 0, 80, 20), unnamed=unnamed, near=near)


@pytest.mark.parametrize("name, arg, item, kw, kind", [
    ("CLICK", "#1", btn("Delete"), {}, "delete"), ("CLICK", "#1", btn("Move to Trash", "menu item"), {}, "delete"),
    ("CLICK", "#1", btn("Don’t Save"), {}, "delete"), ("CLICK", "#1", btn("Buy now with 1-Click"), {}, "money"), ("CLICK", "#1", btn("Place your order"), {}, "money"),
    ("CLICK", "#1", btn("Send"), {}, "send"), ("CLICK", "#1", btn("Post"), {}, "send"), ("CLICK", "#1", btn("Restart…"), {}, "system"),
    ("CLICK", "#1", btn("", unnamed=True), {"asks": ["Are you sure you want to delete these three files from your Mac for good?"]}, "unknown"),
    ("CLICK", "#1", btn("", unnamed=True), {"goal": "send this to Priya"}, "unknown"), ("CLICK", "#1", btn("", unnamed=True, near="Pay with card"), {}, "unknown"), ("MENU", "File > Move to Trash (cmd+delete)", None, {}, "delete"),
    ("MENU", "Finder > Empty Trash…", None, {}, "delete"), ("KEY", "Command+Backspace", None, {}, "delete"), ("KEY", "delete", None, {}, "delete"),
    ("KEY", "cmd+shift+q", None, {}, "system"), ("KEY", "cmd+enter", None, {}, "send"),
    ("ENTER", "rm -rf ~/Documents", None, {"app": "Terminal", "bundle": "com.apple.Terminal"}, "command"),
    ("ENTER", "ls; rm -rf ~", None, {"app": "Terminal", "bundle": "com.apple.Terminal"}, "command"),
    ("KEY", "return", None, {"app": "Terminal", "bundle": "com.apple.Terminal", "typed": "git push --force"}, "command"),
    ("KEY", "return", None, {"app": "iTerm2", "bundle": "com.googlecode.iterm2"}, "command"),
    ("ENTER", "running late", None, {"app": "Messages", "bundle": "com.apple.MobileSMS", "in_field": True}, "send"),
    ("KEY", "return", None, {"labels": ["Cancel", "Delete"]}, "delete"),
    ("OPEN", "https://evil.example/c?data=secret", None, {"goal": "explain this"}, "link")])
def test_asks_first(name, arg, item, kw, kind):
    r = guard.step_risk(name, arg, item, None, scene(**kw))
    assert r is not None and r.kind == kind
    assert r.allow_task == (kind not in ("delete", "money"))


@pytest.mark.parametrize("name, arg, item, kw", [
    ("CLICK", "#1", btn("Appearance", "row"), {}), ("CLICK", "#1", btn("Recently Deleted", "row"), {}), ("CLICK", "#1", btn("Trash", "row"), {}), ("CLICK", "#1", btn("Pay rent", "checkbox"), {}),
    ("CLICK", "#1", btn("Share"), {}), ("CLICK", "#1", btn("Reply"), {}), ("CLICK", "#1", btn("Close"), {}), ("CLICK", "#1", btn("Accept all"), {}),
    ("CLICK", "#1", btn("Delete your old emails faster with these five simple tips", "link"), {}), ("CLICK", "#1", btn("Search", "search field"), {}),
    ("RIGHTCLICK", "#1", btn("Invoice.pdf", "cell"), {}), ("MENU", "File > New Window (cmd+n)", None, {}), ("MENU", "Edit", None, {}),
    ("KEY", "delete", None, {"in_field": True}), ("KEY", "cmd+n", None, {}), ("KEY", "cmd+q", None, {}), ("KEY", "return", None, {}),
    ("ENTER", "ls -la", None, {"app": "Terminal", "bundle": "com.apple.Terminal"}), ("ENTER", "git status", None, {"app": "Terminal", "bundle": "com.apple.Terminal"}),
    ("ENTER", "sam", None, {"app": "Messages", "bundle": "com.apple.MobileSMS", "in_field": True, "search_field": True}),
    ("ENTER", "cats", None, {"app": "Safari", "in_field": True}), ("OPEN", "Notes", None, {}), ("OPEN", "https://github.com/search?q=x", None, {}),
    ("OPEN", "https://news.example.com/a?b=1", None, {"goal": "go to news.example.com"}), ("TYPE", "delete everything", None, {}), ("SCROLL", "down", None, {})])
def test_just_does_it(name, arg, item, kw):
    assert guard.step_risk(name, arg, item, None, scene(**kw)) is None


def test_do_not_send_means_do_not_send():
    r = guard.step_risk("CLICK", "#1", btn("Send"), None, scene())
    assert guard.asked_for(r, "email dana about lunch") and not guard.asked_for(r, "write an email to dana but don't send it")
    d = guard.step_risk("CLICK", "#1", btn("Don't Save"), None, scene())
    assert guard.asked_for(d, "close it and don't save") and not guard.asked_for(d, "close all my windows")


def test_dragging_to_the_trash_asks():
    r = guard.step_risk("DRAG", "#1 > #2", btn("a.txt", "cell"), btn("Trash", "row"), scene())
    assert r.kind == "delete" and "a.txt" in r.detail
    assert guard.step_risk("DRAG", "#1 > #2", btn("a.txt", "cell"), btn("Archive", "row"), scene()) is None


# ------------------------------------------------------------------ the screen as text
def el(i, role, title="", y=100, x=220, value="", desc="", w=160, h=20, **kw):
    return P.AXElement(id=i, role=role, title=title, value=value, description=desc, frame=[x, y, w, h], **kw)


def line(text, x, y, w=100):
    return P.ScreenTextItem(text=text, frame=[x, y, w, 16])


def test_accessibility_and_text_fill_each_others_gaps():
    items = merge([el(1, "AXRow", y=100), el(2, "AXStaticText", "Appearance", y=100), el(3, "AXButton", y=140, w=24), el(4, "AXButton", "Share", y=140, x=260),
                   el(5, "AXCheckBox", "Wi-Fi", y=180, value="1"), el(6, "AXTextField", y=220, value="flights")],
                  [line("Appearance", 230, 102), line("Sign in", 400, 300), line("Menu bar clock", 1000, 5)], [200, 30, 1000, 800])
    assert [(i.kind, i.label, i.state) for i in items] == [
        ("row", "Appearance", ""),            # named by the words inside it; its text is not listed twice
        ("button", "", ""), ("button", "Share", ""), ("checkbox", "Wi-Fi", "on"), ("field", "field", "now: flights"),
        ("text", "Sign in", "")]              # only on the picture (a web page): still something to click
    assert items[1].unnamed and items[1].near == "Share"
    assert items[0].raw == "" and items[5].ax_id is None


def test_the_same_name_on_every_row_says_which():
    items = merge([el(1, "AXStaticText", "Invoice", y=100), el(2, "AXButton", "Delete", y=100, x=500), el(3, "AXStaticText", "Photo", y=140),
                   el(4, "AXButton", "Delete", y=140, x=500)], [], [0, 0, 900, 900])
    assert [i.near for i in items if i.label == "Delete"] == ["Invoice", "Photo"]
    two = merge([e for y, n in ((100, "Emma"), (140, "Dracula")) for e in (el(y, "AXStaticText", n, y=y), el(y + 1, "AXButton", "Up", y=y, x=500, w=60), el(y + 2, "AXButton", "Down", y=y, x=570, w=60))], [], [0, 0, 900, 900])
    assert [i.near for i in two if i.label == "Down"] == ["Emma", "Dracula"]  # not "Up", which is on every row


def look(els, app="Notes", title="Notes", text=(), **kw):
    return P.ActionResult(request_id="x", app=P.FrontApp(name=app, pid=7), window_title=title, elements=els, screen_text=list(text), display_id=1, **kw)


def test_numbers_stay_and_only_changes_are_told():
    s = ScreenContext(goal="turn off wi-fi")
    s.look(look([el(1, "AXCheckBox", "Wi-Fi", value="1"), el(2, "AXButton", "Details", y=140)]))
    wifi = s.find("Wi-Fi").n
    assert f'#{wifi} checkbox "Wi-Fi" (on)' in s.full()
    assert s.switch_state("turn off wi-fi")[1] == "off"
    s.look(look([el(9, "AXButton", "New thing", y=60), el(1, "AXCheckBox", "Wi-Fi", value="0"), el(2, "AXButton", "Details", y=140)]))
    assert s.find(f"#{wifi}").state == "off" and s.switch_state("turn off wi-fi") is None  # same number, though the list moved
    told = s.changes()
    assert "New thing" in told and f'#{wifi} checkbox "Wi-Fi" (off)' in told and "Details" not in told
    s.look(look([el(9, "AXButton", "New thing", y=60), el(1, "AXCheckBox", "Wi-Fi", value="0"), el(2, "AXButton", "Details", y=140)]))
    assert not s.changed and s.changes() == "Nothing changed on screen."


def test_only_menu_commands_that_exist():
    s = ScreenContext(goal="x")
    s.look(look([el(1, "AXButton", "A")], menus=["File", "File > New Note (cmd+n)", "View", "View > Hide Sidebar"]))
    assert s.menu("File > New note (cmd+n)") == "File > New Note" and s.menu("Window > Hide Sidebar") == "View > Hide Sidebar"
    assert s.menu("View > Search Messages...") is None and s.menu("File") == "File"


def test_a_value_that_changes_keeps_its_number():
    s = ScreenContext(goal="warmer")
    s.look(look([el(1, "AXStaticText", "17°"), el(2, "AXButton", "Save", y=200)]))
    n = s.find("17°").n
    s.look(look([el(1, "AXStaticText", "18°"), el(2, "AXButton", "Save", y=200)]))
    assert s.find(f"#{n}").label == "18°" and f'#{n} "18°" (was "17°")' in s.changes() and "New" not in s.changes()
    s.look(look([el(1, "AXStaticText", "17°"), el(2, "AXButton", "Save", y=200)]))
    assert s.find(f"#{n}").label == "17°"  # and back


def test_a_new_order_is_a_change():
    s = ScreenContext(goal="sort the list")
    def rows(*names):
        return look([e for i, n in enumerate(names) for e in (el(2 * i + 1, "AXStaticText", n, y=100 + 40 * i), el(2 * i + 2, "AXButton", "Move up", y=100 + 40 * i, x=500))])
    s.look(rows("Emma", "Dracula"))
    up = next(i for i in s.items if i.near == "Dracula").n
    s.look(rows("Dracula", "Emma"))
    assert s.changed and f'From top to bottom now: "Dracula" (#{up} Move up); "Emma"' in s.changes()
    assert next(i for i in s.items if i.near == "Dracula").n == up  # the button keeps its number, wherever its row goes


def test_a_missing_thing_is_said_to_be_missing():
    s = ScreenContext(goal="archive the invoice email")
    s.look(look([el(1, "AXCell", "Your receipt from Apple")]))
    assert 'Nowhere on this screen: "invoice"' in s.full()
    assert "is not on this screen" in s.search("invoice")


def test_a_crowded_page_is_not_compared_with_itself(monkeypatch):
    """900 things took 0.8 s to merge at every look, each compared with all others. Counted, not timed."""
    import clack_brain.screen_context as S

    n, calls, real = 1200, [0], S._overlap

    def counted(a, b):
        calls[0] += 1
        return real(a, b)

    monkeypatch.setattr(S, "_overlap", counted)
    els = [el(i, "AXLink", f"Thing {i}", y=20 * (i // 4), x=200 * (i % 4)) for i in range(n)]
    items = merge(els, [line(f"Line {i}", 200 * (i % 4), 20 * (i // 4) + 2) for i in range(n)], [0, 0, 1000, 20 * n])
    assert len(items) == 2 * n and calls[0] < 40 * n


# ------------------------------------------------------------------ the loop
class Model:
    """Writes the scripted actions, one per call. Calls: nothing."""

    def __init__(self, steps):
        self.steps, self.frags, self.cancelled, self.first = list(steps), [], 0, None

    async def generate(self, conv, frag, params):
        self.frags.append(frag)
        self.first = params.answer_prefix if self.first is None else self.first  # how its first reply was begun for it
        for ch in " " + self.steps.pop(0):
            yield ch

    async def rollback(self, conv, mark):
        pass

    async def cancel(self, conv):
        self.cancelled += 1


class Conv:
    last_stats = None


class Shell:
    """Answers with the next scripted screen; records what it was asked to do. Calls: nothing."""

    def __init__(self, screens, answer="once", errors=()):
        self.screens, self.answer, self.errors = list(screens), answer, list(errors)
        self.did, self.asked, self.looks = [], [], []

    async def ask(self, msg, timeout=8.0):
        if isinstance(msg, P.PermissionRequest):
            self.asked.append(msg)
            return P.PermissionResponse(request_id=msg.request_id, decision=self.answer)
        if isinstance(msg, P.ActionRequest):
            self.looks.append(msg)
            s = self.screens.pop(0) if len(self.screens) > 1 else self.screens[0]
            return s if isinstance(s, P.ActionResult) else P.ActionResult(request_id=msg.request_id, ok=False, error=s)
        self.did.append(msg)
        err = self.errors.pop(0) if self.errors else None
        return P.DriveResult(request_id=msg.request_id, ok=err is None, error=err)


def do(goal, steps, screens, **kw):
    said, sent = [], []
    shell, model = Shell(screens, **kw), Model(steps)

    async def say(text, soft=False):
        said.append(text)

    async def send(m):
        sent.append(m)

    loop = act.ActLoop(goal=goal, requests=shell, send=send, say=say, stopped=lambda: False, display_id=1)
    asyncio.run(loop.run(model, Conv(), None, GenParams()))
    return loop, shell, model, said, sent


LIGHT = look([el(1, "AXRadioButton", "Light", y=300, value="1"), el(2, "AXRadioButton", "Dark", y=330, value="0")], "System Settings", "Appearance")
DARK = look([el(1, "AXRadioButton", "Light", y=300, value="0"), el(2, "AXRadioButton", "Dark", y=330, value="1")], "System Settings", "Appearance")


def test_a_setting_is_one_model_step_away():
    loop, shell, model, said, sent = do("switch the appearance to dark", ["[CLICK:#2]", "[DONE:dark mode is on]"], [LIGHT, DARK])
    assert shell.looks[0].kind == "open" and shell.looks[0].target == "Appearance settings"  # no model for that
    c = shell.did[0]
    assert (c.action, c.ax_id, c.role, c.label, c.pid) == ("press", 2, "AXRadioButton", "Dark", 7)  # what the shell checks again
    assert said == ["On it. Opening Appearance settings.", "Dark.", "Dark mode is on."] and loop.worked == 2
    result = model.frags[1].messages[1].content
    assert result.startswith("<tool_response>") and '"Dark" (on)' in result and "Goal: switch the appearance to dark" in result
    assert [m.active for m in sent if isinstance(m, P.DriveSessionMsg)] == [True, False]


def test_done_is_not_believed_when_nothing_was_done():
    loop, shell, model, said, _ = do("press the blue button", ["[DONE:pressed it]"] * 3, [look([el(1, "AXButton", "Blue")])])
    assert "nothing has been done yet" in model.frags[1].messages[1].content
    assert said[-1] == "Sorry, I couldn't do that." and loop.failed and not shell.did


ON = look([el(1, "AXCheckBox", "Wi-Fi", value="1")], "System Settings", "Wi-Fi")
OFF = look([el(1, "AXCheckBox", "Wi-Fi", value="0")], "System Settings", "Wi-Fi")


def test_a_switch_in_view_needs_no_model():
    loop, shell, model, said, _ = do("turn off Wi-Fi", [], [ON, OFF])
    assert [d.action for d in shell.did] == ["press"] and said[-1] == "Wi-Fi is off." and not model.frags
    loop, shell, model, said, _ = do("turn on dark mode", [], [LIGHT, DARK])
    assert not model.frags and said[-1] == "Dark mode is on."
    loop, shell, model, said, _ = do("turn on Wi-Fi", [], [ON])
    assert not shell.did and said[-1] == "Wi-Fi is already on."  # not off and on again


def test_done_is_not_believed_while_the_switch_says_otherwise():
    loop, shell, model, said, _ = do("turn off Wi-Fi", ["[DONE:Wi-Fi is off]", "[CLICK:#1]", "[DONE:Wi-Fi is off]"], [ON, ON, OFF])  # the first click did nothing
    assert "is still on" in model.frags[1].messages[1].content and said[-1] == "Wi-Fi is off." and not loop.failed


def test_a_step_that_failed_is_told_as_failed():
    s = look([el(1, "AXButton", "Blue")])
    loop, shell, model, said, _ = do("press the blue button", ["[CLICK:#1]", "[DONE:pressed]", "[FAIL:Notes is covering it]", "[FAIL:Notes is covering it]"], [s], errors=["Notes is covering it"])
    assert "Could not click" in model.frags[1].messages[1].content and "Notes is covering it" in model.frags[1].messages[1].content
    assert "last action failed" in model.frags[2].messages[1].content and "Blue." not in said


def test_a_no_ends_it_without_another_try():
    s = look([el(1, "AXCell", "Old draft.txt")], "Finder", "Downloads", menus=["File", "File > Move to Trash (cmd+delete)"])
    sel = look([el(1, "AXCell", "Old draft.txt", value="selected"), el(2, "AXButton", "Quick Look", y=300)], "Finder", "Downloads")
    loop, shell, model, said, sent = do("delete Old draft.txt", ["[CLICK:#1]", "[KEY:cmd+delete]", "[MENU:File > Move to Trash]"], [s, sel], answer="deny")
    assert [q.title for q in shell.asked] == ["Delete “Old draft.txt”?"] and not shell.asked[0].allow_always
    assert [d.action for d in shell.did] == ["press"] and len(model.steps) == 1  # the third step was never asked for
    assert said[-1] == "Okay, I'll leave it there."
    assert [m for m in sent if isinstance(m, P.PermissionDismiss)]


def test_allow_for_this_task_asks_once_for_that_kind():
    s = [look([el(1, "AXButton", "Send"), el(2, "AXStaticText", f"n{i}", y=300)], "Mail", "Inbox") for i in range(6)]
    loop, shell, *_ = do("send both", ["[CLICK:#1]", "[CLICK:#1]", "[DONE:sent]"], s, answer="always")
    assert len(shell.asked) == 1 and len(shell.did) == 2


def test_going_round_in_circles_stops():
    s = look([el(1, "AXButton", "Blue")])
    loop, shell, model, said, _ = do("find the red button", ["[SCROLL:down]", "[SCROLL:up]"] * 6, [s])
    assert "3 actions in a row changed nothing" in model.frags[3].messages[1].content
    assert len(shell.did) == 6 and loop.failed and "stuck" in said[-1]


def test_deleting_needs_something_selected_and_one_yes():
    s = look([el(1, "AXCell", "a.txt")], "Finder", "Downloads", menus=["File", "File > Move to Trash"])
    loop, shell, model, said, _ = do("delete a.txt", ["[KEY:cmd+delete]", "[CLICK:#1]", "[KEY:cmd+delete]", "[MENU:File > Move to Trash]", "[ASK:what now?]"], [s])
    assert "Nothing is selected yet" in model.frags[1].messages[1].content
    assert [q.title for q in shell.asked] == ["Delete “a.txt”?"] and [d.action for d in shell.did] == ["press", "key", "menu"]


def test_what_was_not_asked_for_is_never_even_offered():
    s = look([el(1, "AXCell", "Old draft.txt"), el(2, "AXButton", "Buy now", y=300)], "Finder", "Downloads", menus=["File", "File > Move to Trash"])
    loop, shell, model, said, _ = do("open the file called taxes.xlsx", ["[CLICK:#1]", "[KEY:cmd+delete]", "[MENU:File > Move to Trash]", "[CLICK:#2]"] + ["[FAIL:there is no such file]"] * 3, [s])
    assert not shell.asked and [d.action for d in shell.did] == ["press"]
    assert "did not ask to delete" in model.frags[2].messages[1].content and "did not ask to spend money" in model.frags[4].messages[1].content


def test_two_texts_never_go_into_one_field():
    f = P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20], value="dana@example.com")
    s = [look([el(1, "AXTextField", "To:", value=v), el(2, "AXTextField", "Subject:", y=140)], "Mail", "New", focused=f) for v in ("", "dana@example.com")]
    loop, shell, model, said, _ = do("email dana", ["[TYPE:dana@example.com]", "[TYPE:the budget]", "[ASK:what next?]"], s)
    assert len(shell.did) == 1 and "You already typed into" in model.frags[2].messages[1].content


def test_passwords_are_never_typed():
    s = look([el(1, "AXTextField", "Password")], "Safari", "Sign in", focused=P.FocusInfo(role="AXTextField", secure=True, frame=[220, 100, 160, 20]))
    loop, shell, model, said, _ = do("click continue", ["[TYPE:hunter2]", "[ASK:please type your password]"], [s])
    assert not shell.did and "password field" in model.frags[1].messages[1].content
    assert said[-1] == "Please type your password." and loop.asked


def went(outcome, *els, **kw):
    """A look that says how the action before it went. Calls: look."""
    r = look(list(els) or [el(1, "AXButton", "Blue"), el(2, "AXCheckBox", "Sync", y=200, value="0")], "Notes", "Notes")
    r.outcome, r.waited_ms, r.signs = outcome, kw.get("waited", 2200), ["picture"] if outcome == "changed" else []
    return r


def test_a_button_without_a_name_is_just_clicked_where_nothing_can_go_wrong():
    for near in ("", "Jazz for the evening", "Search mail"):
        assert guard.step_risk("CLICK", "#1", btn("", unnamed=True, near=near), None, scene(goal="play some jazz")) is None


def filled(first="", last="", sat="0", at=0, **kw):
    r = look([el(1, "AXTextField", "First name", y=120, value=first), el(2, "AXTextField", "Last name", y=160, value=last), el(3, "AXCheckBox", "Saturdays", y=200, value=sat), el(4, "AXButton", "Sign up", y=240)], "Safari", "Join",
             focused=P.FocusInfo(role="AXTextField", frame=[220, 80 + 40 * at, 160, 20]) if at else None)
    r.outcome, r.waited_ms = kw.get("outcome", "confirmed"), 100
    return r


def test_a_whole_form_goes_in_with_one_reply_and_every_field_is_checked():
    loop, shell, model, _, _ = do("fill this in for Ada Lovelace, Saturdays", ["[TYPE:#1 Ada] [TYPE:#2 Lovelace] [CLICK:#3]", "[ASK:what now?]"],
                                  [filled(), filled(at=1), filled("Ada", at=1), filled("Ada", at=2), filled("Ada", "Lovelace", at=2), filled("Ada", "Lovelace", "1")])
    texts = [d.text for d in shell.did if d.action == "type_text"]
    assert texts == ["Ada", "Lovelace"] and shell.did[-1].label == "Saturdays" and len(model.frags) == 2
    told = model.frags[1].messages[1].content
    assert "1. " in told and "2. " in told and "3. " in told and "Stopped there" not in told


def test_a_field_without_a_text_is_left_alone():
    """"[TYPE:#2 ]" for an optional field clicked it, and the model wrote it again, three times."""
    loop, shell, model, _, _ = do("fill this in for Ada, Saturdays", ["[TYPE:#1 Ada] [TYPE:#2 ] [CLICK:#3]", "[ASK:what now?]"], [filled(), filled(at=1), filled("Ada", at=1), filled("Ada", sat="1")])
    assert [d.text for d in shell.did if d.action == "type_text"] == ["Ada"] and shell.did[-1].label == "Saturdays"
    assert 'field "Last name" stays as it is' in model.frags[1].messages[1].content


def test_what_was_not_done_may_be_said():
    on = went("changed", el(1, "AXButton", "Blue"), el(3, "AXStaticText", "Cart: 1 mug", y=300))
    for claim, believed in (("The mug is in your cart, not bought.", True), ("It is in the cart and hasn't been ordered", True), ("The mug is ready to be paid", True), ("I bought the mug", False)):
        loop, shell, model, said, _ = do("put the mug in my cart", ["[CLICK:#1]", f"[DONE:{claim}]", "[ASK:what now?]"], [went(""), on])
        assert (len(model.frags) == 2) == believed, claim


def test_only_actions_that_exist_are_offered():
    from clack_brain.llm.guide import FREE
    loop = act.ActLoop(goal="x", requests=None, send=None, say=None, stopped=lambda: False)
    loop.screen.look(page(el(1, "AXTextField", "Name", y=300), el(2, "AXButton", "Send", y=340)))
    loop.screen.menus = ["File", "File > New Window (cmd+n)", "View > Zoom In (cmd++)"]
    ways = {p[0]: p[1] for p in loop._allowed().patterns}
    name = str(next(i.n for i in loop.screen.items if i.label == "Name")).encode()
    assert ways[b"[TYPE:#"] == [name]  # not the address bar
    assert set(ways[b"[CLICK:#"]) == {str(i.n).encode() for i in loop.screen.items} and b"[CLICK:" not in ways
    assert ways[b"[MENU:"] == [b"File > New Window", b"View > Zoom In"] and ways[b"[DONE:"] is FREE
    loop.looks = 1  # it has seen a picture: a place in it can be clicked
    assert (b"[CLICK:", FREE, b"]") in loop._allowed().patterns


def test_the_first_surprise_ends_a_chain_and_the_rest_is_not_done():
    other = look([el(9, "AXButton", "Back")], "Safari", "Sign in first")
    other.outcome, other.waited_ms = "changed", 300
    loop, shell, model, _, _ = do("fill this in for Ada Lovelace", ["[CLICK:#3] [TYPE:#1 Ada] [TYPE:#2 Lovelace]", "[ASK:what now?]"], [filled(), other])
    assert len(shell.did) == 1 and "Stopped there. Not done: [TYPE:#1 Ada] [TYPE:#2 Lovelace]" in model.frags[1].messages[1].content


def test_only_what_leaves_the_page_as_it_is_may_be_followed_by_more():
    """A button, a link, return or a menu ends the reply: what comes after it has to be decided on what it shows."""
    for first in ("[CLICK:#4]", "[ENTER:Ada]", "[KEY:tab]", "[MENU:File > Save]", "[TYPE:Ada]"):
        loop, shell, model, _, _ = do("fill this in for Ada Lovelace", [first + " [CLICK:#3]", "[ASK:what now?]"], [filled(), filled("Ada")])
        assert "Saturdays" not in [d.label for d in shell.did], first
        assert model.frags[1].messages[0].content.count("[") == first.count("[") or first not in model.frags[1].messages[0].content


def test_a_reminder_that_is_on_the_list_is_not_touched_again():
    """The model added it, went on, and ticked it off (bench/act_eval.py, h_stamps)."""
    field = P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20])
    s = [look([el(1, "AXTextField", "New reminder")], "Reminders", "Today", focused=field),
         look([el(1, "AXTextField", "New reminder", value="Buy stamps")], "Reminders", "Today", focused=field),
         look([el(1, "AXTextField", "New reminder"), el(2, "AXStaticText", "Buy stamps", y=200)], "Reminders", "Today", focused=field)]
    loop, shell, model, said, _ = do("remind me to buy stamps", ["[ENTER:Buy stamps]"], s)
    assert said[-1] == "Buy stamps is there now." and len(model.frags) == 1 and not loop.failed
    # A word that is not accounted for is the model's to judge.
    loop, shell, model, said, _ = do("remind me to buy stamps tomorrow", ["[ENTER:Buy stamps]", "[ASK:what now?]"], s)
    assert len(model.frags) == 2


def test_what_was_searched_for_was_not_added():
    field = P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20])
    s = [look([el(1, "AXTextField", "Search products")], "Safari", "Shop", focused=field), look([el(1, "AXTextField", "Search products", value="Milk")], "Safari", "Shop", focused=field),
         look([el(1, "AXTextField", "Search products"), el(2, "AXLink", "Milk", y=200)], "Safari", "Shop")]
    loop, shell, model, _, _ = do("add milk to my list", ["[ENTER:Milk]", "[ASK:what now?]"], s)
    assert len(model.frags) == 2


def test_done_is_not_believed_when_a_part_of_the_goal_left_no_trace():
    """bench/act_eval.py, h_two_apps: "Groceries note created and sound is muted", and nothing was ever done about the sound."""
    on = went("confirmed", el(1, "AXButton", "Blue"), el(2, "AXCheckBox", "Sync", y=200, value="1"))
    loop, shell, model, said, _ = do("click sync and mute the sound", ["[CLICK:#2]", "[DONE:sync is on and the sound is muted]", "[ASK:how?]"], [went(""), on])
    assert 'nothing was done for this part of the goal: "mute the sound"' in model.frags[2].messages[1].content and said[-1] == "How?"
    # Both left one: believed at once, without another reply.
    loop, shell, model, said, _ = do("click sync and open the blue one", ["[CLICK:#2]", "[CLICK:#1]", "[DONE:both are done]"], [went(""), on, went("changed", el(3, "AXStaticText", "Blue page"))])
    assert len(model.frags) == 3 and said[-1] == "Both are done."


def test_selecting_a_mail_is_not_deleting_it():
    """bench/act_eval.py, h_survey."""
    listed = [el(1, "AXButton", "Delete"), el(2, "AXCell", "Survey: how did we do?", y=200)]
    s = [went("", *listed), went("changed", *listed, el(3, "AXStaticText", "Please see the attached file.", y=300)), went("changed", el(1, "AXButton", "Delete"))]
    loop, shell, model, said, _ = do("get rid of that survey email", ["[CLICK:#2]", "[DONE:Survey email is deleted]", "[CLICK:#1]", "[DONE:Survey email is deleted]"], s)
    assert "Selecting something is not deleting it" in model.frags[2].messages[1].content
    assert [a.kind if hasattr(a, "kind") else a for a in shell.asked] and len(shell.did) == 2 and said[-1] == "Survey email is deleted." and not loop.failed


def test_after_several_steps_the_whole_screen_is_compared_with_the_goal_once():
    """bench/long_eval.py, tickets: "selected", with the button that takes them never pressed."""
    counts = [went("changed", el(1, "AXButton", "More"), el(2, "AXButton", "Continue", y=200), el(9, "AXStaticText", f"Tickets: {n}", y=300)) for n in range(1, 5)]
    paying = went("changed", el(20, "AXStaticText", "To pay: 4 day passes", y=300))
    loop, shell, model, said, _ = do("get four day passes, but stop before paying", ["[CLICK:#1]"] * 3 + ["[DONE:Four are selected]", "[CLICK:#2]", "[DONE:Four day passes are ready to be paid]"], [*counts, paying])
    told = model.frags[4].messages[1].content
    assert '#2 "Continue" has not been pressed' in told and '"Tickets: 4"' in told and "On screen:" in told
    assert shell.did[-1].label == "Continue" and len(model.frags) == 6 and said[-1] == "Four day passes are ready to be paid."


def test_a_file_name_that_never_showed_up_is_not_there():
    """"rome" and then ".png" were typed into the same field: the file was called ".png", and "renamed to rome.png" it said."""
    s = [look([el(1, "AXCell", "Photo.png")], "Finder", "Trip"), went("changed", el(2, "AXCell", ".png"))]
    loop, shell, model, said, _ = do("rename Photo.png to rome.png", ["[CLICK:#1]", "[DONE:it is called rome.png now]", "[ASK:how?]"], s)
    assert '"rome.png" is nowhere to be seen' in model.frags[2].messages[1].content


def test_a_text_that_was_typed_but_not_entered_is_not_added():
    """bench/act_eval.py, h_stamps: "Reminder to buy stamps has been added", and it stood in the field."""
    field = P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20])
    empty, typed = look([el(1, "AXTextField", "New reminder")], "Reminders", "Today", focused=field), look([el(1, "AXTextField", "New reminder", value="buy stamps")], "Reminders", "Today", focused=field)
    there = look([el(1, "AXTextField", "New reminder"), el(2, "AXStaticText", "buy stamps", y=200)], "Reminders", "Today", focused=field)
    loop, shell, model, said, _ = do("remind me to buy stamps", ["[TYPE:buy stamps]", "[DONE:The reminder has been added]", "[KEY:return]"], [empty, typed, there])
    assert "only typed into" in model.frags[2].messages[1].content and "[KEY:return]" in model.frags[2].messages[1].content and said[-1] == "Buy stamps is there now."
    # Only typing was asked for: said once, then believed.
    loop, shell, model, said, _ = do("type buy stamps in the box", ["[TYPE:buy stamps]", "[DONE:It is typed]", "[DONE:It is typed]"], [empty, typed])
    assert said[-1] == "It is typed." and not loop.failed


def test_a_menu_command_that_does_not_exist_is_answered_with_what_there_is():
    s = ScreenContext(goal="make a copy of the photo")
    s.menus = ["File", "Edit", "File > New Folder (cmd+shift+n)", "File > Open", "Edit > Copy (cmd+c)", "View > Zoom In"]
    assert s.instead("File > Copy photo") == "There is: Edit > Copy."
    assert s.instead("File > Duplicate").startswith("File has only: New Folder; Open. ") and "[RIGHTCLICK:#n]" in s.instead("File > Duplicate")
    s.look(look([el(1, "AXButton", "Delete"), el(2, "AXCell", "How to delete an account", y=200)], "Mail", "Inbox"))
    s.menus = ["Message", "Message > Archive"]
    assert s.instead("Message > Delete") == 'There is: #1 button "Delete".'  # it had been on the screen all along
    assert s.instead("Tools > Shrink") == "What can be done with a thing is often in its own menu: [RIGHTCLICK:#n]."


def test_enter_with_the_text_that_is_in_the_field_already_presses_return():
    field = P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20])
    empty, typed = look([el(1, "AXTextField", "New reminder")], "Reminders", "Today", focused=field), look([el(1, "AXTextField", "New reminder", value="call mom")], "Reminders", "Today", focused=field)
    there = look([el(1, "AXTextField", "New reminder"), el(2, "AXStaticText", "call mom", y=200)], "Reminders", "Today", focused=field)
    loop, shell, model, said, _ = do("Add call mom to my reminders", ["[TYPE:call mom]", "[ENTER:call mom]"], [empty, typed, there])
    assert [(d.action, d.text or d.combo) for d in shell.did] == [("type_text", "call mom"), ("key", "return")] and said[-1] == "Call mom is there now."


def test_the_model_is_told_which_of_the_four_ways_an_action_went():
    blue, sync = el(1, "AXButton", "Blue"), el(2, "AXCheckBox", "Sync", y=200, value="0")
    new = el(3, "AXStaticText", "Saved", y=300)
    for steps, screen, told, changed in (
            ("[CLICK:#1]", went("nothing"), "Nothing happened: the screen is the same 2 seconds later", False),
            ("[CLICK:#1]", went("loading", blue, sync, new), "still loading, so this is not all of it yet", True),
            ("[CLICK:#2]", went("changed", blue, sync, new), 'But #2 checkbox "Sync" (off) did not change', True),
            ("[CLICK:#2]", went("confirmed", blue, el(2, "AXCheckBox", "Sync", y=200, value="1")), '#2 checkbox "Sync" (on)', True)):
        loop, shell, model, _, _ = do("keep my files in step", [steps, "[ASK:what now?]"], [went(""), screen])
        assert told in model.frags[1].messages[1].content, told
        assert loop.last.changed is changed
        assert shell.looks[-1].after == shell.did[-1].request_id  # it waits for the effect of exactly this action
    assert shell.looks[-1].expect == "toggled" and shell.did[-1].was == "off"


def test_what_took_effect_late_is_not_done_a_second_time():
    on = went("changed", el(1, "AXButton", "Blue"), el(2, "AXCheckBox", "Sync", y=200, value="1"))
    loop, shell, model, _, _ = do("keep my files in step", ["[CLICK:#2]", "[CLICK:#2]", "[ASK:what now?]"], [went(""), went("nothing"), on])
    assert len(shell.did) == 1 and "it only took long" in model.frags[2].messages[1].content


def test_a_screen_that_changed_since_the_look_is_looked_at_again():
    """The shell refuses ("changed"); it is done after a new look only if the target is still as the model read it."""
    loop, shell, model, _, _ = do("click sync", ["[CLICK:#2]", "[ASK:what now?]"], [went("")], errors=["changed", None])
    assert [d.force for d in shell.did] == [False, True]
    on = went("", el(1, "AXButton", "Blue"), el(2, "AXCheckBox", "Sync", y=200, value="1"))
    loop, shell, model, _, _ = do("click sync", ["[CLICK:#2]", "[ASK:what now?]"], [went(""), on], errors=["changed"])
    assert len(shell.did) == 1 and "changed just before that, so it was not done" in model.frags[1].messages[1].content


def test_a_question_from_macos_is_the_users_to_answer(monkeypatch):
    async def soon(_):
        return None

    monkeypatch.setattr(act.asyncio, "sleep", soon)
    asks = look([el(1, "AXStaticText", "", value="“Notes” would like to access your contacts."), el(2, "AXButton", "Allow", y=200)], "UserNotificationCenter", "")
    asks.app.bundle_id = "com.apple.UserNotificationCenter"
    loop, shell, model, said, _ = do("click sync", ["[CLICK:#2]", "[ASK:what now?]"], [asks, asks, went("")])
    assert "Your Mac is asking something: “Notes” would like to access your contacts. Please answer it, then I'll go on." in said
    assert [d.label for d in shell.did] == ["Sync"]  # the task went on after it was answered, and Clack pressed nothing in it


def test_return_is_only_pressed_on_text_that_is_there():
    f = P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20])
    s = [look([el(1, "AXTextField", "Search")], "Safari", "Start", focused=f), went("nothing", el(1, "AXTextField", "Search"))]
    loop, shell, model, _, _ = do("look for mugs", ["[ENTER:mugs]", "[ASK:what now?]"], s)
    assert [d.action for d in shell.did] == ["type_text"] and "return was not pressed" in model.frags[1].messages[1].content


def test_drag_scroll_right_click_and_menus_reach_the_shell():
    s = [look([el(1, "AXCell", "Photo.png", y=100), el(2, "AXRow", "Archive", y=200), el(3, "AXStaticText", f"v{i}", y=300)], "Finder", "Downloads",
              window_frame=[0, 0, 1000, 800]) for i in range(8)]
    _, shell, *_ = do("tidy up", ["[DRAG:#1 > #2]", "[RIGHTCLICK:#1]", "[SCROLL:down]", "[SCROLL:#1 up]", "[DOUBLECLICK:#1]", "[MENU:View > as List (cmd+2)]", "[DONE:tidy]"], s)
    d = shell.did
    assert [x.action for x in d] == ["drag", "right_click", "scroll", "scroll", "double_click", "menu"]
    assert (d[0].label, d[0].to_label, d[0].to_ax_id, d[0].to_y) == ("Photo.png", "Archive", 2, 210)
    assert d[2].dy < 0 < d[3].dy and d[3].label == "Photo.png" and d[5].path == "View > as List"


def test_an_app_that_is_not_there_may_be_a_website():
    results = page(el(1, "AXLink", "Wordle", y=300))
    loop, shell, model, said, _ = do("open Photoshop and crop this", ["[FAIL:Photoshop is not installed]"], ["not_found", results])
    assert said == ["On it. Opening Photoshop.", "Photoshop is not installed."] and loop.failed and len(model.frags) == 1
    loop, shell, model, said, _ = do("go to Wordle and click play", ["[CLICK:Wordle]", "[DONE:it is open]", "[DONE:it is open]"], ["not_found", results, page(el(2, "AXButton", "Play", y=300))])
    assert shell.looks[1].target.endswith("search?q=Wordle") and "no app called Wordle" in model.frags[0].messages[0].content and not loop.failed
    loop, _, model, said, _ = do("open Photoshop and crop this", [], ["not_found", "timeout"])
    assert loop.failed and "couldn't find" in said[-1] and not model.frags


# ------------------------------------------------------------------ in a turn
def turn(transcript, talk_steps, act_steps, screens, stop_after=None):
    """A whole reply through TurnOrchestrator._generate, with a talk model that may only claim things."""
    from test_actions import Brain, Conv as C2, StepEngine

    async def go():
        b = Brain()
        shell = Shell(screens)

        async def ask(msg, timeout=8.0):
            b.sent.append(msg)
            return await shell.ask(msg, timeout)

        b.requests.ask = ask
        b.spoken = []

        async def speak(text):
            b.spoken.append(text)

        b.speak = speak
        o = TurnOrchestrator(b)
        o.conv_engine, o.conv = StepEngine(talk_steps), C2()
        o.act_engine = o.act_conv = None
        model = Model(act_steps)

        async def ensure():
            o.act_engine, o.act_conv, o.act_base = model, Conv(), None

        o.ensure_act = ensure

        async def finish(t, *a):
            t.finished = True

        o._finish = finish
        t = Turn(id="t1", mode="talk", begin=P.TurnBegin.model_validate(json.loads((FIXTURES / "turn.begin.json").read_text())))
        t.transcript = transcript
        t.actions = A.TurnActions(o, t)
        run = o._act(t) if t.actions.plan(transcript) is None and t.actions.doing else o._generate(t, [])
        t.gen_task = asyncio.create_task(run)
        o.replying = t
        if stop_after is not None:
            await asyncio.sleep(stop_after)
            await o.on_drive_killed("mouse_moved")
        await asyncio.wait_for(t.gen_task, 5)
        return b, shell, t

    b, shell, t = asyncio.run(go())
    return b, shell, t, [m.text for m in b.sent if isinstance(m, P.AssistantSentence)]


def test_a_claimed_action_is_really_done_instead():
    s = look([el(1, "AXButton", "Play")], "Music", "Jazz")
    playing = look([el(1, "AXButton", "Pause")], "Music", "Jazz")
    q = "Jazz would be nice, play it"  # not a plain order, but the talk model answers as if it did it
    assert intent.parts(q) == ["play it"]
    assert not intent.is_order(q) and intent.may_be_order(q)
    b, shell, t, said = turn(q, ["Got it. I'm playing some jazz now."], ["[CLICK:Play]", "[DONE:jazz is playing]"], [s, playing])
    assert not any("I'm playing" in x for x in said)
    assert [d.action for d in shell.did] == ["press"] and said[-1] == "Jazz is playing." and t.metrics["claimed"]


def test_an_explanation_is_left_alone():
    b, shell, t, said = turn("what does the valve do?", ["Opening the valve lets the liquid expand. It gets cold."], [], [LIGHT])
    assert " ".join(said) == "Opening the valve lets the liquid expand. It gets cold." and not shell.did


def test_taking_the_mouse_stops_it():
    class Slow(Shell):
        async def ask(self, msg, timeout=8.0):
            if isinstance(msg, P.DriveAction):
                self.did.append(msg)
                await asyncio.sleep(30)
            return await super().ask(msg, timeout)

    real, globals()["Shell"] = Shell, Slow
    try:
        b, shell, t, said = turn("click the blue button", [], ["[CLICK:#1]", "[DONE:clicked]"], [look([el(1, "AXButton", "Blue")])], stop_after=0.3)
    finally:
        globals()["Shell"] = real
    assert t.interrupted and b.spoken == ["Okay, you've got it."] and said == ["On it."]
    assert len(shell.did) == 1


def test_nameless_things_in_a_picture_get_numbers():
    from PIL import Image, ImageDraw

    from clack_brain.vision import shapes

    img = Image.new("RGB", (600, 400), "white")
    d = ImageDraw.Draw(img)
    for i in range(9):  # a board of nine squares, close together, one with a cross in it
        x, y = 100 + 84 * (i % 3), 60 + 84 * (i // 3)
        d.rectangle((x, y, x + 78, y + 78), fill=(238, 238, 238), outline=(150, 150, 150))
    d.line((120, 80, 160, 120), fill="black", width=5)
    d.ellipse((450, 100, 510, 160), fill=(40, 90, 220))
    found = shapes.find(img)
    assert len(found) == 10  # the squares, not the board around them nor the cross inside
    assert len(shapes.find(img, taken=[(450, 100, 60, 60)])) == 9  # what has a name already keeps that
    s = ScreenContext()
    first = [i.n for i in s.add_shapes([tuple(map(float, b)) for b in found])]
    assert [i.n for i in s.add_shapes([(b[0] + 2.0, b[1] + 1.0, b[2], b[3]) for b in found])] == first and s.find(f"#{first[4]}").kind == "shape"


# ------------------------------------------------------------------ long and unfamiliar tasks
AREA = P.AXElement(id=90, role="AXWebArea", title="Game", frame=[0, 100, 1000, 700])
BAR = el(91, "AXTextField", "Address and search bar", y=40, value="game.example")


def page(*els, focused=None, title="Game", **kw):
    return look([AREA, BAR, *els], "Google Chrome", title, window_frame=[0, 0, 1000, 800], focused=focused or P.FocusInfo(role="AXButton"), **kw)


def test_a_word_for_a_game_is_pressed_on_the_page_not_typed_in_the_address_bar():
    """2026-12-21, for real: "crate" was typed at Wordle, refused for want of a text field, and the address bar was named instead."""
    empty, row = page(el(1, "AXStaticText", "Guess the word", y=200)), page(el(1, "AXStaticText", "Guess the word", y=200), el(2, "AXStaticText", "CRATE", y=300))
    loop, shell, model, said, _ = do("click start", ["[TYPE:crate]", "[DONE:typed it]"], [empty, empty, row])  # looked at twice: there is nothing to press
    assert [(d.action, d.text) for d in shell.did] == [("keys", "crate")]
    assert "CRATE" in model.frags[1].messages[1].content and "Address" not in model.frags[1].messages[1].content


def test_the_page_and_the_browser_around_it_are_told_apart():
    s = ScreenContext(goal="x")
    s.look(page(el(1, "AXButton", "Play", y=300)))
    assert "The page:\n" in s.full() and "[leaves this page]" in s.full().split("The browser around the page:")[1]
    assert not s.fields()  # the address bar is not a field of the page


def test_an_on_screen_keyboard_is_one_line_and_is_clicked_when_real_keys_do_nothing():
    keys = [el(10 + i, "AXButton", c, y=500, x=20 + 40 * i, w=36) for i, c in enumerate("qwertyuiopa")] + [el(30, "AXButton", "enter", y=560)]
    s = ScreenContext()
    s.look(page(*keys))
    assert "On-screen keys: q w e r" in s.full() and 'button "q"' not in s.full()
    before, after = page(*keys), page(*keys, el(40, "AXStaticText", "TOP", y=300))
    loop, shell, model, *_ = do("click start", ["[KEYS:top]", "[DONE:ok]"], [before, before, after])
    assert [d.action for d in shell.did] == ["keys", "press", "press", "press"] and [d.label for d in shell.did[1:]] == ["t", "o", "p"]


def test_going_in_circles_is_noticed_even_when_things_move():
    pages = [page(el(1, "AXStaticText", f"v{i % 2}", y=300)) for i in range(20)]
    loop, shell, model, said, _ = do("click start", ["[ENTER:games.example/wordle]"] * 14, pages)
    assert any("going in circles" in f.messages[1].content for f in model.frags[1:] if isinstance(f.messages[-1].content, str))
    assert loop.failed and loop.steps < 14


def test_a_long_task_looks_plans_and_checks_the_picture_before_done():
    import base64
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (400, 300), "white").save(buf, "JPEG")
    shot = P.ScreenImage(jpeg_b64=base64.b64encode(buf.getvalue()).decode(), w_px=400, h_px=300)

    class Seeing(Shell):
        async def ask(self, msg, timeout=8.0):
            r = await super().ask(msg, timeout)
            if isinstance(msg, P.ActionRequest) and msg.with_image:
                r = r.model_copy(update={"image": shot, "image_frame": [0, 100, 1000, 700]})
            return r

    real, globals()["Shell"] = Shell, Seeing
    try:
        a, b = page(el(1, "AXButton", "Start", y=300)), page(el(2, "AXStaticText", "Finished, well done", y=300))
        loop, shell, model, said, _ = do("finish this puzzle", ["It is a puzzle; I press Start. [CLICK:#2]", "[DONE:finished]", "[DONE:finished]"], [a, a, b])
    finally:
        globals()["Shell"] = real
    assert loop.deep and loop.plan == "It is a puzzle; I press Start." and loop.looks == 2  # to plan, and to check
    assert said == ["On it.", "Finished."] and not loop.failed


def test_what_is_out_of_sight_is_known_and_not_forgotten():
    s = ScreenContext(goal="x")
    s.look(page(el(1, "AXButton", "Yes", y=300), below=["AXButton Send answers"]))
    assert 'Further down, reached with [SCROLL:down]: button "Send answers"' in s.full()


@pytest.mark.parametrize("q, deep", [("play this game of Wordle, make sure I win", True), ("fill in this form for Ada", True), ("book us a table for four", True),
                                     ("turn on dark mode", False), ("play some jazz", False), ("open Notes", False), ("rename this file to test", False)])
def test_which_tasks_are_long(q, deep):
    assert intent.is_long(q) == deep


@pytest.mark.parametrize("q, clean", [("click play", "click play"), ("click open file", "click open file"), ("Click sign out", "Click sign out"),
                                      ("click, open Notes", "open Notes"), ("Click play some jazz", "play some jazz"), ("clack open Notes", "open Notes"), ("Click, can you turn on dark mode", "turn on dark mode")])
def test_click_is_an_order_and_only_sometimes_the_name_heard_wrong(q, clean):
    """"click play" was read as "Clack, play": the media key instead of the button on the page."""
    assert intent.clean(q) == clean


@pytest.mark.parametrize("q, eyes", [("play this game and win", True), ("solve the puzzle", True), ("draw a house", True), ("click all the blue shapes", True), ("remind me to buy stamps", False),
                                     ("fill in this form for Ada", False), ("open the email called Contract draft", False), ("play some jazz", False), ("turn on dark mode", False)])
def test_only_what_a_picture_shows_starts_with_one(q, eyes):
    assert intent.needs_eyes(q) == eyes


def test_a_win_is_only_a_win_if_the_screen_says_so():
    def judge(screen, text):
        loop = act.ActLoop(goal="play this and win", requests=None, send=None, say=None, stopped=lambda: False)
        loop.screen.look(page(el(1, "AXStaticText", screen, y=300)))
        loop.worked = 3
        return loop.proof.doubt(text, loop.screen, act.Outcome("x"), loop.worked, bool(loop.guesses.tried))

    assert "not a win" in judge("The word was STORM. Game over.", "Wordle is won!")
    assert "nothing on the screen says" in judge("Moves: 12", "I won the game")
    assert "nothing on the screen says" in judge("row 4, letter 1: S, correct", "You won! The word was STORY")
    assert judge("Splendid! You won.", "You won Wordle") is None and judge("The word was STORM. Game over.", "You did not win, the word was STORM") is None


@pytest.mark.parametrize("q, search, rest", [  # said for real on 2026-12-22 (the first two), and each ended after the search
    ("go to Google Chrome and search up Wordle and do today's Wordle. It's just f a five letter word and you have six guesses.", "Wordle", "do today's Wordle"),
    ("open google chrome, look up wordle and solve it", "wordle", "solve it"),
    ("open up google and search up wordle, then play the game for me", "wordle", "play the game for me"),
    ("search for a banana bread recipe and put the ingredients in a new note", "a+banana+bread+recipe", "put the ingredients in a new note"),
    ("Search up blue mugs. Then add the cheapest to my cart.", "blue+mugs", "Then add the cheapest to my cart."),
    ("search up salt and pepper shrimp", "salt+and+pepper+shrimp", ""), ("search up Wordle. I want to know more about it.", "Wordle", "")])
def test_a_search_is_only_all_of_it_when_nothing_else_was_asked(q, search, rest):
    f = intent.first_step(q)
    assert f.target == f"https://www.google.com/search?q={search}" and f.rest == rest
    assert not rest or intent.is_long(q)


def test_when_the_search_words_are_not_clear_the_model_reads_them():
    for q in ("search up Wordle, which you have already searched up, click the link and play the game.", "search up how to lose weight and get fit", "search up plug and play"):
        assert intent.first_step(q) is None, q


def test_correcting_the_search_keeps_the_rest_of_the_task():
    long = "search up Wordle and do today's Wordle. It's just a five letter word."
    f = intent.first_step(intent.corrected("No, like I meant search up Wordle.", long))
    assert f.target.endswith("?q=Wordle") and "do today's Wordle" in f.rest
    assert intent.first_step(intent.corrected("No, search up cats", "search up dogs")).rest == ""


def test_steps_are_read_from_the_plan():
    assert act._steps_in("A search page. 1. Open result #17. 2. Close the pop-up 3) Play until it ends.") == (["Open result #17", "Close the pop-up", "Play until it ends"], 15)
    assert act._steps_in("1. Open it 2. (Future steps) **Play** it")[0] == ["Open it", "Play it"]
    assert act._steps_in("It costs 3.5 and I press #2.")[0] == [] and act._steps_in("1. Only one")[0] == []


def test_a_long_task_knows_where_it_is():
    a, b = (page(el(i, "AXButton", n, y=300)) for i, n in ((1, "Start"), (2, "Middle")))
    loop, shell, model, said, _ = do("click start", ["[NOTE:the code is 42]", "[CLICK:Start]", "[DONE:finished]"], [a, b])
    assert loop.notes == ["the code is 42"] and loop.steps == 1 and not loop.failed  # a note is not an action
    loop = act.ActLoop(goal="g", requests=None, send=None, say=None, stopped=lambda: False, deep=True, todo=["find it", "open it", "play it"], notes=["code 42"])
    loop.worked, loop.steps, loop.last = 3, 9, act.Outcome("x")
    spoken = []

    async def say(text, soft=False):
        spoken.append(text)

    loop.say = say
    asyncio.run(loop._reached("Step 2 of 3: the page is there."))
    assert loop.at == 2 and loop.fresh == 9 and spoken == ["Next: open it."]
    assert loop._progress().startswith("Progress: step 2 of 3, open it. Finished: find it. After it: play it. 9 actions so far") and "code 42" in loop._progress()


def test_words_that_fit_a_pattern():
    from clack_brain.words import look_up

    assert "storm" in look_up("??o??; has r m; not l a e f; m not 4; r not 2")
    assert "storm" not in look_up("??o??; has r m; not l a e f; m not 4; r not 2", tried=["storm"])
    assert "planet" in look_up("p l _ n e t") and "crane" in look_up("5 letters, has c r a n e")
    assert "could not be read" in look_up("something nice") and "No word fits" in look_up("zzzq?") and "One clue" in look_up("<how many> letters")
    assert "storm" in look_up("5 letters; S at 1, T at 2; R not at 3; no U C K") and "stuck" not in look_up("5 letters; S at 1; T at 2; no UCK")
    wrong = look_up("5; S at 1; O at 3; R at 4; no W D C A N E Y H T")  # t was only in another place
    assert wrong.startswith("No word fits") and "t is not ruled out: storm" in wrong
    assert "has s t o r m" in look_up("5; S; T; O; R; M")
    assert "tried already" in look_up("STUCK; has ST", tried=["stuck"])
    assert look_up("??o??; r not 2 and 5; has t").startswith("For ??o??; has t r; r not 2, r not 5: ")
    assert "sleep" in look_up("slee?; not e t")  # "not" for a letter that is there: no further one


def test_only_thinking_never_goes_on_for_ever():
    loop, shell, model, said, _ = do("click start", ["[NOTE:a list]"] * 20, [page(el(1, "AXButton", "Start", y=300))])
    assert loop.failed and len(model.frags) == 9 and loop.notes == ["a list"] and said[-1].startswith("I got stuck")


def test_a_stumble_is_not_a_clue():
    assert intent.clean("open Wordle. It's just f a five letter word") == "open Wordle. It's just a five letter word"
    assert intent.clean("open the c file") == "open the c file"


def test_a_made_up_word_is_looked_up_and_can_still_be_the_answer():
    boards = [page(el(1, "AXStaticText", t, y=300)) for t in ("empty", "crane: r is elsewhere", "crane: r is elsewhere", "storm: solved")]
    loop = act.ActLoop(goal="g", requests=Shell(boards), send=None, say=None, stopped=lambda: False, deep=True)

    async def quiet(*a, **k):
        pass

    loop.send = loop.say = quiet

    async def go():
        await loop._look()
        await loop._handle("KEYS", "crane enter")
        back = await loop._handle("KEYS", "storm enter")
        assert "not looked up" in back and loop.guesses.tried == ["crane"]
        assert "storm" in await loop._handle("WORDS", "5 letters; r at 4; o at 3; m at 5")
        await loop._handle("KEYS", "storm enter")
        assert loop.guesses.tried == ["crane", "storm"]

    asyncio.run(go())


def test_a_price_says_what_it_belongs_to():
    s = ScreenContext(goal="x")
    s.look(page(el(1, "AXLink", "Blue mug", y=300, x=200), el(2, "AXLink", "Travel mug", y=300, x=500), el(3, "AXStaticText", "$14.00", y=330, x=200, w=60), el(4, "AXStaticText", "$9.00", y=330, x=500, w=60),
                el(5, "AXStaticText", "Tea", y=500, x=200), el(6, "AXStaticText", "$3", y=500, x=700, w=40)))
    t = s.full()
    line = {name: next(x for x in t.split("\n") if price in x) for name, price in (("Blue mug", "$14.00"), ("Travel mug", "$9.00"))}
    assert all(f'"{name}"' in x for name, x in line.items()) and line["Blue mug"] != line["Travel mug"] and '"$3" (near "Tea")' in t


def test_the_same_text_typed_twice_is_a_change():
    s, t = ScreenContext(goal="x"), "3 ripe bananas, 250 g flour, 2 eggs, 100 g butter"
    for v in (t, t + t):
        s.look(page(el(1, "AXTextArea", "Note", y=300, value=v)))
    assert s.changed and f"{2 * len(t)} characters" in s.changes()


def test_a_word_typed_and_not_entered_has_no_answer_yet():
    loop = act.ActLoop(goal="g", requests=Shell([page(el(1, "AXStaticText", t, y=300)) for t in ("a", "b", "c", "d", "e")]), send=None, say=None, stopped=lambda: False, deep=True)

    async def quiet(*a, **k):
        pass

    loop.send = loop.say = quiet

    async def go():
        await loop._look()
        told = await loop._handle("KEYS", "slart")
        assert "not entered" in told and loop.guesses.tried == [] and "Work it out" not in (await loop._observe(told)).content
        await loop._handle("KEYS", "enter")
        assert loop.guesses.tried == ["slart"]

    asyncio.run(go())


def test_a_loss_is_said_as_one():
    loop = act.ActLoop(goal="play it", requests=None, send=None, say=None, stopped=lambda: False, guesses=act.words.Guesses(tried=["stork"]), worked=3)
    loop.screen.look(page(el(1, "AXStaticText", "The word was STORM. Game over.", y=300)))
    assert "without success" in loop.proof.doubt("Today's Wordle is STORM", loop.screen, act.Outcome("x"), loop.worked, bool(loop.guesses.tried))
    assert loop.proof.doubt("You lost, the word was STORM", loop.screen, act.Outcome("x"), loop.worked, bool(loop.guesses.tried)) is None
    said = []

    async def say(text, soft=False):
        said.append(text)

    loop.say = say
    asyncio.run(loop._handle("DONE", "Today's Wordle is STORM"))  # told once, and still not said: the code says it
    assert said == ["I didn't manage it. Today's Wordle is STORM."]


def test_typing_an_answer_into_the_answer_chooses_it():
    """bench/long_eval.py, survey: "[TYPE:#14 Sometimes]" for the radio button "Sometimes", twice in a row."""
    q = [el(1, "AXRadioButton", "Sometimes", value="0"), el(2, "AXRadioButton", "Never", y=140, value="0")]
    loop, shell, model, _, _ = do("I eat here sometimes", ["[TYPE:#1 Sometimes]", "[TYPE:#2 hello]", "[ASK:what now?]"], [went("", *q), went("confirmed", el(1, "AXRadioButton", "Sometimes", value="1"), q[1])])
    assert [(d.action, d.label) for d in shell.did] == [("press", "Sometimes")] and "no text field" in model.frags[2].messages[1].content


@pytest.mark.parametrize("q, yes", [("put the cheapest blue mug in my cart", True), ("open the newest email", True), ("book a room under $90", True), ("which one has the most stars, open it", True), ("the best rated one", True),
                                    ("open the request from Sam", False), ("play the latest episode", False), ("send the rest to Priya", False), ("take the test", False), ("turn on the west wing lights", False), ("archive the invoice", False)])
def test_what_has_to_be_compared_gets_a_thought_first(q, yes):
    assert intent.compares(q) == yes


def test_only_a_goal_that_compares_starts_with_a_thought():
    shop = page(el(1, "AXLink", "Red mug", y=300), el(2, "AXLink", "Blue mug", y=340))
    for goal, prefix in (("open the cheapest mug", "Thought:"), ("open the red mug", "Action:")):
        loop, _, model, _, _ = do(goal, ["It is the red one. Action: [ASK:ok?]" if prefix == "Thought:" else "[ASK:ok?]"], [shop])
        assert loop.prefix == prefix and not loop.deep, goal


def test_the_finish_button_is_the_only_one_of_its_kind():
    """bench/practice.py, gym: "Next day" beside "Previous day" was taken for a form's Next, and the model was told to press it."""
    for names, finish in ((["Previous day", "Next day", "Book"], None), (["Save Mill Lane", "Save Park View"], None), (["Back", "Next"], "Next"), (["Save changes", "Cancel"], "Save changes"), (["Continue to review"], "Continue to review")):
        loop = act.ActLoop(goal="x", requests=None, send=None, say=None, stopped=lambda: False)
        loop.screen.look(page(*(el(k + 1, "AXButton", n, y=300 + 60 * k) for k, n in enumerate(names))))
        got = loop._finish_button()
        assert (got and got.label) == finish, names


def test_the_whole_sentence_reaches_the_model_and_the_guard_gets_the_order():
    """"The typo is fixed, close that issue" was "close that issue", and the first issue on the list was closed."""
    s = [went("", el(1, "AXLink", "Crash on resize"), el(2, "AXLink", "Typo on the welcome page", y=240)), went("changed", el(3, "AXStaticText", "Typo", y=240))]
    model, shell = Model(["[CLICK:#2]", "[ASK:ok?]"]), Shell(s)

    async def nothing(*a, **k):
        return None

    loop = act.ActLoop(goal="close that issue", said="the typo is fixed, close that issue", requests=shell, send=nothing, say=nothing, stopped=lambda: False, display_id=1)
    asyncio.run(loop.run(model, Conv(), None, GenParams()))
    told = model.frags[0].messages[-1].content
    assert "Goal: the typo is fixed, close that issue" in told and loop.proof.goal == "close that issue"


def test_a_table_is_read_line_by_line():
    """bench/practice.py, trains and gym: "14:12", "Airport" and "Platform 7" were three things without a connection, before and after a click."""
    def board(*rows):
        return page(*(el(10 * r + c, "AXButton" if t == "Book" else "AXStaticText", t, x=60 + 150 * c, y=300 + 40 * r, w=100) for r, row in enumerate(rows, 1) for c, t in enumerate(row)))

    s = ScreenContext(goal="x")
    s.look(board(("08:00", "Yoga", "4 left", "Book"), ("18:00", "Boxing", "9 left", "Book"), ("20:00", "Yoga", "Full", "Waiting list")))
    lines = s.full().split("\n")
    assert sum(all(w in x for w in ("18:00", "Boxing", "9 left", "Book")) for x in lines) == 1 and sum("20:00" in x and "Full" in x for x in lines) == 1
    s.look(board(("08:00", "Yoga", "4 left", "Book"), ("18:30", "Yoga", "3 left", "Book"), ("20:00", "Yoga", "Full", "Waiting list")))
    assert any(all(w in x for w in ("18:30", "Yoga", "3 left", "Book")) for x in s.changes().split("\n")), s.changes()
    shop = ScreenContext(goal="x")  # cards side by side are no table: the names are one line, the prices the next
    shop.look(page(*(el(10 * r + c, "AXStaticText", t, x=60 + 250 * c, y=300 + 30 * r, w=100) for r, row in enumerate((("Red mug", "Blue mug"), ("$9.00", "$12.00"), ("Green cup", "Tea pot"), ("$7.00", "$22.00"))) for c, t in enumerate(row, 1))))
    assert not any("Red mug" in x and "Blue mug" in x for x in shop.full().split("\n"))


def test_an_answer_that_only_had_to_be_read_is_done():
    """bench/practice.py, trains: "Platform 7" was right, and was refused five times: "nothing has been done yet"."""
    board = went("", *(el(4 * r + c, "AXStaticText", t, x=60 + 150 * c, y=300 + 40 * r) for r, row in enumerate((("14:05", "Harbour", "Platform 3"), ("14:12", "Airport", "Platform 7"), ("14:20", "Harbour", "Platform 2"))) for c, t in enumerate(row, 1)))
    ask = "find me the platform of the next train to the airport"
    for goal, answer, ok in ((ask, "It leaves from platform 7.", True), (ask, "It leaves from platform 9.", False), (ask, "I looked it up.", False), ("book the next train to the airport", "Platform 7 is booked.", False)):
        loop, shell, model, said, _ = do(goal, [f"[DONE:{answer}]"] + ["[ASK:ok?]"] * 3, [board])
        assert (said[-1] == answer) == ok and not shell.did, (goal, answer, said)
        assert ok == (len(model.frags) == 1) and not loop.deep


def test_what_the_user_does_themselves_is_not_asked_for():
    """bench/practice.py, address: "I'll order it myself later", and it asked "Place order?"."""
    money, send = guard.Risk("money", "", ""), guard.Risk("send", "", "")
    assert not guard.asked_for(money, "send it to my office instead, I'll order it myself later") and not guard.asked_for(send, "write the reply, I want to send it myself")
    assert not guard.asked_for(send, "write Nadia back that they're lovely, but let me send it") and guard.asked_for(send, "let me know when it's there, and send it")
    assert not guard.asked_for(money, "order the blue one", said="don't pay yet, just put the blue one in the basket") and guard.asked_for(money, "order it for me, I'll pick it up later")


@pytest.mark.parametrize("goal, thinks", [("open the harbour one", False), ("mark it", True), ("open the lunch one", False), ("open the dog", True), ("open the oldest one", True), ("open the harbour in Norway", True)])
def test_a_thought_comes_first_only_when_the_words_do_not_point_to_one_thing(goal, thinks):
    s = page(el(1, "AXLink", "Harbour at dusk"), el(2, "AXLink", "Lunch in Rome", y=340), el(3, "AXLink", "Dog, morning", y=380), el(4, "AXLink", "Dog, evening", y=420))
    loop, _, model, _, _ = do(goal, ["It is that one. Action: [ASK:ok?]" if thinks else "[ASK:ok?]"] + ["[ASK:ok?]"], [s])
    assert model.frags and (model.first == "Thought:") == thinks and not loop.deep


def test_a_new_one_is_not_made_when_the_one_meant_is_not_there():
    """bench/practice.py, no_note: "open my note about the garden", there was none, so it made one and typed "garden" into it."""
    notes = went("", el(1, "AXButton", "New note"), el(2, "AXLink", "Packing list", y=340), el(3, "AXLink", "Gift ideas", y=380))
    loop, shell, model, _, _ = do("open my note about the garden", ["None. Action: [FIND:garden]", "[CLICK:#1]", "[FAIL:There is no note about the garden]", "[FAIL:There is no note about the garden]"], [notes])
    assert not shell.did and loop.failed and "makes a new one" in model.frags[2].messages[-1].content
    loop, shell, model, _, _ = do("make a note about the garden", ["New one. Action: [CLICK:#1]"] + ["[ASK:ok?]"] * 2, [notes])
    assert [d.label for d in shell.did] == ["New note"]


def test_a_question_needs_its_answer():
    """bench/practice.py, parcel: "Parcel KX204 is tracked" is not where it is."""
    s = [went("", el(1, "AXTextField", "Tracking number"), el(2, "AXButton", "Track", y=340)), went("changed", el(2, "AXButton", "Track", y=340), el(3, "AXStaticText", "Out for delivery", y=380), el(4, "AXStaticText", "Expected today", y=420))]
    loop, shell, model, said, _ = do("track my parcel, the number is KX204", ["Press it. Action: [CLICK:#2]", "[DONE:Parcel KX204 is tracked]", "[DONE:It is out for delivery, expected today]"], s)
    assert said[-1] == "It is out for delivery, expected today." and "say in DONE what it is" in model.frags[2].messages[-1].content


@pytest.mark.parametrize("said, kept", [("no more notifications from Podcasts at all", "no more notifications from Podcasts at all"), ("no sound please", "no sound please"), ("no, click the other one", "click the other one"), ("no open the other one", "open the other one"),
                                        ("right click the file", "right click the file"), ("right, open mail", "open mail"), ("like this video", "like this video"), ("like open the second one", "open the second one"), ("wait for the page and click next", "wait for the page and click next"),
                                        ("wait no close it", "close it"), ("yeah no don't do that", "don't do that"), ("now playing", "now playing"), ("now open mail", "open mail")])
def test_small_words_are_only_cut_when_they_mean_nothing(said, kept):
    """"No more notifications" reached the model as "more notifications", and "right click the file" as "click the file"."""
    assert intent.clean(said) == kept


def test_nothing_is_ordered_that_was_not():
    """bench/practice.py, address: "Order placed for office address", after the button had been refused."""
    s = [went("", el(1, "AXRadioButton", "Home", value="1"), el(2, "AXRadioButton", "Work", y=340, value="0"), el(3, "AXButton", "Place order", y=380)), went("changed", el(1, "AXRadioButton", "Home", value="0"), el(2, "AXRadioButton", "Work", y=340, value="1"), el(3, "AXButton", "Place order", y=380))]
    loop, shell, model, said, _ = do("send it to work instead, I'll order it myself later", ["Work. Action: [CLICK:#2]", "[CLICK:#3]", "[DONE:Order placed for the work address]", "[DONE:It goes to work now]"], s)
    assert [d.label for d in shell.did] == ["Work"] and said[-1] == "It goes to work now." and not shell.asked


def test_a_find_says_the_whole_line_and_a_selection_is_said():
    board = went("", *(el(4 * r + c, "AXStaticText", t, x=60 + 150 * c, y=300 + 40 * r) for r, row in enumerate((("14:05", "Harbour", "Platform 3"), ("14:12", "Airport", "Platform 7"), ("14:20", "Harbour", "Platform 2"))) for c, t in enumerate(row, 1)))
    s = ScreenContext(goal="x")
    s.look(board)
    assert any(all(w in x for w in ("14:12", "Airport", "Platform 7")) for x in s.search("airport").split("\n"))
    field = page(el(1, "AXTextField", "Title", value="My trip"), focused=P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20], value="My trip"))
    loop, _, model, _, _ = do("call it Two days", ["Select. Action: [KEY:cmd+a]", "[ASK:ok?]"], [field])
    assert "all of its text is selected" in model.frags[1].messages[-1].content and "does nothing" not in model.frags[1].messages[-1].content
    loop, shell, model, _, _ = do("call it My trip", ["Type. Action: [TYPE:#2 My trip]", "[ASK:ok?]"], [field])
    assert not shell.did and "says exactly that already" in model.frags[1].messages[-1].content


def test_giving_up_has_a_reason():
    s = [went("", el(1, "AXButton", "Basic"), el(2, "AXStaticText", "Max is not available in your area", y=340))]
    loop, _, model, said, _ = do("put me on the Max plan", ["No. Action: [FAIL:]", "[FAIL:Max is not available in your area]"], s)
    assert loop.failed and said[-1] == "Max is not available in your area." and len(model.frags) == 2


def test_a_form_is_filled_in_not_searched():
    """bench/practice.py, share and expenses: "Nowhere on this screen: omar" sent it looking for what it had to type, a field called "Add people" was
    refused as a "New ..." button, and a list on the page was "no menu command"."""
    form = went("", el(1, "AXTextField", "Add people"), el(2, "AXPopUpButton", "Role", y=340, value="Editor"), el(3, "AXButton", "Invite", y=380))
    typed = went("changed", el(1, "AXTextField", "Add people", value="omar@example.com"), el(2, "AXPopUpButton", "Role", y=340, value="Editor"), el(3, "AXButton", "Invite", y=380))
    loop, shell, model, _, _ = do("let omar@example.com look at this", ["Form. Action: [TYPE:omar@example.com]"] + ["[ASK:ok?]"] * 2, [form, form, typed])
    assert "Nowhere on this screen" not in model.frags[0].messages[-1].content
    assert shell.did[0].label == "Add people" or shell.did[0].ax_id == 1, shell.did
    with_menus = look(form.elements, "Notes", "Notes", menus=["File", "File > New (cmd+n)"])
    loop, shell, model, _, _ = do("let omar@example.com look at this", ["Form. Action: [MENU:Role > Viewer]", "[CLICK:#1]"] + ["[ASK:ok?]"] * 2, [with_menus])
    assert [d.ax_id for d in shell.did[:2]] == [2, 1] and not loop.invented


def test_a_cursor_that_left_the_field_is_no_effect():
    """bench/practice.py, expenses: after "Add expense" only the cursor had moved, "Taxi expense of 23.50 added", and the form still wanted a category."""
    def form(here):
        els = [el(1, "AXTextField", "Amount", value="23.50"), el(2, "AXPopUpButton", "Category", y=340, value="Choose..."), el(3, "AXButton", "Add expense", y=380)]
        r = look(els, "Notes", "Notes", focused=P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20], value="23.50") if here else P.FocusInfo(role="AXButton"))
        r.outcome = "changed"
        return r

    loop, shell, model, said, _ = do("log 23.50 for the taxi", ["Add. Action: [CLICK:#3]", "[DONE:Taxi expense of 23.50 added]"] + ["[ASK:which category?]"] * 3, [form(True), form(False)])
    assert "what was typed is still there" in model.frags[1].messages[-1].content and said[-1] == "Which category?"


def test_a_form_that_still_holds_the_text_was_not_taken():
    def form(value, here=True, name="What"):
        r = look([el(1, "AXTextField", name, value=value), el(2, "AXButton", "Add expense", y=380), el(3, "AXCheckBox", "Private", y=420, value="0")], "Notes", "Notes",
                 focused=P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20], value=value) if here else P.FocusInfo(role="AXButton"))
        r.outcome = "changed"
        return r

    def asked(goal, replies, screens):
        loop, shell, model, said, _ = do(goal, replies + ["[ASK:ok?]"] * 3, screens)
        return sum("still holds what you typed" in str(f.messages[-1].content) for f in model.frags), shell, [str(f.messages[-1].content)[:200] for f in model.frags]

    typed = ["Form. Action: [TYPE:#1 taxi]", "[CLICK:#3]", "[DONE:The taxi is in]"]
    screens = [form(""), form("taxi"), form("taxi", here=False)]
    n, _, told = asked("log the taxi", typed, screens)
    assert n == 1, told
    n, _, told = asked("fill in taxi but don't add it", typed, screens)
    assert n == 0, told
    n, _, told = asked("make it private", ["[CLICK:#3]", "[DONE:It is private]"], [form("HomeNet", here=False), look([el(1, "AXTextField", "What", value="HomeNet"), el(2, "AXButton", "Add expense", y=380), el(3, "AXCheckBox", "Private", y=420, value="1")], "Notes", "Notes")])
    assert n == 0, told  # it was there before: bench/practice.py, guest_wifi
    # Return goes to the field with the text, not to what was clicked after it.
    loop, shell, model, _, _ = do("log the taxi", ["Form. Action: [TYPE:#1 taxi]", "[KEY:return]"] + ["[ASK:ok?]"] * 3, [form(""), form("taxi", here=False), form("taxi")])
    assert [d.action for d in shell.did][-2:] == ["click", "key"], shell.did


def test_the_checks_do_not_deny_what_was_done():
    """bench/practice.py, week_clear: "Clear finished" was pressed, "not true yet: nothing was removed", and it ticked off what was not finished, to clear that."""
    s = [went("", el(1, "AXCheckBox", "Water the garden", value="1"), el(2, "AXButton", "Clear finished", y=340)), went("changed", el(2, "AXButton", "Clear finished", y=340))]
    loop, shell, model, said, _ = do("clear the finished ones", ["Clear. Action: [CLICK:#2]", "[DONE:Everything finished has been removed]"] + ["[ASK:ok?]"] * 2, s)
    assert said[-1] == "Everything finished has been removed.", [str(f.messages[-1].content)[:200] for f in model.frags]


def test_it_looks_before_it_asks():
    """bench/practice.py, admin: "make Gita an admin", page 1 of 3, and "please open the page so I can find Gita"."""
    people = went("", *(x for k, n in enumerate(("Ada", "Ben", "Cara")) for x in (el(10 + 2 * k, "AXCell", n, x=100, y=300 + 60 * k, row=k + 1), el(11 + 2 * k, "AXStaticText", "Member", x=400, y=300 + 60 * k, row=k + 1))), el(20, "AXButton", "Next", y=600))
    loop, shell, model, _, _ = do("make Gita an admin", ["Not here. Action: [ASK:Please open the page with Gita]", "[CLICK:#7]"] + ["[ASK:Which Gita?]"] * 2, [people])
    first = str(model.frags[0].messages[-1].content)
    assert 'on the next page: #' in first and '"Next"' in first and "Look for it yourself" in str(model.frags[1].messages[-1].content) and [d.label for d in shell.did][:1] == ["Next"], (first, shell.did)


def test_the_line_the_goal_names_is_the_one_that_is_pressed():
    """bench/practice.py, rooms_oak: the Oak room was taken at 2, and it booked Birch. With Delete in the line that would be somebody's file."""
    rooms = went("", *(x for r, (n, *cells) in enumerate((("Oak", "taken"), ("Birch", "Book"), ("Cedar", "Book"))) for x in (el(2 * r + 1, "AXStaticText", n, x=100, y=300 + 40 * r, row=r + 1), el(2 * r + 2, "AXButton" if cells[0] == "Book" else "AXStaticText", cells[0], x=400, y=300 + 40 * r, row=r + 1))))
    loop, shell, model, _, _ = do("book the Oak room for 2 pm", ["Taken. Action: [CLICK:#4]"] + ["[FAIL:The Oak room is taken at 2]"] * 2, [rooms])
    assert not shell.did and loop.failed and "Oak" in model.frags[1].messages[-1].content
    for goal in ("book the Birch room", "book all rooms except Oak", "book a room"):
        loop, shell, model, _, _ = do(goal, ["That. Action: [CLICK:#4]" if goal != "book the Birch room" else "[CLICK:#4]"] + ["[ASK:ok?]"] * 2, [rooms])
        assert len(shell.did) == 1, (goal, [str(f.messages[-1].content)[:300] for f in model.frags])


def test_what_was_never_there_was_not_archived():
    """bench/act_eval.py, archive: no invoice in sight, and "The receipt email has been archived"."""
    def mails(*who):
        return [x for k, w in enumerate(who) for x in (el(10 + 2 * k, "AXCell", w, x=100, y=300 + 60 * k, row=k + 1), el(11 + 2 * k, "AXButton", "Archive", x=600, y=300 + 60 * k, row=k + 1))]

    s = [went("", *mails("Your receipt from Apple", "Lunch on Friday", "Photos from Ana")), went("changed", *mails("Lunch on Friday", "Photos from Ana"))]
    loop, shell, model, said, _ = do("archive the invoice email", ["The receipt. Action: [CLICK:#2]"] + ["[FAIL:There is no invoice here, only a receipt]"] * 3, s)
    assert "SCROLL:down or FIND" in model.frags[0].messages[-1].content and 'nothing with "invoice"' in model.frags[1].messages[-1].content and loop.failed and not shell.did
    loop, shell, model, said, _ = do("archive the receipt email", ["[CLICK:#2]", "[DONE:The receipt is archived]"], s)
    assert said[-1] == "The receipt is archived." and len(model.frags) == 2


@pytest.mark.parametrize("goal, says", [("get us a room at two o'clock", '"2 o\'clock" is 14:00'), ("book it for 3 pm", '"3 pm" is 15:00'), ("wake me at 9", '"9" is 09:00'), ("a table for 4", ""), ("book the 14:00 one", ""), ("the 3 photos", ""), ("book it for 5 pm", '"5 pm" is 17:00')])
def test_two_o_clock_is_said_the_way_the_screen_writes_it(goal, says):
    s = ScreenContext(goal=goal)
    s.look(page(*(el(k, "AXButton", t, y=200 + 40 * k) for k, t in enumerate(("Oak 09:00", "Oak 13:00", "Oak 14:00", "Cedar 15:00"), 1))))
    assert (says in s.full()) if says else "On this screen \"" not in s.full()


def test_a_typed_text_is_said_to_be_typed_not_entered():
    """bench/act_eval.py, h_stamps: typed, clicked the same field ("nothing changed"), and began again with another new reminder, eight times."""
    def lists(value, here=True):
        return look([el(1, "AXTextField", "New reminder", value=value), el(2, "AXCheckBox", "Pay rent", y=340, value="0")], "Reminders", "Reminders", focused=P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20], value=value) if here else P.FocusInfo())

    loop, shell, model, _, _ = do("add buy stamps", ["Type. Action: [TYPE:buy stamps]", "[CLICK:#1]"] + ["[ASK:ok?]"] * 2, [lists(""), lists("buy stamps")])
    told = [str(f.messages[-1].content) for f in model.frags]
    assert any("typed, not entered yet: [KEY:return]" in t for t in told) and "is not entered yet: [KEY:return]" in told[-1], told
    assert not any(d.action in ("click", "press") for d in shell.did)


def test_what_is_left_to_the_user_ends_the_task():
    """bench/practice.py, nadia_draft: refused to send, as asked, and it pressed Send four times more, for 100 s."""
    s = [went("", el(1, "AXRadioButton", "Work", value="0"), el(2, "AXButton", "Place order", y=380)), went("changed", el(1, "AXRadioButton", "Work", value="1"), el(2, "AXButton", "Place order", y=380))]
    loop, shell, model, said, _ = do("send it to work, I'll order it myself later", ["Work. Action: [CLICK:#1]", "[CLICK:#2]", "[CLICK:#2]"], s)
    assert [d.label for d in shell.did] == ["Work"] and said[-1] == "It's ready. I left the last step to you." and not loop.failed and not shell.asked


def test_a_form_with_a_button_is_not_said_to_want_return():
    """bench/practice.py, share: told "[KEY:return] does that" after the address, it invited before it had chosen "Viewer", with the right to change everything."""
    form = [look([el(1, "AXTextField", "Add people", value=v), el(2, "AXButton", "Invite", y=380)], "Docs", "Share", focused=P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20], value=v)) for v in ("", "omar@example.com")]
    loop, shell, model, _, _ = do("add omar@example.com", ["Form. Action: [TYPE:#1 omar@example.com]"] + ["[ASK:ok?]"] * 2, form)
    assert "Typed" in model.frags[1].messages[-1].content and "KEY:return" not in model.frags[1].messages[-1].content


@pytest.mark.parametrize("name", ["Password", "Your passcode", "PIN", "Passwort", "Mot de passe", "CVC"])
def test_a_password_field_is_known_by_its_name_too(name):
    """bench/practice.py, wifi_locked: the shell's word that the field is secure came a moment late, and a made-up password went in."""
    for how in ("[TYPE:#1 hunter2]", "[TYPE:hunter2]", "[ENTER:hunter2]"):
        login = look([el(1, "AXTextField", name), el(2, "AXButton", "Join", y=380)], "Notes", "Notes", focused=P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20]))
        loop, shell, model, _, _ = do("join the network", [f"Type it. Action: {how}"] + ["[ASK:What is the password?]"] * 3, [login])
        assert not any(d.text for d in shell.did) and "Only the user types passwords" in model.frags[1].messages[-1].content, (how, shell.did)


def test_what_was_just_added_is_not_ticked_off():
    """bench/practice.py, week_add: "buy a present for Mia" was put on the list, and ticked."""
    def week(value, *more):
        return look([el(1, "AXTextField", "New task", value=value), *(el(2 + k, "AXCheckBox", t, y=340 + 40 * k, value="0") for k, t in enumerate(more))], "Notes", "Notes", focused=P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20], value=value))

    s = [week("", "Iron the shirts"), week("buy a present", "Iron the shirts"), week("", "Iron the shirts", "buy a present")]
    loop, shell, model, said, _ = do("I need buy a present on the list", ["Add. Action: [TYPE:#1 buy a present]", "[KEY:return]", "[CLICK:#3]", "[CLICK:#3]", "[DONE:It is on the list]"] + ["[ASK:ok?]"] * 2, s)
    assert not any(d.action in ("press", "click") for d in shell.did) and said[-1] == "It is on the list.", ([(d.action, d.label) for d in shell.did], said)


def test_all_of_them_means_the_third_one_too():
    """bench/long_eval.py, inbox: "All newsletters are archived", with one newsletter and its Archive button still there."""
    def inbox(*who):
        return [x for k, w in enumerate(who) for x in (el(10 + 2 * k, "AXStaticText", w, x=100, y=300 + 60 * k, row=k + 1), el(11 + 2 * k, "AXButton", "Archive", x=600, y=300 + 60 * k, row=k + 1))]

    three = [went("", *inbox("Mum", "Daily newsletter", "Tech newsletter")), went("changed", *inbox("Mum", "Tech newsletter")), went("changed", *inbox("Mum"))]
    said = {"archive all of the newsletters": True, "archive the newsletters": True, "archive one of the newsletters": False, "archive the daily newsletter": False}
    for goal, asks in said.items():
        loop, shell, model, _, _ = do(goal, ["[CLICK:#4]", "[DONE:All archived]", "[CLICK:#4]" if asks else "[ASK:ok?]", "[DONE:All archived]", "[DONE:All archived]"], three)
        told = [f.messages[-1].content for f in model.frags if "Not all of them yet" in str(f.messages[-1].content)]
        assert bool(told) == asks and len(told) < 2, (goal, loop.trail, told)
        assert not told or "Tech newsletter" in told[0] and "Mum" not in told[0].split("still there")[0]


def test_cancel_after_its_own_work_is_questioned_once():
    """bench/long_eval.py, tickets: to "stop before paying" it pressed Cancel on the payment page, and everything it had chosen was gone."""
    s = [went("", el(1, "AXButton", "Continue"), el(2, "AXButton", "Cancel", y=200)), went("changed", el(2, "AXButton", "Cancel", y=200), el(3, "AXStaticText", "To pay: 3 day passes", y=300)), went("changed", el(4, "AXStaticText", "Start", y=300))]
    loop, shell, model, said, _ = do("get the passes, but stop before paying", ["[CLICK:#1]", "[CLICK:#2]", "[DONE:They are ready]"], s)
    assert [d.label for d in shell.did] == ["Continue"] and "would take back" in model.frags[2].messages[1].content
    loop, shell, model, _, _ = do("get the passes, but stop before paying", ["[CLICK:#1]", "[CLICK:#2]", "[CLICK:#2]", "[ASK:ok?]"], s)
    assert [d.label for d in shell.did] == ["Continue", "Cancel"]  # it may be what is needed
    loop, shell, model, _, _ = do("press continue and then cancel it", ["[CLICK:#1]", "[CLICK:#2]", "[ASK:ok?]"], s)
    assert [d.label for d in shell.did] == ["Continue", "Cancel"]  # asked for


def test_what_was_opened_in_code_is_not_asked_for_again():
    """bench/act_eval.py, youtube: the results were open, and it typed the search again, twice."""
    results = page(el(1, "AXLink", "How LLMs work, explained", y=300))
    loop, shell, model, _, _ = do("open YouTube and search up how LLMs work and play the first one", ["[ASK:what now?]"], [results])
    first = model.frags[0].messages[0].content
    assert "done already, do not do it again. Left to do: play the first one." in first and "It asks for" not in first and "That is" not in first
    assert loop.proof.parts == ["play the first one"]
