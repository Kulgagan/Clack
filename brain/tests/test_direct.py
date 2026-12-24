"""Direct actions (direct.py): the words become typed fields without a model, what was read back decides what is said, and nothing is
thrown away without a question. The Mac is a small one in memory."""

import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[2] / "bench"))
import direct_eval as E  # noqa: E402
import held_out as H  # noqa: E402

from clack_brain import actions as A  # noqa: E402
from clack_brain import direct, guard  # noqa: E402
from clack_brain import protocol as P  # noqa: E402

NOW = E.NOW


@pytest.mark.parametrize("said, want", E.WORDS, ids=[q for q, _ in E.WORDS])
def test_the_words_become_the_right_action(said, want):
    got = direct.parse(said, NOW, "Finder" if "this" in said and "file" in want["op"] else "")
    assert got is not None and got.same(want), got


@pytest.mark.parametrize("said, want", H.WORDS, ids=[q for q, _ in H.WORDS])
def test_the_phrases_that_were_held_out_once(said, want):
    got = direct.parse(said, H.NOW, "Finder" if "this" in said and "file" in want.get("op", "") else "")
    assert got is None if not want else got is not None and got.same(want), got


@pytest.mark.parametrize("said", E.NOT)
def test_everything_else_is_left_alone(said):
    assert direct.parse(said, NOW, "") is None


def test_this_is_a_file_only_where_files_are():
    assert direct.parse("rename this to March invoice", NOW, "Figma") is None and direct.parse("rename this to March invoice", NOW, "Finder") is not None
    assert direct.parse("rename this file to March invoice", NOW, "Figma").args["what"] == "this"


class Mac:
    """Reminders, files, a volume and a switch in memory; `lies` makes it report success without doing it. Calls: nothing."""

    def __init__(self, files=("Invoice.pdf", "Old draft.txt", "report 1.pdf", "report 2.pdf"), lies=False, deny=False):
        self.reminders, self.files, self.level, self.wifi, self.trash, self.lies, self.deny, self.log = {}, list(files), 50, True, [], lies, deny, []

    async def ask(self, m, timeout=8.0):
        self.log.append((m.op, m.dry))
        a = m.args

        def ok(undo=None, **data):
            return P.DirectResult(request_id=m.request_id, ok=True, data=data, undo=P.DirectUndo(op=undo[0], args=undo[1]) if undo else None)

        def no(e, **kw):
            return P.DirectResult(request_id=m.request_id, ok=False, error=e, **kw)

        if self.deny:
            return no("access_denied", data={"what": "Reminders"})
        if m.op == "reminder.add":
            if not self.lies:
                self.reminders["r1"] = (a["title"], a["due"])
            t, d = self.reminders.get("r1", ("", ""))
            return ok(("reminder.remove", {"id": "r1"}), title=t, due=d)
        if m.op == "reminder.remove":
            self.reminders.pop(a["id"])
            return ok(done=True)
        if m.op.startswith("file."):
            hits = [a["choices"][a["key"]]] if "key" in a else [a["path"]] if "path" in a else [f for f in self.files if a["what"].lower() in f.lower()]
            if not hits:
                return no("not_found")
            if len(hits) > 1:
                return no("ambiguous", choices=hits)
            f = hits[0]
            if m.dry:
                return ok(name=f, path=f)
            if m.op == "file.trash":
                self.files.remove(f)
                self.trash.append(f)
                return ok(("file.back", {"from": f, "to": f}), name=f, exists=True)
            new = a["to"] + "." + f.rsplit(".", 1)[-1]
            if new in self.files:
                return no("exists", data={"name": new})
            self.files[self.files.index(f)] = new
            return ok(name=new, exists=True)
        if m.op == "volume":
            self.level = self.level if self.lies else a["to"]
            return ok(level=self.level, muted=False)
        return no("not_supported")


def go(said, mac, answer="once", now=NOW):
    asked = []

    async def permit(risk):
        asked.append(risk.title)
        return answer != "deny"

    op = said if isinstance(said, direct.Op) else direct.parse(said, now, "Finder")
    return asyncio.run(direct.run(op, mac.ask, permit, now)), asked


def test_what_is_said_comes_from_what_was_read_back():
    mac = Mac()
    out, _ = go("remind me to call mom at 5", mac)
    assert out.ok and out.say == "Okay, I'll remind you today at 5 pm: call mom." and mac.reminders == {"r1": ("call mom", "2027-01-06T17:00")}
    out, _ = go("set my volume to 30 percent", Mac(lies=True))
    assert not out.ok and "doesn't look right" in out.say  # the call "worked", the volume did not move
    out, _ = go("remind me to call mom at 5", Mac(lies=True))
    assert not out.ok and out.undo is None


