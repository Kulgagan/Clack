"""Quick actions (actions.py): what a question asks for, [LOOKUP] arguments, the text the model gets back,
pointing at items on an app's screen by name, the shell round trips, and the real reply loop going on
after a [LOOKUP] with a fake model, voice and shell.
"""

import asyncio
import json
from datetime import datetime
from pathlib import Path

import numpy as np

from clack_brain import actions as A
from clack_brain import protocol as P
from clack_brain.llm.engine import GenerationCancelled
from clack_brain.parse.tags import parse_all, strip_tags
from clack_brain.turn import Turn, TurnOrchestrator
from clack_brain.vision.snap import Element

FIXTURES = Path(__file__).parents[2] / "protocol" / "fixtures"
NOW = datetime(2026, 12, 16, 10, 15)  # a Wednesday


# ------------------------------------------------------------------ intent
def test_intent_reads_what_the_question_plainly_asks_for():
    cases = {
        "Open my calendar and tell me what I have to do today": ("calendar", "today, Wednesday 16 December", "day"),
        "what's on my schedule tomorrow?": ("calendar", "tomorrow, Thursday 17 December", "day"),
        "what do I have on Friday": ("calendar", "Friday 18 December", "day"),
        "am I free this weekend?": ("calendar", "this weekend", "week"),
        "read my reminders": ("reminders", "open reminders", None),
    }
    for q, (kind, label, view) in cases.items():
        lu = A.intent(q, NOW)
        assert lu is not None and lu.kind == kind and lu.label == label, q
        if view:
            assert lu.view == view, q


def test_intent_leaves_other_questions_alone():
    for q in ("how do I add a calendar widget in React?", "what is on this page?", "what does this button do?",
              "set a reminder to call mom", "what do I have open?", "explain this chart", "",
              "How do I share my calendar with my team?", "explain the calendar in this screenshot",
              "my day was long, cheer me up", "how do I organize my tasks in Jira?"):
        assert A.intent(q, NOW) is None, q


def test_lookup_arguments():
    lu = A.parse_lookup("calendar today", NOW)
    assert (lu.start, lu.end) == (datetime(2026, 12, 16), datetime(2026, 12, 17))
    assert A.parse_lookup("calendar friday", NOW).start == datetime(2026, 12, 18)
    assert A.parse_lookup("calendar wednesday", NOW).start == datetime(2026, 12, 16)  # today is the next Wednesday
    week = A.parse_lookup("calendar week", NOW)
    assert (week.end - week.start).days == 7 and week.view == "week"
    assert A.parse_lookup("calendar 2026-12-24", NOW).label == "Thursday 24 December"
    assert A.parse_lookup("calendar", NOW).label.startswith("today")
    assert A.parse_lookup("my reminders", NOW).kind == "reminders"
    assert A.parse_lookup("the weather", NOW) is None
    assert A.parse_lookup("calendar tomorrow", NOW).request().start == "2026-12-17T00:00"


def test_tags_are_parsed_and_never_spoken():
    evs = parse_all("Opening your calendar. [OPEN:Calendar] [LOOKUP:calendar today]")
    tags = [(e.name, e.args) for e in evs if hasattr(e, "name")]
    assert tags == [("OPEN", "Calendar"), ("LOOKUP", "calendar today")]
    assert strip_tags("Opening Safari. [OPEN:https://apple.com]") == "Opening Safari."


# -------------------------------------------------------------- formatting
def item(title, start="", end="", all_day=False, source="", location=""):
    return P.DataItem(title=title, start=start, end=end, all_day=all_day, source=source, location=location)


