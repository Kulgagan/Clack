"""The test website of bench/real_eval.py: what a page does reaches its state, late when asked to."""

import asyncio
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "bench"))
import clack_site as S  # noqa: E402


def get(url: str) -> str:
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read().decode()


def post(site, page: str, sid: str, do: str, arg) -> None:
    req = urllib.request.Request(f"http://127.0.0.1:{site.port}/do?sid={sid}&react=0&page={page}", data=json.dumps({"do": do, "arg": arg}).encode(), method="POST")
    urllib.request.urlopen(req, timeout=10).close()


def test_every_page_answers_and_keeps_its_state():
    site = S.Site()
    try:
        assert "Re: apartment lease" in get(site.url("inbox", "a", n=40)) and get(site.url("inbox", "a", n=40)).count("class=row") == 40
        first = site.of("inbox", "a")["mails"][0]["id"]
        post(site, "inbox", "a", "archive", first)
        assert [m["id"] for m in site.of("inbox", "a")["archived"]] == [first] and len(site.of("inbox", "b")["mails"]) == 12
        post(site, "shop", "a", "add", "Red mug")
        assert site.of("shop", "a")["cart"] == ["Red mug"] and "Cart: 1 items" in get(site.url("shop", "a"))
        post(site, "form", "a", "send", {"first": "Ada"})
        assert "every required field" in get(site.url("form", "a")) and site.of("form", "a")["sent"] is None
        assert "role=dialog" in get(site.url("dialog", "a"))
        post(site, "dialog", "a", "cookies", "none")
        assert "role=dialog" not in get(site.url("dialog", "a"))
        assert get(site.url("list", "a")).count("<li>") == 300
        post(site, "switches", "a", "flip", "Dark theme")
        assert site.of("switches", "a")["on"]["Dark theme"] and "not saved yet" in get(site.url("switches", "a"))
        t = time.monotonic()
        get(site.url("shop", "a", load=600))
        assert time.monotonic() - t >= 0.55
    finally:
        site.close()


def test_the_bench_only_acts_in_windows_of_its_own():
    """The owner's own browser had a window called "Inbox" in front, and the bench took it for the test's page. Nothing was clicked, by luck."""
    from clack_brain import protocol as P
    from real_shell import RealShell

    shell = RealShell(Path("/nowhere/Clack.app"))
    shell.mine = {"Google Chrome": ("- Test site",), "Chess": ()}
    sent = []

    async def app(m):
        sent.append(m.type)
        shell.requests.resolve(P.DriveResult(request_id=m.request_id, ok=True))

    shell.requests._send = app
    press = P.DriveAction(request_id="1", action="press", label="Star")
    for front, title, ok, over in (("Google Chrome", "Inbox - Test site - Google Chrome", True, False), ("Google Chrome", "Inbox (3) - Mail - Google Chrome", False, False),
                                   ("Chess", "Game 1", True, False), ("Code", "Inbox - Test site", False, True)):
        shell.front, shell.title, shell.killed = front, title, ""
        assert asyncio.run(shell.ask(press)).ok is ok and bool(shell.killed) is over, front
    assert len(sent) == 2
