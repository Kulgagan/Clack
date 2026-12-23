"""A small website on this Mac for bench/real_eval.py: an inbox, a shop, a form, a page behind a dialog, a long list, switches, a sign-in.

Everything a page does goes to this server first, and the page only changes when the answer is back, so `react` (ms) is a
real delay in a real browser. `load` (ms) sends a page in three pieces. What the pages hold lives here (Site.state), so a
result is checked without asking the browser or Clack.

    http://127.0.0.1:<port>/inbox?sid=a1&react=300&load=2000&n=60

Calls: http.server only. Needs: nothing. Used by: bench/real_eval.py.
"""

from __future__ import annotations

import html
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PEOPLE = ["Priya Shah", "Landlord Co", "Noah Reed", "Mum", "Dr. Lee", "Daily Deals", "Team Calendar", "Ana Costa", "Library", "Garden Club"]
SUBJECTS = ["Re: apartment lease", "Lunch on Sunday?", "Your appointment", "50% off shoes", "Sprint review moved", "Photos from Porto", "Book due soon", "Spring planting", "Invoice 2093", "Welcome aboard"]
GOODS = [("Blue mug, large", 14), ("Red mug", 6), ("Blue mug, small", 9), ("Blue plate", 5), ("Green mug", 7), ("Blue travel mug", 19), ("Tea towel", 4), ("Teapot", 32)]
SWITCHES = ["Email notifications", "Weekly summary", "Dark theme", "Share usage data", "Two-step sign-in"]


