"""Permission gate for agent tools (BUILD.md 17.2, 17.3). Policy logic is pure.

Tiers:
  auto      run without asking
  ask       ask every time (Allow once / Always allow for this job / Not now)
  ask_once  ask once per conversation (job); then allowed
  always    destructive or outward actions: ask every time, never "always allow"
Declined requests stay declined for 30 minutes for the same tool + target.

Calls: re and time only.
Needs: nothing from other Sidekick files.
Used by: agents/loop.py (PermissionPolicy per job, voice answers),
    agents/tools/builtin.py (shell deny list, AppleScript tiers).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

DECLINE_TTL_S = 30 * 60

YES = {"yes", "yeah", "yep", "sure", "allow", "allow it", "ok", "okay", "go ahead", "do it", "allow once", "once"}
ALWAYS = {"always", "always allow", "allow always"}
NO = {"no", "nope", "deny", "don't", "do not", "stop", "not now", "cancel"}

SHELL_DENY = [
    r"\brm\s+-[a-z]*r[a-z]*f?\s+/(\s|$)", r"\brm\s+-[a-z]*f[a-z]*r\s+/(\s|$)", r"\bsudo\b", r"curl[^|]*\|\s*(ba|z)?sh",
    r"wget[^|]*\|\s*(ba|z)?sh", r"\bmkfs", r"\bdd\s+if=", r":\(\)\s*\{", r"\bshutdown\b", r"\breboot\b",
    r"chmod\s+-R\s+777\s+/", r">\s*/dev/(r?disk|sd)", r"\bdiskutil\s+(erase|zero)", r"\blaunchctl\b", r"\bcsrutil\b",
]
OUTWARD_SCRIPT = re.compile(
    r"\b(send|delete|remove|empty trash|erase|attendee|invite|post|submit|purchase|buy|pay)\b", re.IGNORECASE)
WRITE_SCRIPT = re.compile(r"\b(make new|set |move|duplicate|save|create|close|quit|open|activate|delete)\b", re.IGNORECASE)


def parse_voice_answer(text: str) -> str | None:
    """Map a spoken answer to once / always / deny, or None if it is not an answer.

    Calls: nothing. Needs: the transcript of a talk turn taken while a permission
        prompt is pending (agents/loop.py).
    """
    t = re.sub(r"[^a-z' ]", "", text.lower()).strip()
    if not t:
        return None
    if t in ALWAYS or t.startswith("always"):
        return "always"
    if t in NO or t.startswith(("no ", "don't", "do not", "not now")):
        return "deny"
    if t in YES or t.startswith(("yes", "allow", "sure", "go ahead", "ok")):
        return "once"
    return None


def shell_denied(cmd: str) -> str | None:
    """Return the deny-list pattern a shell command matches, or None if allowed.

    Calls: nothing. Needs: nothing; used by the shell tool in agents/tools/builtin.py.
    """
    for pat in SHELL_DENY:
        if re.search(pat, cmd):
            return pat
    return None


def applescript_tier(script: str) -> str:
    """Tier for an AppleScript: "always" for outward/destructive verbs, "ask" for writes, else "auto".

    Calls: nothing. Needs: nothing; used by the applescript tool in agents/tools/builtin.py.
    """
    if OUTWARD_SCRIPT.search(script):
        return "always"
    if WRITE_SCRIPT.search(script):
        return "ask"
    return "auto"


@dataclass
class PermissionPolicy:
    """Per-job permission memory.

    Calls: nothing. Needs: tier and target from each Tool (agents/tools/builtin.py).
    """

    allowed: set[str] = field(default_factory=set)  # "always" grants and ask_once grants, by tool or tool:target
    declined: dict[str, float] = field(default_factory=dict)  # key -> time declined

    @staticmethod
    def key(tool: str, target: str = "") -> str:
        """Memory key: "tool" or "tool:target". Calls: nothing. Needs: nothing."""
        return f"{tool}:{target}" if target else tool

    def needs_prompt(self, tool: str, tier: str, target: str = "", now: float | None = None) -> str:
        """Return 'allow', 'deny' (recently declined) or 'ask'.

        Calls: key. Needs: the tool's tier and target.
        """
        now = time.time() if now is None else now
        k = self.key(tool, target)
        t = self.declined.get(k)
        if t is not None and now - t < DECLINE_TTL_S:
            return "deny"
        if tier == "auto":
            return "allow"
        if tier == "always":
            return "ask"
        if tool in self.allowed or k in self.allowed:
            return "allow"
        return "ask"

    def record(self, tool: str, tier: str, decision: str, target: str = "", now: float | None = None) -> bool:
        """Store a decision. Returns True if the action may run.

        Calls: key. Needs: the user's decision from permission.response or a voice answer.
        """
        now = time.time() if now is None else now
        if decision == "deny":
            self.declined[self.key(tool, target)] = now
            return False
        if decision == "always" and tier != "always":
            self.allowed.add(tool)
        elif tier == "ask_once":
            self.allowed.add(tool)
        return True