def test_calendar_text_is_easy_to_talk_from():
    lu = A.parse_lookup("calendar today", NOW)
    text = A.format_calendar(lu, [
        item("Mom's birthday", "2026-12-16T00:00", "2026-12-17T00:00", all_day=True),
        item("Standup", "2026-12-16T09:00", "2026-12-16T09:30", source="Work"),
        item("Lunch with Sam", "2026-12-16T11:30", "2026-12-16T12:30", location="Cafe Rio"),
    ], NOW)
    assert "Calendar for today, Wednesday 16 December. It is 10:15 am now. 3 events:" in text
    assert "- all day: Mom's birthday" in text
    assert "- 9 am: Standup (Work), 30 minutes (already over)" in text
    assert "- 11:30 am: Lunch with Sam, 1 hour, at Cafe Rio" in text
    assert A.format_calendar(lu, [], NOW) == "Calendar for today, Wednesday 16 December: no events."
    week = A.parse_lookup("calendar week", NOW)
    assert "- Friday 18, 2 pm: Review, 1 hour 30 minutes" in A.format_calendar(
        week, [item("Review", "2026-12-18T14:00", "2026-12-18T15:30")], NOW)


def test_reminders_text_marks_what_is_due_and_overdue():
    text = A.format_reminders([
        item("Pay rent", "2026-12-15T09:00"),
        item("Call the dentist", "2026-12-17T10:00", source="Personal"),
        item("Buy milk"),
    ], NOW)
    assert "- Pay rent, due yesterday at 9 am (overdue)" in text
    assert "- Call the dentist, due tomorrow at 10 am (Personal)" in text
    assert "- Buy milk" in text and text.startswith("3 reminders still to do.")


def test_result_text_explains_missing_access_and_how_to_talk():
    lu = A.parse_lookup("calendar today", NOW)
    denied = A.result_text(lu, P.ActionResult(request_id="a", ok=False, error="access_denied"), NOW)
    assert "turn on Calendars for Clack" in denied
    ok = A.result_text(lu, P.ActionResult(request_id="a", items=[item("Standup", "2026-12-16T11:00", "2026-12-16T11:15")]),
                       NOW, opened="Calendar")
    assert "Calendar is opening on their screen" in ok and "Any item listed counts" in ok
    friday = A.format_calendar(A.parse_lookup("calendar friday", NOW), [item("Review", "2026-12-18T14:00", "2026-12-18T15:00")], NOW)
    assert "It is" not in friday and "already over" not in friday  # "now" only for a span that includes today
    msg = A.tool_message("x")
    assert msg.role == "user" and msg.content == "<tool_response>\nx\n</tool_response>"


# ------------------------------------------------------------------ pointing
def el(i, title, y):
    return Element(id=i, role="AXStaticText", frame=(100, y, 140, 18), title=title)


def test_anchors_find_each_item_on_screen_and_skip_shared_titles():
    screen = [el(1, "9:00 AM Standup", 200), el(2, "Lunch with Sam", 400), el(3, "Gym", 600), el(4, "Work", 50)]
    items = [item("Standup"), item("Lunch with Sam"), item("Gym"), item("1:1"), item("1:1")]
    a = A.anchors(items, screen)
    assert [(e.title, e.frame[1]) for e in a] == [("Standup", 200), ("Lunch with Sam", 400), ("Gym", 600)]
    hit = A.anchor_for("Then you go to the gym after lunch with Sam.", a, set())
    assert hit is not None and hit[0].title == "Gym"  # the earliest one the sentence names
    assert A.anchor_for("Then you go to the gym.", a, {"gym"}) is None


# --------------------------------------------------------- shell round trips
def test_shell_requests_resolve_by_id_and_time_out_quietly():
    async def go():
        sent = []

        async def send(m):
            sent.append(m)

        r = A.ShellRequests(send)
        req = A.new_request("reminders")
        task = asyncio.create_task(r.ask(req, timeout=1))
        await asyncio.sleep(0)
        r.resolve(P.ActionResult(request_id="other"))  # someone else's: ignored
        r.resolve(P.ActionResult(request_id=req.request_id, items=[item("Buy milk")]))
        res = await task
        late = await r.ask(A.new_request("reminders"), timeout=0.05)
        return sent, res, late

    sent, res, late = asyncio.run(go())
    assert sent[0].kind == "reminders" and res.items[0].title == "Buy milk"
    assert not late.ok and late.error == "timeout"


