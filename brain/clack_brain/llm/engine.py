"""Engine interface shared by MLXEngine and OpenAICompatEngine (BUILD.md 7.3).

Defines the prompt data types (text/image parts, chat messages, fragments),
generation parameters and stats, the conversation handle and marks used for
staged prefill, the `Engine` protocol, and helpers for tool calls and the
OpenAI message format.

Calls: Pillow (image decode/encode), hashlib, base64.
Needs: nothing from other Clack files.
Used by: llm/mlx_engine.py and llm/openai_compat.py (implement Engine), and by
    every caller that builds prompts: turn.py, prompt/builder.py, vision/ground.py,
    dictation/cleanup.py, scene3d/generate.py, memory/summarize.py, agents/*.
"""

from __future__ import annotations

import base64
import hashlib
import io
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Protocol, runtime_checkable

from PIL import Image


class GenerationCancelled(Exception):
    """An engine's cancel() stopped a prefill before the first token (MLXEngine raises it from generate();
    extend() and prefill_ahead() swallow it). turn.py treats it as an interrupt. Calls: nothing. Needs: nothing."""


@dataclass
class TextPart:
    """A piece of text in a prompt. Calls: nothing. Needs: nothing."""

    text: str


@dataclass
class ImagePart:
    """An image in a prompt. `jpeg` holds the encoded bytes sent to the model.

    Calls: Pillow. Needs: a JPEG or a Pillow image (from vision/images.py).
    """

    jpeg: bytes
    width: int
    height: int
    _pil: Image.Image | None = field(default=None, repr=False)
    _key: str | None = field(default=None, repr=False)

    @classmethod
    def from_pil(cls, img: Image.Image, quality: int = 85) -> "ImagePart":
        """Encode a Pillow image as JPEG and wrap it. Calls: Pillow. Needs: nothing else."""
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=quality)
        return cls(jpeg=buf.getvalue(), width=img.width, height=img.height, _pil=img.convert("RGB"))

    @property
    def pil(self) -> Image.Image:
        """The decoded RGB image (decoded lazily). Calls: Pillow. Needs: nothing."""
        if self._pil is None:
            img = Image.open(io.BytesIO(self.jpeg))
            img.load()
            self._pil = img.convert("RGB")
        return self._pil

    @property
    def key(self) -> str:
        """Short SHA-1 of the JPEG; MLXEngine uses it to tell images apart in its token cache.

        Calls: hashlib. Needs: nothing.
        """
        if self._key is None:
            self._key = hashlib.sha1(self.jpeg).hexdigest()[:16]
        return self._key

    def data_url(self) -> str:
        """The image as a data: URL for OpenAI-style requests. Calls: base64. Needs: nothing."""
        return "data:image/jpeg;base64," + base64.b64encode(self.jpeg).decode()


Part = TextPart | ImagePart


@dataclass
class ToolCall:
    """One tool call requested by the model (agents). Calls: nothing. Needs: nothing."""

    name: str
    arguments: dict
    id: str = ""


@dataclass
class ChatMessage:
    """A chat message: role, text or parts, plus tool-call fields for agent steps.

    Calls: nothing. Needs: nothing.
    """

    role: str  # "system" | "user" | "assistant" | "tool"
    content: str | list[Part]
    tool_calls: list[ToolCall] | None = None
    tool_call_id: str | None = None

    @property
    def parts(self) -> list[Part]:
        """Content as a list of parts (a string becomes one TextPart). Calls: nothing. Needs: nothing."""
        if isinstance(self.content, str):
            return [TextPart(self.content)]
        return list(self.content)

    def text(self) -> str:
        """All text parts joined (images dropped). Calls: parts. Needs: nothing."""
        return "".join(p.text for p in self.parts if isinstance(p, TextPart))


@dataclass
class Fragment:
    """Prompt content added to a conversation.

    `messages` are complete messages appended after the current closed messages.
    `open_parts` are appended to the trailing user message that is still open
    (the current turn's L3). `generate()` closes that message.

    Calls: nothing. Needs: nothing.
    """

    messages: list[ChatMessage] = field(default_factory=list)
    open_parts: list[Part] = field(default_factory=list)


