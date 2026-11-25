"""Engine over any OpenAI-compatible /v1/chat/completions server (BUILD.md 7.4).

extend/mark/rollback only buffer messages. Whether the server reuses its
prompt cache is up to the server (llama-server, LM Studio, Ollama).

Used for the Quality profile's Qwen3.8-27B (Ollama by default). With
runtime = "managed" it also starts and stops llama-server itself.

Calls: the `openai` AsyncOpenAI client, httpx (Ollama load/unload endpoints),
    subprocess (managed llama-server), llm.engine helpers (apply_fragment,
    full_messages, to_openai_messages, parse_xml_tool_calls).
Needs: base_url, model_name, supports_json_schema and managed_cmd from
    config/models.toml (passed by llm/factory.py); a running server (Ollama) or a
    llama-server command for managed mode.
Used by: llm/factory.make_engine, and then like any engine by turn.py,
    agents/loop.py, scene3d, memory and dictation.
"""

from __future__ import annotations

import asyncio
import logging
import shlex
import subprocess
import time
import uuid
from typing import Any, AsyncIterator

from .engine import (
    ChatMessage,
    ConvHandle,
    Fragment,
    GenParams,
    GenStats,
    MarkId,
    apply_fragment,
    full_messages,
    to_openai_messages,
)

log = logging.getLogger(__name__)