# ------------------------------------------------------- the reply loop (fake)
class StepEngine:
    """A fake model: each generate() call streams the next scripted step and records its fragment."""

    name = "fake"

    def __init__(self, steps, cancel_raises=False):
        self.steps = list(steps)
        self.frags = []
        self.cancelled = 0

    async def generate(self, conv, frag, params):
        self.frags.append(frag)
        text = self.steps.pop(0)
        for i in range(0, len(text), 5):
            yield text[i:i + 5]
            await asyncio.sleep(0)

    async def cancel(self, conv):
        self.cancelled += 1


class Conv:
    last_stats = None

    def __init__(self):
        self.open_parts = ["<screenshot>"]


class TTS:
    sample_rate = 24000

    async def synthesize(self, text, voice=None, speed=None):
        return np.zeros(2400, dtype=np.float32)


class Speaker:
    def __init__(self):
        self.q = []
        self.callbacks = 0
        self.on_segment_start = None
        self.on_drained = None

    @property
    def busy(self):
        return bool(self.q)

    def enqueue(self, tag, audio):
        self.on_segment_start(tag)
        if self.on_drained:
            self.on_drained()

    def clear(self):
        self.q.clear()


class MM:
    def __init__(self):
        self.tts = TTS()
        self.player = Speaker()

    def spec(self, role):
        return type("Spec", (), {"key": "fake"})()

    def sampling(self, role):
        return {}


EVENTS = [item("Standup", "2026-12-16T09:00", "2026-12-16T09:30"), item("Lunch with Sam", "2026-12-16T12:00", "2026-12-16T13:00")]


class Brain:
    """Settings, send, and a fake shell that answers action.request like QuickActions.swift."""

    def __init__(self, open_error=None, read_delay=0.0):
        self.models = MM()
        self.settings = type("S", (), {"get": lambda self, k, d=None: d})()
        self.sent: list = []
        self.agents = None
        self.requests = A.ShellRequests(self.send)
        self.open_error = open_error
        self.read_delay = read_delay

    async def send(self, m):
        self.sent.append(m)
        if isinstance(m, (P.ActionRequest, P.DriveAction)):
            asyncio.get_running_loop().call_soon(lambda: asyncio.ensure_future(self._answer(m)))

    windows: list = []  # (app, window, elements) the act loop's controls reads return, in order

    async def _answer(self, m):
        if isinstance(m, P.DriveAction):
            self.requests.resolve(P.DriveResult(request_id=m.request_id, ok=True, method="ax"))
            return
        if m.kind == "controls":  # a read with text is the same window again, plus its text
            if not m.with_text:
                self.last_window = self.windows.pop(0) if self.windows else ("Finder", "", [])
            app, win, els = self.last_window
            self.requests.resolve(P.ActionResult(request_id=m.request_id, app=P.FrontApp(name=app), window_title=win,
                                                 elements=els))
            return
        if m.kind == "open":
            res = (P.ActionResult(request_id=m.request_id, ok=False, error=self.open_error) if self.open_error else
                   P.ActionResult(request_id=m.request_id, app=P.FrontApp(name="Calendar"), screen_text=[
                       P.ScreenTextItem(text="9:00 AM Standup", frame=[300, 240, 120, 16]),
                       P.ScreenTextItem(text="Lunch with Sam", frame=[300, 480, 120, 16])]))
        else:
            await asyncio.sleep(self.read_delay)
            res = P.ActionResult(request_id=m.request_id, items=EVENTS)
        self.requests.resolve(res)


ASKS = "open my calendar and tell me what I have today"  # a plain question: Clack starts the reply itself


def run_reply(steps, brain=None, interrupt_after=None, transcript="help me with this"):
    async def go():
        b = brain or Brain()
        o = TurnOrchestrator(b)
        eng = StepEngine(steps)
        o.conv_engine, o.conv = eng, Conv()
        finished = []

        async def finish(t, *a):
            finished.append(t)

        o._finish = finish
        begin = P.TurnBegin.model_validate(json.loads((FIXTURES / "turn.begin.json").read_text()))
        t = Turn(id="t1", mode="talk", begin=begin)
        t.transcript = transcript
        t.actions = A.TurnActions(o, t)
        t.actions.plan(t.transcript)
        t.gen_task = asyncio.create_task(o._generate(t, ["<screen line>", "<words>"]))
        if interrupt_after is not None:
            await asyncio.sleep(interrupt_after)
            await o.interrupt("escape", quiet=True)
        await asyncio.wait_for(t.gen_task, 5)
        return b, eng, t

    return asyncio.run(go())


