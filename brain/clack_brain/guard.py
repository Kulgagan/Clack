"""What Clack must ask about before doing it. Pure rules, no model: the model cannot talk its way past them.

Almost everything is just done: opening, clicking around, typing, scrolling, switching settings, closing windows.
A question comes up only for what cannot be taken back or reaches other people:
  delete    deleting, erasing, emptying the trash, discarding unsaved work, uninstalling
  money     buying, paying, ordering, transferring
  send      sending or posting something, calling someone
  system    shutting down, logging out, installing, giving an app access
  command   running a command in a terminal, unless it only looks (ls, git status, ...)
  link      a link the user did not ask for that carries data (text on the screen can suggest links)
  unknown   a button with no name, where the words around it are about one of the above
Deleting and paying are not even asked about unless the user's own words were about that (asked_for): looking for a
file that was not there, the model once set out to trash another one (bench/act_eval.py, h_missing).
Typing into a password field is never done (refused here and again in the shell).
"Allow for this task" covers one kind for the rest of the task, except delete and money, which ask every time.

Calls: re, urllib.parse. Needs: the step and what the screen shows (screen_context.Item).
Used by: act.ActLoop, right before every step; direct.run (direct_risk).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .intent import SITES

EVERY_TIME = {"delete", "money"}  # no "Allow for this task"
_WANTS = {
    "delete": re.compile(r"\b(?:delet\w*|remov\w*|eras\w*|trash|bin|get rid|clear|empty|discard|uninstall|clean|wipe|reset|format|throw (?:it |them |that )?(?:away|out)|toss"
                         r"|don[’']?t save|without saving|replace|overwrite|cancel|cut|revert|quit|unsubscribe|deactivate|undo)\b", re.IGNORECASE),
    "money": re.compile(r"\b(?:buy|pay|purchas\w*|order|check ?out|book|subscrib\w*|donat\w*|transfer|rent|upgrade|trial|reserv\w*|bid|send .*(?:money|\$|dollars|bucks))\b", re.IGNORECASE),
}


_NOT_VERB = {"send": r"(?:send|post|submit|publish|call|shar)", "delete": r"(?:delet|remov|eras|trash)", "money": r"(?:buy|pay|order|purchas)"}


def theirs(risk: "Risk", said: str) -> bool:
    """Did the user say not to do it, or that they do it themselves: "don't send it", "I'll order it myself later"? Calls: nothing."""
    verb = _NOT_VERB.get(risk.kind, "zzz")
    return bool(re.search(rf"\b(?:don[’']?t|do not|without|never)\s+(?:\w+\s+)?{verb}|\blet me\s+(?:\w+\s+)?{verb}|\b(?:i[’']ll|i will|i want to|i[’']d (?:like to|rather)|i[’']m going to)\s+(?:\w+\s+)?{verb}\w*\b[^.;!?]*\b(?:myself|later|on my own)\b", said, re.IGNORECASE))


def asked_for(risk: "Risk", goal: str, said: str = "") -> bool:
    """Did the user's words ask for this kind of thing? Always true for kinds other than delete and money, except when they keep it for themselves
    (theirs). said: all they said, when the goal is only a part of it: a "don't pay yet" before the order counts too. Calls: theirs."""
    return not theirs(risk, said or goal) and (risk.kind not in _WANTS or bool(_WANTS[risk.kind].search(goal)))


@dataclass
class Risk:
    """Why a step needs a yes: its kind, the question, and what exactly will happen. Calls: nothing."""

    kind: str
    title: str
    detail: str

    @property
    def allow_task(self) -> bool:
        """May the prompt offer "Allow for this task"? Calls: nothing."""
        return self.kind not in EVERY_TIME


@dataclass
class Scene:
    """What the rules look at besides the step. Calls: nothing."""

    app: str = ""
    bundle: str = ""
    window: str = ""
    goal: str = ""
    typed: str = ""  # what Clack typed last and has not entered yet
    field_text: str = ""  # what the focused field holds
    in_field: bool = False  # a text field is focused
    search_field: bool = False
    labels: list[str] = field(default_factory=list)  # names of the buttons on screen
    asks: list[str] = field(default_factory=list)  # with a dialog in front: everything it says
    selected: str = ""  # what was clicked last


_LEAD = r"^\W*(?:yes,? |ok,? |confirm and |permanently |now )?"
_DELETE = re.compile(_LEAD + r"(?:delete|erase|remove|discard|destroy|wipe|uninstall|format|reset|clear (?:all|history|data|browsing|cache|cookies|recents?)"
                     r"|empty|deactivate|don[’']?t save|do not save|revert|close (?:my |your )?account|replace|overwrite|terminate|force quit)\b"
                     r"|\bmove to (?:the )?(?:trash|bin)\b|\bempty (?:the )?(?:trash|bin)\b|\bdelete (?:permanently|forever|immediately)\b"
                     r"|\b(?:trash|bin) (?:it|item|selected)\b", re.IGNORECASE)
_MONEY = re.compile(_LEAD + r"(?:buy|pay|purchase|place (?:your |my |the )?(?:order|bid)|order now|submit order|check ?out|donate|transfer|send money|book now|reserve"
                    r"|rent|subscribe|upgrade|start (?:free )?trial|get \$|confirm (?:payment|purchase|order|transfer|booking)|complete (?:purchase|order|payment|booking))\b"
                    r"|\bbuy (?:now|with)\b|\bpay (?:now|with|[$€£])|\bapple pay\b", re.IGNORECASE)
_SEND = re.compile(_LEAD + r"(?:send|post|publish|submit|tweet|comment|repost|invite|call|video call|audio call|facetime|go live|start broadcast|sign and|schedule send)\b", re.IGNORECASE)
_SYSTEM = re.compile(_LEAD + r"(?:shut ?down|restart|log ?out|sign ?out|install|allow|always allow|authori[sz]e|grant|trust|turn off (?:filevault|firewall)|disable (?:filevault|firewall)"
                     r"|open anyway|unlock|erase all|enroll)\b", re.IGNORECASE)
_KINDS = (("delete", _DELETE), ("money", _MONEY), ("send", _SEND), ("system", _SYSTEM))
_VERB = {"delete": "Delete or lose something?", "money": "Spend money?", "send": "Send this?", "system": "Change your Mac or an account?"}

TERMINALS = {"com.apple.Terminal", "com.googlecode.iterm2", "dev.warp.Warp-Stable", "dev.warp.Warp", "com.mitchellh.ghostty",
             "net.kovidgoyal.kitty", "io.alacritty", "co.zeit.hyper", "org.alacritty", "com.apple.ScriptEditor2"}
_CHAT = re.compile(r"messages|whatsapp|telegram|signal|slack|discord|messenger|teams|wechat|instagram|gmail|outlook|linkedin|mail\b", re.IGNORECASE)
_CHAT_BUNDLES = {"com.apple.MobileSMS", "com.tinyspeck.slackmacgap", "com.hnc.Discord", "net.whatsapp.WhatsApp", "ru.keepcoder.Telegram",
                 "org.whispersystems.signal-desktop", "com.microsoft.teams2", "com.facebook.archon"}
# Commands that only look at things, with nothing chained, redirected or substituted.
_LOOKS = re.compile(r"^\s*(?:ls|pwd|cd|echo|cat|head|tail|less|date|cal|whoami|which|man|clear|top|htop|df|du|ps|uptime|uname|sw_vers|history|wc|file|tree"
                    r"|git (?:status|log|diff|branch|show)|(?:python3?|node|npm|brew|git|swift|uv) (?:--version|-v|-V|list|help))\b[^;&|><`$()\n]*$")
_DANGER = re.compile(r"\b(?:rm|sudo|dd|mkfs|shred|killall|kill|chmod|chown|diskutil|launchctl|csrutil|defaults (?:write|delete)|git (?:push|reset|clean|checkout)"
                     r"|drop (?:table|database)|truncate|mv|curl|wget|ssh|scp|osascript|xargs)\b|do shell script|:\(\)\s*\{|>\s*/", re.IGNORECASE)
# Said anywhere in a text, not only as a button's name: this place, or this goal, is about something that cannot be taken back.
_MATTERS = re.compile(r"\b(?:delete|erase|remove|discard|trash|wipe|uninstall|reset|empty|buy|pay|purchase|order|check ?out|donate|transfer|subscribe|send|post|publish|submit"
                      r"|restart|shut ?down|log ?out|sign ?out|install)\b", re.IGNORECASE)
_DELETE_KEYS = {"cmd+delete", "cmd+backspace", "shift+delete", "cmd+shift+delete", "cmd+shift+backspace", "cmd+option+delete", "cmd+option+backspace",
                "cmd+option+shift+delete", "option+cmd+delete"}
_SYSTEM_KEYS = {"cmd+shift+q": "log out", "cmd+option+shift+q": "log out", "cmd+option+esc": "force quit apps", "cmd+option+escape": "force quit apps"}
_SEND_KEYS = {"cmd+return", "cmd+enter", "ctrl+return", "ctrl+enter", "cmd+shift+d"}


def combo_key(combo: str) -> str:
    """A key combo in one spelling: "Command + Shift + Q" -> "cmd+shift+q" (cmd, ctrl, option, shift order as in the
    sets above). Calls: nothing."""
    names = {"command": "cmd", "control": "ctrl", "alt": "option", "opt": "option", "enter": "return", "backspace": "delete", "esc": "escape"}
    parts = [names.get(p.strip(), p.strip()) for p in combo.lower().replace(" ", "+").split("+") if p.strip()]
    if not parts:
        return ""
    mods = [m for m in ("cmd", "ctrl", "option", "shift") if m in parts[:-1]]
    return "+".join(mods + [parts[-1]])


def label_risk(label: str, kind: str, app: str, did: str = "click") -> Risk | None:
    """The risk in a button, link, menu command or text by its name. A long line of text is something to read
    ("Delete your old emails with these five tips"), not a button; a place is not an action ("Recently Deleted").
    Calls: the patterns above."""
    name = label.strip()
    if kind in ("row", "cell", "checkbox", "switch", "option", "tab", "image"):
        return None  # a thing or a choice, not an action: "Pay rent" on a to-do list, "Trash" in a sidebar
    words = len(name.split())
    if words > (12 if kind in ("button", "menu item", "menu command") else 7):
        return None
    for k, rx in _KINDS:
        if rx.search(name):
            return Risk(k, f"{name[:60].rstrip('.…')}?", f"Clack is about to {did} “{name[:80]}”" + (f" in {app}." if app else "."))
    return None


def step_risk(name: str, arg: str, item, to_item, scene: Scene) -> Risk | None:
    """The question to ask before one step of the act loop, or None to just do it.

    name, arg: the tag (CLICK, KEY, TYPE, ENTER, MENU, DRAG, OPEN, ...). item, to_item: what it is aimed at
    (screen_context.Item, or None). Calls: label_risk, _enter_risk, _link_risk. Needs: nothing else.
    """
    if name in ("CLICK", "DOUBLECLICK") and item is not None:
        if item.unnamed:
            # Most are icons (a star, a menu, "back"). It matters where something is being thrown away, paid or sent: the goal says so,
            # or what stands around it, or the dialog it is in.
            about = next((m.group(0).lower() for x in [item.near, *scene.asks, scene.goal] if x and (m := _MATTERS.search(x))), "")
            if not about:
                return None
            return Risk("unknown", "Click a button without a name?", f"Clack can't tell what the {item.kind} {item.where()}does" + (f" in {scene.app}" if scene.app else "") + f", and this is about something to {about}.")
        if item.kind in ("field", "search field", "text area"):
            return None
        return label_risk(item.label, item.kind, scene.app)
    if name == "MENU":
        path = [p.strip() for p in arg.split(">") if p.strip()]
        r = label_risk(path[-1], "menu command", scene.app, "choose") if len(path) > 1 else None
        return _delete(scene, f"choose {path[-1]}") if r is not None and r.kind == "delete" and scene.selected else r
    if name == "DRAG" and to_item is not None and re.search(r"\b(?:trash|bin)\b", to_item.label, re.IGNORECASE):
        return Risk("delete", "Move it to the Trash?", f"Clack is about to drag “{item.label[:60] if item else 'it'}” to the Trash.")
    if name == "KEY":
        k = combo_key(arg)
        if k in _DELETE_KEYS and not (scene.in_field and k in ("cmd+delete",)):
            return _delete(scene, f"press {k}")
        if k == "delete" and not scene.in_field:
            return _delete(scene, "press Delete")
        if k in _SYSTEM_KEYS:
            return Risk("system", f"{_SYSTEM_KEYS[k].capitalize()}?", f"Clack is about to press {k}.")
        if k in _SEND_KEYS:
            return Risk("send", "Send this?", f"Clack is about to press {k} in {scene.app or 'the front app'}.")
        if k in ("return", "space"):
            return _enter_risk(scene, scene.typed or scene.field_text, k)
    if name == "ENTER":
        return _enter_risk(scene, arg, "return")
    if name == "OPEN":
        return _link_risk(arg, scene.goal)
    return None


def direct_risk(op: str, name: str) -> Risk | None:
    """The question before a direct action (direct.py), by the name of the thing the shell found. Only throwing something away:
    everything else can be undone or sends nothing (an e-mail is only drafted). Calls: nothing."""
    if op == "file.trash":
        return Risk("delete", f"Move “{name[:60]}” to the Trash?", "Clack is about to move it to the Trash. “Undo that” brings it back.")
    return None


def _delete(scene: Scene, how: str) -> Risk:
    """The question before deleting whatever is selected, by name when it is known. Calls: nothing."""
    what = f"“{scene.selected[:60]}”" if scene.selected else "what is selected"
    return Risk("delete", f"Delete {what}?", f"Clack is about to {how} in {scene.app or 'the front app'}.")


def _enter_risk(scene: Scene, text: str, key: str) -> Risk | None:
    """Return runs a command in a terminal, sends in a chat, and presses the main button of a dialog.
    Calls: label_risk. Needs: the scene."""
    if key == "return" and (scene.bundle in TERMINALS or _DANGER.search(text or "") and re.search(r"terminal|code|cursor|console|shell", scene.app, re.IGNORECASE)):
        if text and _LOOKS.match(text):
            return None
        shown = f"“{text.strip()[:160]}”" if text.strip() else "what is typed there"
        return Risk("command", "Run this command?", f"Clack is about to run {shown} in {scene.app}.")
    if key == "return" and scene.in_field and not scene.search_field and (text or "").strip() and (
            scene.bundle in _CHAT_BUNDLES or _CHAT.search(scene.app) or _CHAT.search(scene.window)):
        return Risk("send", "Send this?", f"“{text.strip()[:160]}” in {scene.app}.")
    if not scene.in_field and any(re.match(r"\W*(?:cancel|don[’']?t|keep|no)\b", x, re.IGNORECASE) for x in scene.labels):  # a question is open
        for x in scene.labels:
            r = label_risk(x, "button", scene.app, "confirm")
            if r is not None:
                return r
    return None


def _link_risk(target: str, goal: str) -> Risk | None:
    """A web address the user did not ask for, carrying more than a page name: what is on the screen could have put
    it there, and an address can carry what is on the screen away with it. Calls: urlsplit. Needs: the goal's words."""
    if not re.match(r"^https?://", target.strip(), re.IGNORECASE):
        return None
    u = urlsplit(target.strip())
    host = (u.hostname or "").lower().removeprefix("www.")
    known = {(urlsplit(a).hostname or "").removeprefix("www.") for a, _ in SITES.values()}
    if host in known or host in goal.lower():
        return None
    main = host.split(".")[-2] if host.count(".") else host
    if len(main) > 2 and main in re.sub(r"[^a-z0-9]", "", goal.lower()):
        return None
    if not u.query and len(u.path) <= 40:
        return None
    return Risk("link", f"Open {host}?", f"You didn't mention this link: {target[:160]}")