class OpenAICompatEngine:
    """HTTP engine: buffers the conversation and sends it whole on each generation.

    Calls: openai.AsyncOpenAI, httpx, subprocess. Needs: server details from models.toml.
    """

    supports_staged_prefill = False

    def __init__(
        self,
        base_url: str,
        model_name: str,
        *,
        name: str = "openai_compat",
        supports_json_schema: bool = False,
        extra_body: dict[str, Any] | None = None,
        managed_cmd: str | None = None,
        api_key: str = "sk-local",
    ) -> None:
        """Create the HTTP client; detects Ollama by its default port 11434.

        Calls: openai.AsyncOpenAI. Needs: base_url and model_name from models.toml.
        """
        from openai import AsyncOpenAI

        self.name = name
        self.base_url = base_url
        self.model_name = model_name
        self.supports_json_schema = supports_json_schema
        self.extra_body = extra_body or {}
        self.managed_cmd = managed_cmd
        self._proc: subprocess.Popen | None = None
        self.client = AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=600)
        self._streams: dict[str, Any] = {}
        self.is_ollama = ":11434" in base_url

    # ------------------------------------------------------------- runtime
    async def start_managed(self, wait_s: float = 120) -> None:
        """Start the managed server command and wait up to wait_s for it to answer.

        Calls: subprocess.Popen, healthy. Needs: managed_cmd (models.toml, runtime = "managed").
        """
        if not self.managed_cmd or self._proc:
            return
        import os

        cmd = [os.path.expanduser(a) for a in shlex.split(self.managed_cmd)]
        self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        t0 = time.monotonic()
        while time.monotonic() - t0 < wait_s:
            if await self.healthy():
                return
            await asyncio.sleep(1)
        raise RuntimeError("managed llama-server did not become healthy")

    def stop_managed(self) -> None:
        """Terminate the managed server (kill after 10 s). Calls: subprocess. Needs: nothing."""
        if self._proc:
            self._proc.terminate()
            try:
                self._proc.wait(10)
            except subprocess.TimeoutExpired:
                self._proc.kill()
            self._proc = None

    async def healthy(self) -> bool:
        """True if the server answers GET /v1/models. Calls: client.models.list. Needs: nothing."""
        try:
            await self.client.models.list()
            return True
        except Exception:  # noqa: BLE001
            return False

    async def load(self) -> None:
        """Ask the server to load the model now (Ollama: an empty generate call).

        Calls: start_managed (managed mode), httpx POST /api/generate (Ollama, keep_alive 30m).
        Needs: the server reachable at base_url.
        """
        if self.managed_cmd:
            await self.start_managed()
        if self.is_ollama:
            import httpx

            root = self.base_url.rsplit("/v1", 1)[0]
            async with httpx.AsyncClient(timeout=600) as c:
                await c.post(f"{root}/api/generate", json={"model": self.model_name, "keep_alive": "30m"})

    async def unload(self) -> None:
        """Free the model (Ollama keep_alive 0) and stop a managed server.

        Calls: httpx POST /api/generate, stop_managed. Needs: nothing else.
        """
        if self.is_ollama:
            import httpx

            root = self.base_url.rsplit("/v1", 1)[0]
            async with httpx.AsyncClient(timeout=60) as c:
                await c.post(f"{root}/api/generate", json={"model": self.model_name, "keep_alive": 0})
        self.stop_managed()

    # ---------------------------------------------------------- Engine API
    async def open_conversation(self, l1: list[ChatMessage], stable_prefix: str | None = None) -> ConvHandle:
        """New conversation holding the L1 messages (stable_prefix is an MLX cache hint, unused here).
        Calls: nothing. Needs: L1 from prompt/builder.py."""
        return ConvHandle(id=uuid.uuid4().hex[:12], messages=list(l1))

    async def extend(self, conv: ConvHandle, fragment: Fragment) -> None:
        """Buffer more prompt (nothing is sent yet). Calls: llm.engine.apply_fragment. Needs: nothing."""
        apply_fragment(conv, fragment)

    async def mark(self, conv: ConvHandle, keep: bool = False) -> MarkId:
        """Snapshot the buffered messages. Calls: nothing. Needs: nothing."""
        return MarkId(tuple(conv.messages), tuple(conv.open_parts))

    async def fork(self, conv: ConvHandle, mark: MarkId) -> ConvHandle:
        """A copy of the conversation at a mark (used by vision/ground.py). Calls: nothing. Needs: nothing."""
        return ConvHandle(id=conv.id + "-fork", messages=list(mark.messages), open_parts=list(mark.open_parts))

    async def rollback(self, conv: ConvHandle, mark: MarkId) -> None:
        """Restore the buffered messages from a mark. Calls: nothing. Needs: nothing."""
        conv.messages = list(mark.messages)
        conv.open_parts = list(mark.open_parts)

    async def cancel(self, conv: ConvHandle) -> None:
        """Close the open response stream for this conversation. Calls: stream.close. Needs: nothing."""
        stream = self._streams.pop(conv.id, None)
        if stream is not None:
            try:
                await stream.close()
            except Exception:  # noqa: BLE001
                pass

    def _body(self, params: GenParams, json_schema: dict | None) -> tuple[dict, dict]:
        """Build request keyword args and extra_body (top_k, min_p, thinking switch, JSON schema).

        On Ollama, thinking off is sent as reasoning_effort "none". Note: no
        context size (num_ctx) is sent, so Ollama uses its own default context.

        Calls: nothing. Needs: GenParams; supports_json_schema from models.toml.
        """
        kw: dict[str, Any] = dict(
            model=self.model_name,
            max_tokens=params.max_tokens,
            temperature=params.temperature,
            top_p=params.top_p,
            presence_penalty=params.presence_penalty,
        )
        if params.stop:
            kw["stop"] = params.stop
        extra = dict(self.extra_body)
        extra["top_k"] = params.top_k
        extra["min_p"] = params.min_p
        extra.setdefault("chat_template_kwargs", {})["enable_thinking"] = params.enable_thinking
        if self.is_ollama:
            # Ollama's OpenAI layer reads "reasoning_effort"/"think"; turn thinking off.
            if not params.enable_thinking:
                kw["reasoning_effort"] = "none"
        if params.reasoning_effort and params.enable_thinking:
            kw["reasoning_effort"] = params.reasoning_effort
        if json_schema is not None and self.supports_json_schema:
            kw["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "out", "schema": json_schema, "strict": True},
            }
        return kw, extra

    def generate(self, conv: ConvHandle, final: Fragment, params: GenParams) -> AsyncIterator[str]:
        """Close the user message and stream the reply.

        Calls: apply_fragment, full_messages, _stream. Needs: the final fragment from turn.py.
        """
        apply_fragment(conv, final)
        msgs = full_messages(conv)
        conv.messages = msgs
        conv.open_parts = []
        return self._stream(conv, msgs, params)

    async def _stream(self, conv: ConvHandle, msgs: list[ChatMessage], params: GenParams) -> AsyncIterator[str]:
        """Stream a chat completion, yielding text pieces and recording GenStats.

        Calls: _body, client.chat.completions.create(stream=True), to_openai_messages.
        Needs: a reachable server.
        """
        stats = GenStats()
        conv.last_stats = stats
        kw, extra = self._body(params, None)
        t0 = time.monotonic()
        stream = await self.client.chat.completions.create(
            messages=to_openai_messages(msgs), stream=True, extra_body=extra,
            stream_options={"include_usage": True}, **kw,
        )
        self._streams[conv.id] = stream
        n = 0
        t_first = None
        try:
            async for ev in stream:
                if getattr(ev, "usage", None):
                    u = ev.usage
                    stats.prefill_tokens_new = getattr(u, "prompt_tokens", 0) or 0
                    details = getattr(u, "prompt_tokens_details", None)
                    cached = getattr(details, "cached_tokens", 0) if details else 0
                    stats.prefill_tokens_cached = cached or 0
                    stats.prefill_tokens_new -= stats.prefill_tokens_cached
                if not ev.choices:
                    continue
                delta = ev.choices[0].delta
                piece = getattr(delta, "content", None)
                if piece:
                    if t_first is None:
                        t_first = time.monotonic()
                        stats.t_first_token_ms = (t_first - t0) * 1000
                    n += 1
                    yield piece
        finally:
            self._streams.pop(conv.id, None)
            stats.gen_tokens = n
            if t_first and n > 1:
                stats.decode_tps = (n - 1) / max(1e-6, time.monotonic() - t_first)

    async def chat_tools(self, messages: list[ChatMessage], tools: list[dict], params: GenParams):
        """One model step with OpenAI-style tools. Returns (text, tool_calls).

        Uses native tool calls; falls back to parsing <tool_call> XML from the text.

        Calls: _body, client.chat.completions.create(tools=...), llm.engine.parse_xml_tool_calls.
        Needs: tool schemas from agents/tools; used by agents/loop.py.
        """
        import json as _json

        from .engine import ToolCall, parse_xml_tool_calls

        kw, extra = self._body(params, None)
        r = await self.client.chat.completions.create(messages=to_openai_messages(messages), tools=tools, extra_body=extra, **kw)
        msg = r.choices[0].message
        calls = []
        for c in msg.tool_calls or []:
            try:
                args = _json.loads(c.function.arguments or "{}")
            except ValueError:
                args = {}
            calls.append(ToolCall(name=c.function.name, arguments=args, id=c.id))
        text = msg.content or ""
        if not calls and "<tool_call>" in text:
            text, calls = parse_xml_tool_calls(text)
        return text, calls

    async def complete(self, messages: list[ChatMessage], params: GenParams, json_schema: dict | None = None) -> str:
        """One-shot completion, with an optional JSON schema and timeout.

        Calls: _body, client.chat.completions.create, asyncio.wait_for.
        Needs: a reachable server.
        """
        kw, extra = self._body(params, json_schema)

        async def _run() -> str:
            """Send the request and return the message text. Calls: client.chat.completions.create."""
            r = await self.client.chat.completions.create(
                messages=to_openai_messages(messages), extra_body=extra, **kw
            )
            return r.choices[0].message.content or ""

        if params.timeout_s:
            return await asyncio.wait_for(_run(), params.timeout_s)
        return await _run()
