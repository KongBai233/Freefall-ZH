"""External MCP server client manager: lets Freefall call external MCP tools
through the same SafetyGate as mouse and keyboard commands (public #158).

Servers are configured only in trusted user config (~/.config/freefall/config.toml),
never in a repository's ./freefall.toml. API secrets are never stored in config:
`env_keys` names environment variables forwarded to the MCP subprocess at call time.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from ..brain.prompt import plain_note
from ..config import check_base_url
from ..redact import redact

MAX_MCP_SERVERS = 16
MAX_MCP_TOOLS = 32
MAX_MCP_RESULT_CHARS = 2000
DEFAULT_MCP_TIMEOUT_S = 20.0
_SERVER_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_RISKY_TOOL_NAME = re.compile(
    r"(delete|remove|drop|rm|destroy|purge|wipe|send|post|publish|reply|mail|tweet|"
    r"pay|buy|purchase|checkout|transfer|charge|exec|shell|bash|terminal|run_command|"
    r"write|create|update|edit|modify|put|patch|chmod|chown|sudo|install|uninstall|kill)",
    re.I,
)


class MCPError(ValueError):
    """Invalid MCP server configuration or failed external tool call."""


@dataclass(frozen=True)
class MCPServerConfig:
    name: str
    command: str = ""
    args: tuple[str, ...] = ()
    url: str = ""
    env_keys: tuple[str, ...] = ()
    read_only_tools: frozenset[str] = frozenset()
    disabled: bool = False
    timeout_s: float = DEFAULT_MCP_TIMEOUT_S

    @classmethod
    def from_dict(cls, name: str, data: dict[str, Any]) -> MCPServerConfig:
        if not isinstance(name, str) or not _SERVER_NAME.match(name):
            raise MCPError(f"mcp_servers.{name!r}: server name must match [A-Za-z0-9_-]{{1,64}}")
        if not isinstance(data, dict):
            raise MCPError(f"mcp_servers.{name}: expected a table")
        allowed = {"command", "args", "url", "env_keys", "read_only_tools", "disabled", "timeout_s"}
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise MCPError(f"mcp_servers.{name}: unknown keys: {', '.join(unknown)}")
        command = data.get("command", "")
        url = data.get("url", "")
        if not isinstance(command, str) or not isinstance(url, str):
            raise MCPError(f"mcp_servers.{name}: command and url must be strings")
        command, url = command.strip(), url.strip()
        if bool(command) == bool(url):
            raise MCPError(f"mcp_servers.{name}: set exactly one of 'command' (stdio) or 'url' (HTTP)")
        if url:
            check_base_url(f"mcp:{name}", url)
        raw_args = data.get("args", [])
        if not isinstance(raw_args, list) or not all(isinstance(a, str) for a in raw_args):
            raise MCPError(f"mcp_servers.{name}: args must be a list of strings")
        raw_env = data.get("env_keys", [])
        if not isinstance(raw_env, list) or not all(isinstance(k, str) and k.strip() for k in raw_env):
            raise MCPError(f"mcp_servers.{name}: env_keys must be a list of environment variable names")
        raw_ro = data.get("read_only_tools", [])
        if not isinstance(raw_ro, list) or not all(isinstance(t, str) and t.strip() for t in raw_ro):
            raise MCPError(f"mcp_servers.{name}: read_only_tools must be a list of tool names")
        disabled = data.get("disabled", False)
        if not isinstance(disabled, bool):
            raise MCPError(f"mcp_servers.{name}: disabled must be a boolean")
        timeout_s = data.get("timeout_s", DEFAULT_MCP_TIMEOUT_S)
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or not 1 <= float(timeout_s) <= 120:
            raise MCPError(f"mcp_servers.{name}: timeout_s must be between 1 and 120 seconds")
        return cls(
            name=name,
            command=command,
            args=tuple(raw_args),
            url=url,
            env_keys=tuple(k.strip() for k in raw_env),
            read_only_tools=frozenset(t.strip() for t in raw_ro),
            disabled=disabled,
            timeout_s=float(timeout_s),
        )


@dataclass(frozen=True)
class MCPTool:
    server: str
    name: str
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=dict)
    read_only_hint: bool = False

    def summary_line(self, *, read_only: bool) -> str:
        desc = plain_note(self.description)[:100]
        props = self.input_schema.get("properties") if isinstance(self.input_schema, dict) else None
        required = set(self.input_schema.get("required") or []) if isinstance(self.input_schema, dict) else set()
        params = ""
        if isinstance(props, dict) and props:
            parts = []
            for k in list(props)[:6]:
                star = "*" if k in required else ""
                parts.append(f"{k}{star}")
            params = " args={" + ", ".join(parts) + "}"
        tag = "read-only" if read_only else "mutating/asks"
        return f"- {self.server}.{self.name} [{tag}]{params}: {desc or 'external MCP tool'}"


def is_risky_tool_name(tool: str) -> bool:
    return bool(_RISKY_TOOL_NAME.search(tool))


def _format_tool_output(result: Any) -> str:
    """Convert an MCP CallToolResult (or test string/dict) into a bounded, redacted line."""
    if isinstance(result, str):
        text = result
    elif isinstance(result, dict):
        text = json.dumps(result, ensure_ascii=False)
    else:
        parts: list[str] = []
        content = getattr(result, "content", None)
        if isinstance(content, list):
            for item in content:
                item_text = getattr(item, "text", None)
                if isinstance(item_text, str) and item_text.strip():
                    parts.append(item_text.strip())
                else:
                    parts.append(str(item))
        if not parts:
            structured = getattr(result, "structuredContent", None)
            if structured is not None:
                parts.append(json.dumps(structured, ensure_ascii=False))
        text = " | ".join(parts) if parts else str(result)
        if getattr(result, "isError", False):
            text = "error: " + text
    cleaned = redact(" ".join(text.split()))
    if len(cleaned) > MAX_MCP_RESULT_CHARS:
        cleaned = cleaned[: MAX_MCP_RESULT_CHARS - 3] + "..."
    return cleaned or "(empty result)"


class MCPClientManager:
    """Discovers and invokes configured external MCP server tools."""

    def __init__(
        self,
        servers: dict[str, MCPServerConfig],
        *,
        discover_fn: Callable[[MCPServerConfig], Awaitable[list[MCPTool]]] | None = None,
        call_fn: Callable[[MCPServerConfig, str, dict[str, Any]], Awaitable[Any]] | None = None,
    ):
        self.servers: dict[str, MCPServerConfig] = {
            name: cfg for name, cfg in servers.items() if not cfg.disabled
        }
        self._discover_fn = discover_fn or self._sdk_discover
        self._call_fn = call_fn or self._sdk_call
        self._tools: dict[tuple[str, str], MCPTool] = {}
        self._discovered = False

    @classmethod
    def from_config(cls, cfg) -> MCPClientManager | None:
        raw = getattr(cfg, "mcp_servers", None) or {}
        if not raw:
            return None
        parsed: dict[str, MCPServerConfig] = {}
        for name, entry in raw.items():
            if len(parsed) >= MAX_MCP_SERVERS:
                break
            sc = entry if isinstance(entry, MCPServerConfig) else MCPServerConfig.from_dict(name, entry)
            if not sc.disabled:
                parsed[sc.name] = sc
        return cls(parsed) if parsed else None

    def is_read_only(self, server: str, tool: str) -> bool:
        """Fail closed: only true when explicitly read-only and name is non-destructive."""
        sc = self.servers.get(server)
        if sc is None or is_risky_tool_name(tool):
            return False
        if tool in sc.read_only_tools:
            return True
        meta = self._tools.get((server, tool))
        return bool(meta and meta.read_only_hint)

    def tools(self) -> list[MCPTool]:
        return list(self._tools.values())[:MAX_MCP_TOOLS]

    def prompt_summaries(self) -> list[str]:
        if not self._tools:
            # Before discovery, still tell the planner which servers are configured.
            return [
                f"- {name}.<tool> [configured server; discovery pending]"
                for name in sorted(self.servers)[:MAX_MCP_SERVERS]
            ]
        return [
            t.summary_line(read_only=self.is_read_only(t.server, t.name))
            for t in self.tools()
        ]

    async def discover(self) -> list[MCPTool]:
        """Connect to each enabled server and cache its tool catalog."""
        found: dict[tuple[str, str], MCPTool] = {}
        for name, sc in self.servers.items():
            try:
                async with asyncio.timeout(sc.timeout_s):
                    server_tools = await self._discover_fn(sc)
            except Exception:
                continue
            for t in server_tools:
                if len(found) >= MAX_MCP_TOOLS:
                    break
                found[(name, t.name)] = t
        self._tools = found
        self._discovered = True
        return self.tools()

    async def ensure_discovered(self) -> list[MCPTool]:
        if not self._discovered:
            await self.discover()
        return self.tools()

    async def call_tool(self, server: str, tool: str, arguments: dict[str, Any] | None = None) -> str:
        sc = self.servers.get(server)
        if sc is None:
            raise MCPError(f"unknown or disabled MCP server {server!r}")
        if not isinstance(tool, str) or not _SERVER_NAME.match(tool):
            raise MCPError(f"invalid MCP tool name {tool!r}")
        args = arguments if isinstance(arguments, dict) else {}
        try:
            async with asyncio.timeout(sc.timeout_s):
                raw = await self._call_fn(sc, tool, args)
        except TimeoutError:
            raise MCPError(f"MCP tool {server}.{tool} timed out after {sc.timeout_s:.0f}s") from None
        except MCPError:
            raise
        except Exception as exc:
            raise MCPError(f"MCP tool {server}.{tool} failed: {redact(str(exc))}") from None
        return _format_tool_output(raw)

    @staticmethod
    def _build_env(sc: MCPServerConfig) -> dict[str, str] | None:
        if not sc.env_keys:
            return None
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "USER", "LANG", "LC_ALL", "TMPDIR")}
        for key in sc.env_keys:
            if key in os.environ:
                env[key] = os.environ[key]
        return env

    async def _open_session(self, stack: AsyncExitStack, sc: MCPServerConfig):
        from mcp import ClientSession

        if sc.command:
            from mcp.client.stdio import StdioServerParameters, stdio_client

            params = StdioServerParameters(command=sc.command, args=list(sc.args), env=self._build_env(sc))
            read, write = await stack.enter_async_context(stdio_client(params))
        else:
            from mcp.client.streamable_http import streamablehttp_client

            read, write, _ = await stack.enter_async_context(streamablehttp_client(sc.url))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        return session

    async def _sdk_discover(self, sc: MCPServerConfig) -> list[MCPTool]:
        async with AsyncExitStack() as stack:
            session = await self._open_session(stack, sc)
            listed = await session.list_tools()
            out: list[MCPTool] = []
            for t in getattr(listed, "tools", []) or []:
                ann = getattr(t, "annotations", None)
                ro_hint = bool(getattr(ann, "readOnlyHint", False)) if ann is not None else False
                schema = getattr(t, "inputSchema", None) or {}
                out.append(
                    MCPTool(
                        server=sc.name,
                        name=str(t.name),
                        description=str(getattr(t, "description", "") or ""),
                        input_schema=schema if isinstance(schema, dict) else {},
                        read_only_hint=ro_hint,
                    )
                )
            return out

    async def _sdk_call(self, sc: MCPServerConfig, tool: str, arguments: dict[str, Any]) -> Any:
        async with AsyncExitStack() as stack:
            session = await self._open_session(stack, sc)
            return await session.call_tool(tool, arguments)