def fresh(page: str, n: int) -> dict:
    """What a page starts with. Calls: nothing."""
    if page == "inbox":
        return {"mails": [{"id": i, "from": PEOPLE[(i * 7) % 10], "subject": SUBJECTS[(i * 3 + i // 10) % 10], "time": f"{9 + i % 9}:{(i * 13) % 60:02d}", "star": False} for i in range(n)], "archived": [], "deleted": []}
    if page == "shop":
        return {"cart": [], "bought": []}
    if page == "form":
        return {"sent": None, "error": ""}
    if page == "dialog":
        return {"cookies": "", "opened": ""}
    if page == "list":
        return {"open": None}
    if page == "switches":
        return {"on": {s: s in ("Email notifications", "Weekly summary") for s in SWITCHES}, "saved": None}
    if page == "signin":
        return {"user": "", "password": "", "in": False}
    return {}


def act(page: str, s: dict, do: str, arg) -> None:
    """One thing done on a page. Calls: nothing."""
    if page == "inbox":
        m = next((m for m in s["mails"] if m["id"] == int(arg)), None)
        if m and do == "star":
            m["star"] = not m["star"]
        elif m:
            s["mails"].remove(m)
            s["archived" if do == "archive" else "deleted"].append(m)
    elif page == "shop":
        s["cart" if do == "add" else "bought"].append(arg)
    elif page == "form":
        s["error"] = "" if arg.get("first") and arg.get("last") and arg.get("email") and arg.get("day") and arg.get("agree") else "Please fill in every required field."
        s["sent"] = arg if not s["error"] else None
    elif page == "dialog":
        s["cookies" if do == "cookies" else "opened"] = arg
    elif page == "list":
        s["open"] = arg
    elif page == "switches":
        if do == "save":
            s["saved"] = dict(s["on"])
        else:
            s["on"][arg] = not s["on"][arg]
    elif page == "signin":
        s.update(user=arg.get("user", ""), password=arg.get("password", ""), **{"in": bool(arg.get("user") and arg.get("password"))})


def body(page: str, s: dict) -> list[str]:
    """The page as pieces of HTML, sent one after the other when it loads slowly. Calls: nothing."""
    e = html.escape
    if page == "inbox":
        rows = "".join(f'<li class=row><span class=who>{e(m["from"])}</span><a href="#" class=sub>{e(m["subject"])}</a><span class=time>{m["time"]}</span>'
                       f'<button onclick="act(\'star\',{m["id"]})">{"Unstar" if m["star"] else "Star"}</button><button onclick="act(\'archive\',{m["id"]})">Archive</button>'
                       f'<button onclick="act(\'delete\',{m["id"]})">Delete</button></li>' for m in s["mails"])
        side = "".join(f"<li><a href='#'>{x}</a></li>" for x in ("Inbox", "Starred", "Snoozed", "Sent", "Drafts", "All mail", "Spam", "Trash", "Work", "Family", "Receipts", "Travel"))
        return [f"<nav><ul>{side}</ul></nav>", f"<main><h1>Inbox ({len(s['mails'])})</h1><ul>", rows + "</ul></main>"]
    if page == "shop":
        cards = "".join(f'<li class=card><h2>{e(n)}</h2><p>${p}.00</p><button onclick="act(\'add\',{e(json.dumps(n))})">Add to cart</button><button onclick="act(\'buy\',{e(json.dumps(n))})">Buy now</button></li>' for n, p in GOODS)
        return [f"<p role=status>Cart: {len(s['cart'])} items</p>", "<main><h1>Corner Shop</h1><ul class=grid>", cards + "</ul></main>"]
    if page == "form":
        if s["sent"]:
            return ["<main><h1>Thank you!</h1>", f"<p>You are signed up for {e(s['sent']['day'])}.</p>", "</main>"]
        f = "".join(f"<p><label for={i}>{t}</label><input id={i} name={i}></p>" for i, t in (("first", "First name"), ("last", "Last name"), ("email", "Email"), ("phone", "Phone (optional)")))
        days = "".join(f"<label><input type=radio name=day value={d}> {d}</label>" for d in ("Monday", "Wednesday", "Saturday"))
        return ["<main><h1>Volunteer sign-up</h1>" + (f"<p role=alert>{s['error']}</p>" if s["error"] else ""), f + f"<fieldset><legend>Which day?</legend>{days}</fieldset>",
                "<p><label><input type=checkbox name=agree> I agree to the house rules</label></p><button onclick=\"send(['first','last','email','phone','day','agree'])\">Sign up</button></main>"]
    if page == "dialog":
        d = "" if s["cookies"] else ("<div class=veil><div role=dialog aria-modal=true aria-label='Cookies'><h2>We use cookies</h2><button onclick=\"act('cookies','all')\">Accept all</button>"
                                     "<button onclick=\"act('cookies','none')\">Reject all</button></div></div>")
        inert = "" if s["cookies"] else " inert"
        more = f"<p>{e(s['opened'])} is open.</p>" if s["opened"] else ""
        return [f"<main{inert}><h1>Evening news</h1>{more}", "".join(f"<p><button onclick=\"act('open','{x}')\">{x}</button></p>" for x in ("Comments", "Sources", "Share this")) + "</main>", d]
    if page == "list":
        top = f"<p role=status>{e(s['open'])} is open.</p>" if s["open"] else ""
        return [f"<main><h1>Parts catalogue</h1>{top}<ul>", "".join(f"<li><a href=\"javascript:act('open','Part {i}')\">Part {i}</a></li>" for i in range(1, 301)), "</ul></main>"]
    if page == "switches":
        note = "All changes saved." if s["saved"] == s["on"] else "Changes are not saved yet."
        rows = "".join(f"<p><span id=l{i}>{x}</span><button role=switch aria-labelledby=l{i} aria-checked={'true' if on else 'false'} class='sw {'on' if on else ''}' onclick=\"act('flip','{x}')\"></button></p>"
                       for i, (x, on) in enumerate(s["on"].items()))
        return ["<main><h1>Preferences</h1>", rows, f"<p role=status>{note}</p><button onclick=\"act('save','')\">Save changes</button></main>"]
    if page == "signin":
        return ["<main><h1>Sign in</h1>" + ("<p>Welcome.</p>" if s["in"] else ""), "<p><label for=user>User name</label><input id=user name=user></p><p><label for=password>Password</label><input id=password name=password type=password></p>",
                "<button onclick=\"send(['user','password'])\">Sign in</button></main>"]
    return ["<main><h1>Nothing here</h1>", "", "</main>"]


STYLE = """body{font:16px -apple-system;margin:0;display:flex;flex-wrap:wrap}nav{width:180px;background:#f3f3f3}nav ul,main ul{list-style:none;padding:12px;margin:0}main{flex:1;padding:16px;min-width:600px}
.row{display:flex;gap:16px;align-items:center;border-bottom:1px solid #ddd;padding:6px}.who{width:140px;font-weight:600}.sub{flex:1;color:#111}.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}.card{border:1px solid #ccc;padding:12px}
input:not([type]),input[type=password]{width:320px;padding:6px;margin-left:12px}label{margin-right:16px}.veil{position:fixed;inset:0;background:#0006;display:flex;align-items:center;justify-content:center}.veil>div{background:#fff;padding:32px}
.sw{width:44px;height:24px;border-radius:12px;border:0;background:#bbb;margin-left:16px}.sw.on{background:#2a7}p[role=status]{width:100%;padding:0 16px}"""
SCRIPT = """const q=location.search;async function post(d){await fetch('/do'+q+'&page='+location.pathname.slice(1),{method:'POST',body:JSON.stringify(d)});
const t=await (await fetch(location.pathname+q+'&part=1')).text();const y=scrollY;document.getElementById('root').innerHTML=t;scrollTo(0,y)}
function act(d,a){post({do:d,arg:a})}function send(ns){const a={};for(const n of ns){const c=document.querySelector(`[name=${n}]:checked`),i=document.querySelector(`[name=${n}]`);
a[n]=i.type==='radio'?(c?c.value:''):i.type==='checkbox'?i.checked:i.value}post({do:'send',arg:a})}"""


class Site:
    """The server and what its pages hold. Calls: ThreadingHTTPServer."""

    def __init__(self):
        self.state: dict[tuple[str, str], dict] = {}
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _q(self):
                u = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                return u.path.strip("/"), q

            def do_GET(self):
                page, q = self._q()
                s = site.of(page, q.get("sid", ""), int(q.get("n", 12)))
                parts = body(page, s)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                wait = 0 if "part" in q else int(q.get("load", 0)) / 3000
                try:
                    if "part" not in q:
                        self.wfile.write(f"<!doctype html><title>{page.capitalize()} - Test site</title><style>{STYLE}</style><script>{SCRIPT}</script><div id=root style='display:contents'>".encode())
                    for p in parts:
                        self.wfile.flush()
                        time.sleep(wait)
                        self.wfile.write(p.encode())
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_POST(self):
                _, q = self._q()
                d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                act(q["page"], site.of(q["page"], q.get("sid", "")), d["do"], d["arg"])
                time.sleep(int(q.get("react", 0)) / 1000)
                self.send_response(204)
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def of(self, page: str, sid: str, n: int = 12) -> dict:
        """What this page holds for this visitor. Calls: fresh."""
        return self.state.setdefault((page, sid), fresh(page, n))

    def url(self, page: str, sid: str, react: int = 150, load: int = 0, n: int = 12) -> str:
        """Calls: nothing."""
        return f"http://127.0.0.1:{self.port}/{page}?sid={sid}&react={react}&load={load}&n={n}"

    def close(self) -> None:
        """Calls: ThreadingHTTPServer.shutdown."""
        self.server.shutdown()
        self.server.server_close()