@dataclass
class GenParams:
    """Sampling and limits for one generation call.

    Calls: nothing. Needs: sampling from runtime.ModelManager.sampling(role).
    """

    max_tokens: int = 800
    temperature: float = 0.7
    top_p: float = 0.8
    top_k: int = 20
    min_p: float = 0.0
    presence_penalty: float = 0.0
    stop: list[str] = field(default_factory=list)
    timeout_s: float | None = None
    reasoning_effort: str | None = None  # Qwen3.8 only, agent role
    enable_thinking: bool = False
    urgent: bool = False  # MLX complete(): run at talk priority, alongside a reply (pointing zoom)
    answer_prefix: str = ""  # MLX: the reply starts with this text (not yielded); grounding's JSON box

    @classmethod
    def from_sampling(cls, sampling: dict[str, Any], **overrides: Any) -> "GenParams":
        """Build from a sampling dict (unknown keys ignored) plus explicit overrides.

        Calls: nothing. Needs: a sampling dict from llm/profiles.py.
        """
        kw = {k: v for k, v in sampling.items() if k in cls.__dataclass_fields__}
        kw.update(overrides)
        return cls(**kw)


@dataclass
class GenStats:
    """Prefill/decode counters and timings of the last generation (logged as turn metrics).

    Calls: nothing. Needs: filled in by the engines.
    """

    prefill_tokens_new: int = 0
    prefill_tokens_cached: int = 0
    image_tokens: int = 0
    gen_tokens: int = 0
    t_first_token_ms: float | None = None
    decode_tps: float | None = None
    vision_ms: float = 0.0
    prefill_ms: float = 0.0


@dataclass
class ConvHandle:
    """Engine-agnostic conversation state. Engines may attach private state.

    Calls: nothing. Needs: created by Engine.open_conversation.
    """

    id: str
    messages: list[ChatMessage]
    open_parts: list[Part] = field(default_factory=list)
    private: Any = None
    last_stats: GenStats = field(default_factory=GenStats)


@dataclass(frozen=True)
class MarkId:
    """Snapshot of the conversation's message state plus an engine token.

    Calls: nothing. Needs: created by Engine.mark; MLXEngine stores a cache checkpoint as the token.
    """

    messages: tuple
    open_parts: tuple
    token: Any = None


@runtime_checkable
class Engine(Protocol):
    """What every LLM engine provides (see BUILD.md 7.3).

    Calls: nothing. Needs: implemented by MLXEngine and OpenAICompatEngine.
    """

    name: str
    supports_json_schema: bool

    async def open_conversation(self, l1: list[ChatMessage], stable_prefix: str | None = None) -> ConvHandle:
        """Start a conversation with the L1 system prompt; stable_prefix is the start of the system
        prompt that rarely changes (MLX keeps its cache). Calls/Needs: implementation-defined."""
        ...

    async def extend(self, conv: ConvHandle, fragment: Fragment) -> None:
        """Append (and, on MLX, prefill) more prompt. Calls/Needs: implementation-defined."""
        ...

    async def mark(self, conv: ConvHandle) -> MarkId:
        """Remember the current point to roll back to. Calls/Needs: implementation-defined."""
        ...

    async def rollback(self, conv: ConvHandle, mark: MarkId) -> None:
        """Return the conversation to a mark. Calls/Needs: implementation-defined."""
        ...

    def generate(self, conv: ConvHandle, final: Fragment, params: GenParams) -> AsyncIterator[str]:
        """Add the final fragment, close the user message and stream the reply. Calls/Needs: implementation-defined."""
        ...

    async def cancel(self, conv: ConvHandle) -> None:
        """Stop an in-progress generation. Calls/Needs: implementation-defined."""
        ...

    async def complete(
        self,
        messages: list[ChatMessage],
        params: GenParams,
        json_schema: dict | None = None,
    ) -> str:
        """One-shot completion outside any conversation. Calls/Needs: implementation-defined."""
        ...