def sentences(b):
    return [m.text for m in b.sent if isinstance(m, P.AssistantSentence) and m.text]


def test_a_plain_calendar_question_starts_without_the_model_and_the_model_answers_from_the_data():
    b, eng, t = run_reply(["You have standup at nine. Then lunch with Sam at noon. [SEEN:calendar]"], transcript=ASKS)
    assert len(eng.frags) == 1 and t.metrics["canned"] and t.metrics["open_at_release"]
    user, assistant, result = eng.frags[0].messages
    assert user.role == "user" and user.content == ["<screenshot>", "<screen line>", "<words>"]  # closed here
    assert assistant.content == "Opening your calendar. [OPEN:Calendar] [LOOKUP:calendar today]"
    assert result.content.startswith("<tool_response>\nCalendar for today") and "Standup" in result.content
    assert "Calendar is opening on their screen" in result.content
    assert sentences(b) == ["Opening your calendar.", "You have standup at nine.", "Then lunch with Sam at noon."]
    opens = [m for m in b.sent if isinstance(m, P.ActionRequest) and m.kind == "open"]
    assert opens[0].target == "Calendar" and opens[0].view == "day" and opens[0].day == datetime.now().date().isoformat()
    points = {m.label: (m.idx, m.y) for m in b.sent if isinstance(m, P.OverlayPoint)}
    assert points == {"Standup": (1, 248), "Lunch with Sam": (2, 488)}  # each item as its sentence names it
    assert t.metrics["prefetch_hit"] and t.metrics["hops"] == 1
    assert [x["name"] for x in t.tags_log if x["name"] != "AUTO_POINT"] == ["OPEN", "LOOKUP", "SEEN"]


def test_a_reply_that_writes_lookup_stops_there_and_goes_on_with_the_result():
    b, eng, t = run_reply([
        "Let me look. [OPEN:Calendar] [LOOKUP:calendar today] You have a meeting with",  # guessing past the tag
        "You have standup at nine. [SEEN:calendar]",
    ])
    assert len(eng.frags) == 2
    assistant, result = eng.frags[1].messages
    assert assistant.content == "Let me look. [OPEN:Calendar] [LOOKUP:calendar today]"
    assert "Standup" in result.content and "meeting with" not in t.full_text  # written past the tag: dropped
    assert sentences(b) == ["Let me look.", "You have standup at nine."]
    assert [m.label for m in b.sent if isinstance(m, P.OverlayPoint)] == ["Standup"]
    assert not t.metrics.get("prefetch_hit")  # nothing in "help me with this" to read ahead


def test_points_at_the_old_screenshot_are_dropped_after_opening_an_app():
    b, eng, t = run_reply([
        "Sure. [OPEN:Calendar] [POINT:500,500:Standup] [LOOKUP:calendar today]",
        "You have standup at nine. [POINT:120,300:Standup] [SEEN:calendar]",
    ])
    assert t.metrics["stale_tags"] == 2
    assert [m.label for m in b.sent if isinstance(m, P.OverlayPoint)] == ["Standup"]  # the auto-point on the new screen


def test_an_unknown_app_is_said_out_loud():
    b, eng, t = run_reply(["Opening Spotifyy. [OPEN:Spotifyy] [SEEN:desktop]"], brain=Brain(open_error="not_found"),
                          transcript="could you get spotifyy going")
    assert " ".join(sentences(b)) == "Opening Spotifyy. I couldn't find an app called Spotifyy."


def test_esc_while_reading_stops_before_the_next_step():
    b, eng, t = run_reply(["You have standup at nine."], brain=Brain(read_delay=1.0), interrupt_after=0.3, transcript=ASKS)
    assert t.interrupted and len(eng.frags) == 0
    assert sentences(b) == ["Opening your calendar."]  # said at once; nothing after it


