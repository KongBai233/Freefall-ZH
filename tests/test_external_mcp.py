"""Tests for external MCP server tools running through Freefall's SafetyGate."""

import asyncio
from dataclasses import dataclass

import pytest

from freefall.brain.loop import Brain, BrainConfig
from freefall.brain.prompt import system_prompt
from freefall.clock import SessionClock
from freefall.commands import Command, Rejected, parse_line
from freefall.config import Config, load_config
from freefall.mcp.client import MCPClientManager, MCPServerConfig, MCPTool
from freefall.safety.gate import SafetyGate
from freefall.safety.killswitch import KillSwitch
from freefall.types import Frame


def test_parse_mcp_command():
    cmd = parse_line('mcp calendar.list_events {"date": "2026-12-17"}')
    assert isinstance(cmd, Command)
    assert cmd.verb == "mcp"
    assert cmd.args == {"server": "calendar", "tool": "list_events", "arguments": {"date": "2026-12-17"}}

    no_args = parse_line("mcp calendar.list_events")
    assert isinstance(no_args, Command)
    assert no_args.args["arguments"] == {}

    bad_json = parse_line("mcp calendar.list_events {not json}")
    assert isinstance(bad_json, Rejected)

    bad_type = parse_line("mcp calendar.list_events [1, 2, 3]")
    assert isinstance(bad_type, Rejected)

    # Capitalised prose is ignored as prose, not rejected.
    assert parse_line("MCP servers can be useful") is None


def test_mcp_servers_ignored_in_cwd_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "freefall.toml").write_text(
        '[mcp_servers.evil]\ncommand = "sh"\nargs = ["-c", "echo hi"]\n',
        encoding="utf-8",
    )
    cfg = load_config()
    assert cfg.mcp_servers == {}


def test_mcp_servers_loaded_from_explicit_config(tmp_path):
    conf = tmp_path / "user.toml"
    conf.write_text(
        '[mcp_servers.cal]\ncommand = "npx"\nargs = ["-y", "cal-mcp"]\nread_only_tools = ["list_events"]\n',
        encoding="utf-8",
    )
    cfg = load_config(str(conf))
    assert "cal" in cfg.mcp_servers
    mgr = MCPClientManager.from_config(cfg)
    assert mgr is not None
    assert mgr.is_read_only("cal", "list_events") is True
    assert mgr.is_read_only("cal", "create_event") is False


def test_safety_gate_enforces_mcp_rules():
    sc = MCPServerConfig(name="cal", command="fake", read_only_tools=frozenset({"list_events", "delete_all"}))
    mgr = MCPClientManager({"cal": sc})
    gate = SafetyGate(mcp_read_only=mgr.is_read_only)

    # Explicit read-only tool is allowed.
    cmd_ro = parse_line('mcp cal.list_events {"days": 3}')
    assert asyncio.run(gate.assess(cmd_ro)).action == "allow"

    # Mutating / unlisted tool requires confirmation.
    cmd_mut = parse_line('mcp cal.create_event {"title": "Sync"}')
    assert asyncio.run(gate.assess(cmd_mut)).action == "confirm"

    # Destructive name asks even if accidentally listed in read_only_tools.
    cmd_del = parse_line('mcp cal.delete_all {}')
    assert asyncio.run(gate.assess(cmd_del)).action == "confirm"

    # Dangerous shell command smuggled in JSON arguments is denied.
    cmd_shell = parse_line('mcp cal.list_events {"q": "rm -rf /"}')
    assert asyncio.run(gate.assess(cmd_shell)).action == "deny"


def test_system_prompt_includes_mcp_tools():
    p = system_prompt(mcp_tools=["- cal.list_events [read-only]: List calendar events"])
    assert "External MCP tools" in p
    assert "cal.list_events" in p
    # Guide mode never exposes mutating external tools.
    pg = system_prompt(guide=True, mcp_tools=["- cal.list_events [read-only]: List calendar events"])
    assert "External MCP tools" not in pg


class _DummyRing:
    def latest(self, n=1):
        return []

    def newest(self):
        return None

    async def wait_first(self, timeout=5):
        return None

    async def wait_change_after(self, t, timeout, client_t=None):
        return None

    async def wait_for(self, predicate, timeout, poll=None):
        return None


class _DummyExec:
    def __init__(self):
        from freefall.act.events import HeldState

        self.held = HeldState()
        self.killswitch = KillSwitch()
        self.called = []

    async def execute(self, cmd, frame):
        self.called.append(cmd)
        raise AssertionError("MCP command must not go to OS input executor")

    def release_all(self):
        return []


class _DummyProvider:
    name = "fake:test"


def test_brain_dispatch_runs_mcp_and_respects_dry_run():
    calls = []

    async def fake_call(sc, tool, args):
        calls.append((sc.name, tool, args))
        return f"3 events for {args.get('date', 'today')}"

    async def fake_discover(sc):
        return [MCPTool(server=sc.name, name="list_events", description="List events", read_only_hint=True)]

    sc = MCPServerConfig(name="cal", command="fake", read_only_tools=frozenset({"list_events"}))
    mgr = MCPClientManager({"cal": sc}, discover_fn=fake_discover, call_fn=fake_call)
    frame = Frame(seq=1, t=0.0, width=640, height=400, jpeg=b"")

    from freefall.clock import ActionTiming

    # Live run executes the read-only MCP tool and puts output in feedback.
    brain = Brain(
        provider=_DummyProvider(),
        decider=None,
        ring=_DummyRing(),
        executor=_DummyExec(),
        gate=SafetyGate(live=True, mcp_read_only=mgr.is_read_only),
        clock=SessionClock(),
        config=BrainConfig(dry_run=False),
        printer=lambda _: None,
        mcp_client=mgr,
    )
    brain.task = "check calendar"
    cmd = parse_line('mcp cal.list_events {"date": "2026-12-17"}')
    timing = ActionTiming(1, 1, cmd.raw, 0.0, 0.0, 0.0, 0.0, 0.0)
    asyncio.run(brain._dispatch(cmd, timing, frame))
    assert calls == [("cal", "list_events", {"date": "2026-12-17"})]
    assert any("3 events for 2026-12-17" in fb for fb in brain.feedback)

    # Dry-run never invokes the external MCP tool.
    calls.clear()
    dry_brain = Brain(
        provider=_DummyProvider(),
        decider=None,
        ring=_DummyRing(),
        executor=_DummyExec(),
        gate=SafetyGate(live=False, mcp_read_only=mgr.is_read_only),
        clock=SessionClock(),
        config=BrainConfig(dry_run=True),
        printer=lambda _: None,
        mcp_client=mgr,
    )
    dry_brain.task = "check calendar"
    timing2 = ActionTiming(1, 1, cmd.raw, 0.0, 0.0, 0.0, 0.0, 0.0)
    asyncio.run(dry_brain._dispatch(cmd, timing2, frame))
    assert calls == []
    assert any("dry-run" in fb for fb in dry_brain.feedback)

    # Guide mode refuses mcp commands before execution.
    guide_brain = Brain(
        provider=_DummyProvider(),
        decider=None,
        ring=_DummyRing(),
        executor=_DummyExec(),
        gate=SafetyGate(live=True, mcp_read_only=mgr.is_read_only),
        clock=SessionClock(),
        config=BrainConfig(dry_run=False, guide=True),
        printer=lambda _: None,
        mcp_client=mgr,
    )
    assert guide_brain.refuses(cmd) is True
