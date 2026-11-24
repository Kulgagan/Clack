"""LLM cleanup of dictated text with the small model (BUILD.md 15.3)."""

from __future__ import annotations

import asyncio
import logging

from ..llm.engine import ChatMessage, GenParams
from ..prompt.builder import load_prompt

log = logging.getLogger(__name__)

TIMEOUT_S = 1.2


def cleanup_system_prompt(vocab: list[str], app_name: str) -> str:
    tpl = load_prompt("cleanup_prompt.md")
    v = ", ".join(vocab[:100]) if vocab else "(none)"
    return tpl.replace("{VOCAB}", v).replace("{APP_NAME}", app_name or "a text field").strip()


async def clean_text(engine, raw: str, *, vocab: list[str], app_name: str, sampling: dict,
                     timeout_s: float = TIMEOUT_S) -> str | None:
    """Return cleaned text, or None on timeout/error (caller falls back to raw)."""
    n_tok = max(8, len(raw) // 3)
    params = GenParams.from_sampling(sampling, max_tokens=2 * n_tok + 20, timeout_s=timeout_s, presence_penalty=0.0)
    msgs = [ChatMessage("system", cleanup_system_prompt(vocab, app_name)), ChatMessage("user", raw)]
    try:
        out = await engine.complete(msgs, params)
    except (asyncio.TimeoutError, TimeoutError):
        log.info("cleanup timed out, using raw text")
        return None
    except Exception:  # noqa: BLE001
        log.exception("cleanup failed")
        return None
    return out.strip()
