"""MCP connectors (BUILD.md 17.2): tools from configured MCP servers.

settings.agents.mcp_servers is a list of
  {"name": "files", "command": "npx", "args": [...], "env": {...}, "tier": "ask"}   (stdio)
  {"name": "web", "url": "http://127.0.0.1:9000/mcp", "tier": "ask"}               (streamable HTTP)
Tools are exposed to the agent as `mcp__<server>__<tool>`.

Calls: the `mcp` package (ClientSession, stdio_client, streamablehttp_client),
    llm.engine.tool_schema, agents.tools.builtin.Tool / ToolError.
Needs: the agents.mcp_servers setting (settings.py, edited in Home > Settings).
Used by: agents/loop.AgentManager (connects on start / settings change, merges
    these tools with the built-in ones), server.py (closes it on shutdown).
"""

from __future__ import annotations

import logging
import os
from contextlib import AsyncExitStack
from typing import Any

from ...llm.engine import tool_schema
from .builtin import Tool, ToolError

log = logging.getLogger(__name__)


class MCPHub:
    """Connections to every configured MCP server and the tools they expose.

    Calls: the mcp package. Needs: the server list from settings.
    """

    def __init__(self) -> None:
        """Start disconnected. Calls: nothing. Needs: nothing."""
        self.stack: AsyncExitStack | None = None
        self.sessions: dict[str, Any] = {}
        self.tools: dict[str, Tool] = {}
        self.errors: dict[str, str] = {}

    async def connect(self, servers: list[dict]) -> None:
        """(Re)connect to every server and list its tools; failures are kept in `errors`.

        Calls: close, mcp stdio_client / streamablehttp_client, ClientSession.initialize
            and list_tools, _add.
        Needs: the agents.mcp_servers setting; the `mcp` package installed.
        """
        await self.close()
        if not servers:
            return
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError as exc:  # noqa: F841
            self.errors["*"] = "mcp package not installed"
            return
        self.stack = AsyncExitStack()
        for cfg in servers:
            name = cfg.get("name") or "server"
            try:
                if cfg.get("url"):
                    from mcp.client.streamable_http import streamablehttp_client

                    read, write, *_ = await self.stack.enter_async_context(streamablehttp_client(cfg["url"]))
                else:
                    params = StdioServerParameters(command=os.path.expanduser(cfg["command"]),
                                                   args=[os.path.expanduser(a) for a in cfg.get("args", [])],
                                                   env={**os.environ, **cfg.get("env", {})})
                    read, write = await self.stack.enter_async_context(stdio_client(params))
                session = await self.stack.enter_async_context(ClientSession(read, write))
                await session.initialize()
                self.sessions[name] = session
                listed = await session.list_tools()
                tier = cfg.get("tier", "ask")
                for t in listed.tools:
                    self._add(name, session, t, tier)
                log.info("MCP server %s: %d tools", name, len(listed.tools))
            except Exception as exc:  # noqa: BLE001
                self.errors[name] = str(exc)[:200]
                log.warning("MCP server %s failed: %s", name, exc)

    def _add(self, server: str, session, t, tier: str) -> None:
        """Wrap one MCP tool as an agent Tool named mcp__<server>__<tool>.

        Calls: llm.engine.tool_schema, builtin.Tool; the wrapped run calls
            session.call_tool and raises builtin.ToolError on tool errors.
        Needs: the server's tier setting (default "ask") for the permission gate.
        """
        full = f"mcp__{server}__{t.name}"
        schema = t.inputSchema or {"type": "object", "properties": {}}
        spec = tool_schema(full, (t.description or "")[:500], schema.get("properties", {}), schema.get("required", []))

        async def run(job, args, session=session, tool_name=t.name):
            """Call the MCP tool and return its text output (capped at 12,000 chars).

            Calls: session.call_tool. Needs: the agent Job (unused) and the tool arguments.
            """
            res = await session.call_tool(tool_name, args)
            parts = []
            for c in res.content:
                parts.append(getattr(c, "text", None) or str(c))
            if getattr(res, "isError", False):
                raise ToolError("\n".join(parts)[:2000])
            return "\n".join(parts)[:12000]

        self.tools[full] = Tool(full, spec, lambda a, tier=tier: tier,
                                lambda a, full=full: (f"Use {full.replace('mcp__', '').replace('__', ' > ')}?", str(a)[:300], ""), run)

    async def close(self) -> None:
        """Close every session and forget the tools.

        Calls: AsyncExitStack.aclose. Needs: nothing.
        """
        if self.stack is not None:
            try:
                await self.stack.aclose()
            except Exception:  # noqa: BLE001
                pass
        self.stack = None
        self.sessions.clear()
        self.tools.clear()