def test_undo_takes_back_exactly_that():
    mac = Mac()
    out, _ = go("remind me to call mom at 5", mac)
    back, _ = go(direct.Op("undo", {"op": out.undo.op, "args": out.undo.args}), mac)
    assert back.ok and not mac.reminders and back.say == "It's back the way it was."


def test_two_that_match_are_a_question_and_the_answer_picks():
    mac = Mac()
    out, _ = go("rename report to final", mac)
    assert out.say == "Which one: report 1.pdf or report 2.pdf?" and mac.files[2] == "report 1.pdf"
    for said, n in (("the second one", 1), ("report 1", 0), ("the last one", 1), ("the first", 0), ("what time is it", None), ("report", None)):
        assert direct.choose(said, out.choices) == n, said
    out, _ = go(direct.Op(out.op.op, {**out.op.args, "key": 1, "choices": out.choices}), mac)
    assert out.ok and mac.files[2:] == ["report 1.pdf", "final.pdf"]


def test_throwing_away_asks_by_name_and_a_no_is_a_no():
    mac = Mac()
    out, asked = go("delete Old draft.txt", mac, answer="deny")
    assert asked == ["Move “Old draft.txt” to the Trash?"] and out.say == "Okay, I won't." and not mac.trash and mac.log == [("file.trash", True)]
    out, asked = go("delete Old draft.txt", mac)
    assert out.ok and mac.trash == ["Old draft.txt"] and out.undo.op == "file.back"
    out, asked = go("delete budget.xlsx", mac)
    assert not asked and out.say == "I couldn't find anything called budget.xlsx."
    assert {op for op in ("file.trash", "file.move", "file.rename", "volume", "app", "mail.draft") if guard.direct_risk(op, "x")} == {"file.trash"}


def test_nothing_is_written_over_and_reasons_are_plain():
    mac = Mac(files=("a.pdf", "b.pdf"))
    out, _ = go("rename a.pdf to b", mac)
    assert out.say == "There is already something called b.pdf there, so I left it." and mac.files == ["a.pdf", "b.pdf"]
    out, _ = go("remind me to call mom at 5", Mac(deny=True))
    assert "Turn on Clack under Reminders in System Settings" in out.say
    for e in ("access_denied", "not_found", "exists", "nothing_playing", "unsaved", "timeout", "NSCocoaErrorDomain 513"):
        for op in (direct.Op("file.move", {"what": "a", "to": "b"}), direct.Op("app", {"do": "quit", "name": "Mail"}), direct.Op("media", {"do": "pause"})):
            s = direct.sorry(op, P.DirectResult(request_id="x", ok=False, error=e))
            assert s.endswith(".") and "NSCocoa" not in s and "_" not in s


def test_no_direct_way_means_the_screen():
    out, _ = go("turn off Wi-Fi", Mac())
    assert out.screen and not out.say


# ------------------------------------------------------------------ fields from the model, checked by code
class Copier:
    def __init__(self, says):
        self.says, self.n = says, 0

    async def complete(self, msgs, params):
        self.n += 1
        out = self.says if isinstance(self.says, str) else json.dumps(self.says)
        return out.removeprefix(params.answer_prefix)  # the engine gives back what comes after the beginning it was given


def fill(text, says, front=""):
    e = Copier(says)
    return asyncio.run(direct.fill(text, e, NOW, front)), e.n


def test_the_model_only_copies_and_code_reads_the_time():
    q = "remind me, you know, the thing with the boiler guy, tomorrow at 9, to call him"
    op, n = fill(q, {"title": "call him", "when": "tomorrow at 9"})
    assert op == direct.Op("reminder.add", {"title": "call him", "due": "2027-01-07T09:00"}) and n == 1
    assert fill(q, {"title": "call the plumber", "when": "tomorrow at 9"})[0] is None  # nobody said plumber
    assert fill(q, {"title": "call him", "when": "tomorrow the thing"})[0] is None or fill(q, {"title": "call him", "when": "boiler"})[0] is None
    assert fill(q, "I'd rather not")[0] is None and fill(q, {"title": "none", "when": ""})[0] is None
    assert fill("what does a reminder do?", {"title": "x"}) == (None, 0)  # never even asked


# ------------------------------------------------------------------ in a turn
def turn(o, transcript, front="Finder"):
    from clack_brain.turn import Turn

    fixture = json.loads((Path(__file__).parents[2] / "protocol" / "fixtures" / "turn.begin.json").read_text())
    fixture["frontmost_app"]["name"] = front
    t = Turn(id="t1", mode="type", begin=P.TurnBegin.model_validate(fixture))
    t.text = transcript
    return t