def tool_schema(name: str, description: str, params: dict, required: list[str] | None = None) -> dict:
    """OpenAI-style function tool definition.

    Calls: nothing. Needs: nothing; used by agents/tools/builtin.py and mcp_client.py.
    """
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": params, "required": required or []}}}


def parse_xml_tool_calls(text: str) -> tuple[str, list[ToolCall]]:
    """Parse Qwen3.5/3.8 template tool calls:
    <tool_call><function=NAME><parameter=ARG>VALUE</parameter></function></tool_call>
    Returns (text without the calls, calls). JSON-looking values are decoded.

    Calls: json, re. Needs: nothing; used by MLXEngine.chat_tools and as the
        fallback in OpenAICompatEngine.chat_tools.
    """
    import json as _json
    import re as _re

    calls: list[ToolCall] = []
    for i, m in enumerate(_re.finditer(r"<tool_call>\s*<function=([^>\s]+)>(.*?)</function>\s*</tool_call>", text, _re.S)):
        args: dict = {}
        for pm in _re.finditer(r"<parameter=([^>\s]+)>\n?(.*?)\n?</parameter>", m.group(2), _re.S):
            raw = pm.group(2)
            try:
                args[pm.group(1)] = _json.loads(raw)
            except (ValueError, TypeError):
                args[pm.group(1)] = raw
        calls.append(ToolCall(name=m.group(1).strip(), arguments=args, id=f"call_{i}"))
    clean = _re.sub(r"<tool_call>.*?</tool_call>", "", text, flags=_re.S)
    # an unterminated call at the end (max tokens) is dropped
    clean = clean.split("<tool_call>")[0]
    return clean.strip(), calls


def apply_fragment(conv: ConvHandle, fragment: Fragment) -> None:
    """Shared buffering logic: append a fragment to the conversation state.

    Calls: nothing. Needs: nothing; raises if closed messages are added while a
        user message is open.
    """
    if fragment.messages:
        if conv.open_parts:
            raise ValueError("cannot append closed messages while a user message is open")
        conv.messages.extend(fragment.messages)
    if fragment.open_parts:
        conv.open_parts.extend(fragment.open_parts)


def full_messages(conv: ConvHandle) -> list[ChatMessage]:
    """All messages, with the open parts closed into a final user message.

    Calls: nothing. Needs: nothing.
    """
    msgs = list(conv.messages)
    if conv.open_parts:
        msgs.append(ChatMessage("user", list(conv.open_parts)))
    return msgs


def to_openai_messages(messages: list[ChatMessage]) -> list[dict]:
    """Convert to OpenAI chat format (images as data URLs, tool calls/results as OpenAI fields).

    Calls: ImagePart.data_url, json. Needs: nothing; used by OpenAICompatEngine.
    """
    import json as _json

    out: list[dict] = []
    for m in messages:
        if m.role == "tool":
            out.append({"role": "tool", "tool_call_id": m.tool_call_id or "call", "content": m.text()})
            imgs = [p for p in m.parts if isinstance(p, ImagePart)]
            if imgs:  # tool messages cannot carry images: attach them in a user message
                out.append({"role": "user", "content": [{"type": "text", "text": "(screenshot from the last tool call)"}]
                            + [{"type": "image_url", "image_url": {"url": p.data_url()}} for p in imgs]})
            continue
        if m.role == "assistant" and m.tool_calls:
            out.append({"role": "assistant", "content": m.text() or None, "tool_calls": [
                {"id": c.id or f"call_{i}", "type": "function", "function": {"name": c.name, "arguments": _json.dumps(c.arguments)}}
                for i, c in enumerate(m.tool_calls)]})
            continue
        if isinstance(m.content, str):
            out.append({"role": m.role, "content": m.content})
            continue
        if all(isinstance(p, TextPart) for p in m.content):
            out.append({"role": m.role, "content": "".join(p.text for p in m.content)})
            continue
        parts = []
        for p in m.content:
            if isinstance(p, TextPart):
                parts.append({"type": "text", "text": p.text})
            else:
                parts.append({"type": "image_url", "image_url": {"url": p.data_url()}})
        out.append({"role": m.role, "content": parts})
    return out