def test_without_actions_the_tags_are_silent_and_nothing_opens():
    async def go():
        b = Brain()
        o = TurnOrchestrator(b)
        eng = StepEngine(["Opening your calendar. [OPEN:Calendar] [LOOKUP:calendar today] Sorry."])
        o.conv_engine, o.conv = eng, Conv()

        async def finish(t, *a):
            pass

        o._finish = finish
        begin = P.TurnBegin.model_validate(json.loads((FIXTURES / "turn.begin.json").read_text()))
        t = Turn(id="t1", mode="talk", begin=begin)
        t.transcript = ASKS
        await asyncio.wait_for(o._generate(t, []), 5)
        return b, eng

    b, eng = asyncio.run(go())
    assert len(eng.frags) == 1
    assert not [m for m in b.sent if isinstance(m, P.ActionRequest)]
    assert " ".join(sentences(b)) == "Opening your calendar. Sorry."


def test_only_words_asking_to_open_something_get_the_open_note():
    def note(q):
        ta = A.TurnActions(o=None, t=None)
        ta.planned, ta.open_ask = A.intent(q, NOW), A.asks_to_open(q)
        ta.direct = "" if ta.planned else A.direct_open(q)
        return ta.hint()

    for q in ("Can you open Spotify and play some jazz?", "go to github.com", "Open Safari and search for flights"):
        assert note(q) == A.OPEN_NOTE, q
    for q in ("what does this button do?", "Explain this diagram.", "How do I open Terminal?", "go to the next slide",
              "how does a heat pump work?", "what do I have open?",
              ASKS, "Open Safari.", "launch the Notes app"):  # these start without the model
        assert note(q) == "", q
    assert A.open_asked("open up the Reminders app") == "Reminders" and A.open_asked("what is on today") == ""
    q = "Don't open my calendar, just tell me what I have today"
    assert A.open_asked(q) == "" and A.intent(q, NOW) is not None


def test_a_plain_request_to_open_an_app_is_opened_without_the_model():
    assert [A.direct_open(q) for q in ("Open Safari.", "Can you open Spotify please?", "launch the Notes app",
                                        "Open System Settings.", "switch to Chrome", "Open my calendar")] == \
        ["Safari", "Spotify", "Notes", "System Settings", "Chrome", "calendar"]
    for q in ("open it", "open a new tab", "Open the file", "Open Safari and go to github", "open the pod bay doors"):
        assert A.direct_open(q) == "", q
    b, eng, t = run_reply([], transcript="Open Safari.")
    assert len(eng.frags) == 0 and t.metrics["canned"]  # no model at all
    assert sentences(b) == ["Opening Safari."]
    assert [m.target for m in b.sent if isinstance(m, P.ActionRequest)] == ["Safari"]
    b, eng, t = run_reply([], transcript="open spotifyy", brain=Brain(open_error="not_found"))
    assert " ".join(sentences(b)) == "Opening Spotifyy. I couldn't find an app called Spotifyy."


def test_a_lookup_written_again_after_its_result_is_not_read_twice():
    b, eng, t = run_reply([
        "Let me check your reminders. [LOOKUP:reminders]",
        "You have two things today. [LOOKUP:reminders] First, standup at nine. [SEEN:x]",
    ])
    assert len(eng.frags) == 2 and t.metrics["hops"] == 1
    assert " ".join(sentences(b)) == "Let me check your reminders. You have two things today. First, standup at nine."


def test_each_step_after_a_lookup_sends_only_its_own_text():
    b, eng, t = run_reply([
        "Let me check your calendar. [LOOKUP:calendar today]",
        "You have standup at nine. Let me check your reminders too. [LOOKUP:reminders]",
        "You also need to buy milk. [SEEN:x]",
    ])
    assert len(eng.frags) == 3 and t.metrics["hops"] == 2
    second = eng.frags[2].messages[0]
    assert second.content == "You have standup at nine. Let me check your reminders too. [LOOKUP:reminders]"
    assert t.full_text.startswith("Let me check your calendar. [LOOKUP:calendar today]You have standup")