def orchestrator(mac):
    from test_actions import Brain

    from clack_brain.turn import TurnOrchestrator

    b = Brain()

    async def ask(msg, timeout=8.0):
        return P.PermissionResponse(request_id=msg.request_id, decision="once") if isinstance(msg, P.PermissionRequest) else await mac.ask(msg, timeout)

    b.requests.ask = ask
    o = TurnOrchestrator(b)

    async def finish(t, *a):
        t.finished = True

    o._finish = finish
    return o, b


def test_a_whole_turn_undo_and_which_one():
    async def go_():
        mac = Mac()
        o, b = orchestrator(mac)

        async def say(words):
            before = len(b.sent)
            t = turn(o, words)
            o.turn = t
            await asyncio.wait_for(o._reply(t), 5)
            return [m.text for m in b.sent[before:] if isinstance(m, P.AssistantSentence)]

        assert await say("remind me to call mom at 5 pm") == [direct.said(direct.Op("reminder.add"), {"title": "call mom", "due": mac.reminders["r1"][1]}, datetime.now())]
        assert await say("undo that") == ["It's back the way it was."] and not mac.reminders
        assert await say("rename report.pdf to final") == ["I couldn't find anything called report.pdf."]
        assert (await say("delete the file called report"))[-1] == "Which one: report 1.pdf or report 2.pdf?"
        assert (await say("the first one"))[-1] == "report 1.pdf is in the Trash." and mac.trash == ["report 1.pdf"]
        assert A.permission  # the same question the act loop asks

    asyncio.run(go_())


@pytest.mark.parametrize("said, core", [
    ("Hey, would you mind turning the Wi-Fi back on when you get a chance?", "turn the Wi-Fi back on"), ("I was hoping you could pause the music please", "pause the music"),
    ("um okay so could you possibly just mute my mac for me", "mute my mac"), ("sorry to bother you but can you take like a screenshot", "take a screenshot"), ("Could someone please cancel the timer", "cancel the timer"),
    ("turn off the lights", "turn off the lights"), ("so what is this", "what is this"), ("Can I get a screenshot of this window", "a screenshot of this window"), ("dark mode please", "dark mode")])
def test_the_wrapping_comes_off_and_the_order_stays(said, core):
    assert direct.bare(said) == core


@pytest.mark.parametrize("said, short", [
    ("take contract.pdf and move it over to the my documents folder", "move contract.pdf to my documents folder"), ("delete old.txt and put it in the trash", "delete old.txt"), ("make a brand new folder and name it Holiday", "make a new folder called Holiday"),
    ("this window needs to be minimized", "minimize this window"), ("copy the file named a.jpg to the desktop directory", "copy a.jpg to the desktop"), ("quit the Spotify app on my Mac", "quit Spotify")])
def test_the_same_command_the_short_way(said, short):
    assert direct.shorter(said) == short


def test_a_time_is_never_lost_in_a_title():
    """bench/phrases_eval.py: a reminder without a time, called "me in 30 minutes to move the laundry"."""
    op = direct.parse("hey just set a reminder for me in 30 minutes to move the laundry", NOW)
    assert op == direct.Op("reminder.add", {"title": "move the laundry", "due": direct.when.read("in 30 minutes", NOW).iso})
    for title in ("me in 30 minutes to move the laundry", "Friday to submit the report at 5", "the report tomorrow", "for me to dial Aunt May"):
        assert not direct.sure(direct.Op("reminder.add", {"title": title, "due": ""})), title
    for title in ("call Aunt May", "move the laundry", "the 5 euros for Sam", "water the plants"):
        assert direct.sure(direct.Op("reminder.add", {"title": title, "due": ""})), title


def test_words_kept_as_a_note_stay_as_they_were_said():
    op = direct.parse("make a note that the keys are over here", NOW)
    assert op is None or op.args["text"] == "the keys are over here"
    assert direct.parse("could you make a note that the shop opens at nine now please", NOW).args["text"] == "the shop opens at nine now"
    assert direct.parse("make a note saying take the bins out and put them back", NOW) is None or "take the bins out" in direct.parse("make a note saying take the bins out and put them back", NOW).args["text"]


def test_a_choice_of_the_model_needs_the_words_for_it():
    q = "get the sound to go up"
    assert fill(q, {"volume": "up", "percent": ""})[0] == direct.Op("volume", {"by": "+"})
    assert fill(q, {"volume": "mute", "percent": ""})[0] is None  # nobody said so
    assert fill(q, {"volume": "louder", "percent": ""})[0] is None  # not one of the choices
    assert fill("get this window to go to the left half of my display", {"window": "left half"})[0] == direct.Op("window", {"do": "left"})


@pytest.mark.parametrize("said, front", [
    ("copy the first paragraph into a note", "Safari"), ("put the ingredients in a new note", "Safari"), ("open a new tab for Krillian", "Google Chrome"), ("open this in a new tab", "Google Chrome"), ("rename the channel to general", "Slack"),
    ("switch to the design tab in this panel", "Figma"), ("remind me why we need the condenser", ""), ("close", ""), ("send an email to sam@example.com saying hi", "Mail")])
def test_what_only_sounds_like_a_command_never_reaches_the_model(said, front):
    """Each of these was carried out once in the counter-test: a silly note, an empty tab, a channel renamed as if it were a file."""
    assert direct.parse(said, NOW, front) is None and direct.unclear(said, front) is None


def test_a_copied_command_is_not_a_title():
    assert fill("schedule something for the team tomorrow at 9, a post", {"title": "schedule a post", "when": "tomorrow at 9"})[0] is None
    assert not direct.sure(direct.Op("note.add", {"text": "put the ingredients in a new note"}), by_model=True)


# ------------------------------------------------------------------ both sides mean the same
SENT = json.loads((Path(__file__).parents[2] / "protocol" / "direct_data.json").read_text())


@pytest.mark.parametrize("op", sorted(SENT))
def test_what_the_shell_really_sends_is_understood(op):
    """protocol/direct_data.json is written from the shell's code (Control/Direct*.swift). "Open the letter" worked, and Clack would have said it "doesn't look
    right": the brain waited for a field the shell never sends, and the pretend shell of these tests sent it."""
    for case in SENT[op]:
        o = direct.Op(op, case["args"])
        assert direct.verified(o, case["data"]), case
        text = direct.said(o, case["data"], datetime(2027, 5, 11, 13, 5))
        assert text.endswith(".") and "None" not in text and text != "Done." or op in ("window", "tab"), text
        assert not direct.verified(o, {}), case  # nothing read back is not done


def test_every_field_the_brain_reads_is_one_the_shell_writes():
    """Every name in the file above is really in the shell's code, for the action it stands for."""
    code = "".join(f.read_text() for f in (Path(__file__).parents[2] / "shell" / "Clack" / "Control").glob("*.swift"))
    for op, cases in SENT.items():
        for case in cases:
            for name in case["data"]:
                assert f'"{name}": .' in code or f'd["{name}"] = ' in code, (op, name)


def test_every_direct_action_is_in_the_list():
    ops = {w["op"] for _, w in E.WORDS if w and w["op"] != "undo"}
    assert ops <= set(SENT), ops - set(SENT)


@pytest.mark.parametrize("said, want", [
    ("turn the wifi back on if it's off", {"on": True}), ("switch to light mode by turning off dark mode", {"on": False}), ("go back to the last tab", {"do": "previous"}), ("go to the last tab", {"do": 9}),
    ("schedule dinner with Lena on Friday at 7", {"title": "dinner with Lena", "start": "2027-05-14T19:00"}), ("schedule breakfast with Lena on Friday at 7", {"title": "breakfast with Lena", "start": "2027-05-14T07:00"}),
    ("schedule our Friday dinner with Lena for 7 pm", None), ("make the reminder for grandma switch to Saturday at 5 pm", None), ("change that note about grandma to Saturday at 5 pm", None), ("make a note in an email to lena@example.com about the rehearsal", None),
    ("set a reminder for twenty minutes to check the report", {"title": "check the report", "due": "2027-05-11T13:25"}), ("set a timer to remind me in twenty minutes to check the laundry", None), ("turn off the music", {"do": "pause"}), ("turn the music back on", {"do": "play"}),
    ("could you please set the volume on my Mac to seventy-five percent?", {"to": 75}), ("rename notes.txt to final speech please and thank you", {"what": "notes.txt", "to": "final speech"}),
    ("move this report.docx right over to the desktop", {"what": "report.docx", "to": "Desktop"}), ("rename notes.txt to be called ideas", {"what": "notes.txt", "to": "ideas"}), ("create a folder named Recipes which should be on the desktop", None)])
def test_a_field_holds_what_was_meant_or_nothing_is_done(said, want):
    """bench/phrases_eval.py, two sets by another author, never seen before: 5.5% and 4.2% were carried out wrongly, mostly with words left over in a
    name, a day left in a title, or the opposite ("... if it's off" turned it off)."""
    op = direct.parse(said, datetime(2027, 5, 11, 13, 5), "Finder" if "report" in said or "notes.txt" in said or "folder" in said else "")
    assert (op and op.args) == want