def test_an_answer_from_the_data_that_says_nothing_is_asked_once_more():
    b, eng, t = run_reply(["[SEEN:calendar]", "You have standup at nine. [SEEN:calendar]"], transcript=ASKS)
    assert len(eng.frags) == 2 and t.metrics["resume_retried"]
    assert eng.frags[1].messages == [] and eng.frags[1].open_parts == []  # the same prompt, sampled again
    assert sentences(b) == ["Opening your calendar.", "You have standup at nine."]


def test_a_calendar_question_stops_the_screenshot_read_and_leaves_it_out():
    """Let go while the screenshot is still being read: the answer comes from the data, so the read stops and
    this turn's message is only the words (the real _reply, a fake engine and shell)."""
    import time

    from test_interrupt import Brain2, Conv as Conv2, Engine2, typed_turn

    class Eng(Engine2):
        def __init__(self):
            super().__init__(extend_s=5.0)
            self.frags = []

        async def generate(self, conv, frag, params):
            self.frags.append(frag)
            yield "You have three reminders. [SEEN:x]"

    async def go():
        eng = Eng()
        b = Brain2({"actions.enabled": True})
        shell = Brain()  # its fake shell answers the reminders read
        b.requests = A.ShellRequests(shell.send)
        shell.requests = b.requests
        o = TurnOrchestrator(b)
        o.conv_engine, o.conv = eng, Conv2()
        o.conv.open_parts = []

        async def finish(t, *a):
            t.finished = True
            o.replying = None

        o._finish = finish
        t = typed_turn(o, "read me my reminders")

        async def screenshot_still_reading():
            t.prefilling = True
            try:
                await eng.extend(o.conv, None)
            finally:
                t.prefilling = False

        t.shot_task = asyncio.create_task(screenshot_still_reading())
        await asyncio.sleep(0.05)
        t0 = time.monotonic()
        t.gen_task = asyncio.create_task(o._run_reply(t))
        while not eng.frags and time.monotonic() - t0 < 3:
            await asyncio.sleep(0.01)
        took = time.monotonic() - t0
        await o.interrupt("escape", quiet=True)  # the fake speaker plays until it is stopped
        await asyncio.wait_for(t.gen_task, 3)
        return eng, t, took

    eng, t, took = asyncio.run(go())
    assert took < 1.0, "it waited for the screenshot read"
    assert eng.cancelled >= 1 and t.metrics["screen_skipped"] and t.metrics["canned"]
    user, assistant, result = eng.frags[0].messages
    assert len(user.content) == 1 and "read me my reminders" in user.content[0].text  # no screenshot, no screen line
    assert assistant.content == "Opening Reminders. [OPEN:Reminders] [LOOKUP:reminders]"  # it comes up on screen too
    assert "reminders still to do" in result.content



# ------------------------------------------------------------------ the act loop
def ax(i, role, title, y, value=""):
    return P.AXElement(id=i, role=role, title=title, value=value, frame=[100, y, 160, 22])


def test_orders_start_the_act_loop_and_questions_do_not():
    for q in ("turn on dark mode", "Open Notes and start a new note", "click the blue button", "go back",
              "can you turn off bluetooth", "add buy milk to my reminders list"):
        assert A.do_intent(q), q
    assert A.changes_something("add buy milk to my reminders") and not A.changes_something("open my calendar and read it")
    for q in ("how do I turn on dark mode?", "what is this?", "explain this diagram", "reply saying I can make it",
              "where is the export button?", "find the export button", "why is it slow?"):
        assert not A.do_intent(q), q


def test_controls_are_numbered_in_reading_order_with_their_state():
    els = [Element.from_dict(e.model_dump()) for e in (
        ax(7, "AXRadioButton", "Dark", 300, "0"), ax(3, "AXButton", "Back", 40), ax(9, "AXStaticText", "Appearance", 120),
        ax(4, "AXTextField", "", 40, "flights"), ax(5, "AXGroup", "ignored", 60), ax(8, "AXRadioButton", "Light", 300, "1"))]
    cs = A.controls_from(els, [])
    assert [c.line() for c in cs] == ['#1 button "Back"', '#2 field "field" (now: flights)', '#3 text "Appearance"',
                                      '#4 option "Dark" (off)', '#5 option "Light" (on)']
    assert A.find_control("#4", cs).label == "Dark" and A.find_control("light", cs).n == 5
    assert A.find_control("#40", cs) is None
    # few Accessibility controls (a web page): lines of screen text become clickable too
    words = [Element(id=1_000_000, role="AXStaticText", frame=(10, 500, 80, 16), title="Sign in")]
    assert A.controls_from(els[:1], words)[-1].line() == '#2 text "Sign in"'


def test_the_act_loop_clicks_through_an_app_step_by_step():
    b = Brain()
    b.windows = [
        ("System Settings", "Wi-Fi", [ax(1, "AXStaticText", "Wi-Fi", 100), ax(2, "AXStaticText", "Appearance", 140)]),
        ("System Settings", "Appearance", [ax(1, "AXRadioButton", "Light", 300, "1"), ax(2, "AXRadioButton", "Dark", 300, "0")]),
        ("System Settings", "Appearance", [ax(1, "AXRadioButton", "Light", 300, "0"), ax(2, "AXRadioButton", "Dark", 300, "1")]),
    ]
    b, eng, t = run_reply([
        "Opening System Settings. [OPEN:System Settings] Then I will",
        "Going to Appearance. [CLICK:#2]",
        "Turning on Dark. [CLICK:Dark]",
        "Dark mode is on now. [SEEN:x]",
    ], brain=b, transcript="turn on dark mode")
    assert t.metrics["act"] and t.metrics["act_steps"] == 3 and len(eng.frags) == 4
    assert sentences(b) == ["On it.", "Opening System Settings.", "Going to Appearance.", "Turning on Dark.",
                            "Dark mode is on now."]
    first_result = eng.frags[1].messages[1].content
    assert "Opened System Settings." in first_result and '#2 text "Appearance"' in first_result
    assert "Clicked option \"Dark\"." in eng.frags[3].messages[1].content and '"Dark" (on)' in eng.frags[3].messages[1].content
    clicks = [m for m in b.sent if isinstance(m, P.DriveAction)]
    assert [(c.action, c.ax_id) for c in clicks] == [("press", 2), ("press", 2)]
    sessions = [m.active for m in b.sent if isinstance(m, P.DriveSessionMsg)]
    assert sessions == [True, False]  # armed for the clicks, off when the reply ends
    assert not [m for m in b.sent if isinstance(m, P.OverlayPoint)]  # the buddy leads the clicks instead


def test_moving_the_mouse_stops_the_act_loop():
    async def go():
        b = Brain()
        b.windows = [("Notes", "Notes", [ax(1, "AXButton", "New Note", 40)])] * 3
        o = TurnOrchestrator(b)
        eng = StepEngine(["Opening Notes. [OPEN:Notes]", "Making a new note. [CLICK:#1]", "Done. [SEEN:x]"])
        o.conv_engine, o.conv = eng, Conv()
        b.speak_lines = []

        async def speak(text):
            b.speak_lines.append(text)

        b.speak = speak

        async def finish(t, *a):
            pass

        o._finish = finish
        begin = P.TurnBegin.model_validate(json.loads((FIXTURES / "turn.begin.json").read_text()))
        t = Turn(id="t1", mode="talk", begin=begin)
        t.transcript = "open notes and make a new note"
        t.actions = A.TurnActions(o, t)
        t.actions.plan(t.transcript)
        o.replying = t
        t.gen_task = asyncio.create_task(o._generate(t, []))
        for _ in range(200):
            await asyncio.sleep(0.01)
            if t.actions.driving:
                break
        handled = await o.on_drive_killed("mouse_moved")
        await asyncio.wait_for(t.gen_task, 5)
        return b, eng, t, handled

    b, eng, t, handled = asyncio.run(go())
    assert handled and t.interrupted and t.actions.killed
    assert b.speak_lines == ["Okay, you've got it."]
    assert len(eng.frags) <= 3 and "Done." not in " ".join(sentences(b))
