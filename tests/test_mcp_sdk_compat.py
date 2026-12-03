"""MCP SDK compatibility for the low-level Server the redcon server uses.

Checked against mcp 1.30.0, the newest 1.x release. mcp 2.x (2.3.0 as of
October 2026) removed ``Server.list_tools`` / ``Server.call_tool`` in favor
of constructor callbacks, which is why ``pyproject.toml`` pins ``mcp>=1.0,<2``.

Skipped when the ``mcp`` extra is not installed. The ``mcp`` CI job installs it.
"""

from __future__ import annotations

import asyncio
import json
import os

import pytest

pytest.importorskip("mcp")


def test_mcp_1x_decorator_api_is_present() -> None:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server

    server = Server("redcon-compat")
    assert callable(server.list_tools)
    assert callable(server.call_tool)
    assert callable(server.create_initialization_options)
    assert callable(stdio_server)


def test_create_server_lists_and_calls_tools_through_the_sdk(tmp_path, monkeypatch) -> None:
    import mcp.types as types

    from redcon.mcp import tools
    from redcon.mcp.server import _TOOL_SCHEMAS, create_server

    monkeypatch.setenv("REDCON_MCP_ROOT", str(tmp_path))
    tools.clear_cache()
    (tmp_path / "auth.py").write_text("def login(user):\n    return user\n", encoding="utf-8")

    server = create_server()
    listed = asyncio.run(server.request_handlers[types.ListToolsRequest](None))
    names = [tool.name for tool in listed.root.tools]
    assert names == [schema["name"] for schema in _TOOL_SCHEMAS]
    assert len(names) == 9

    call = server.request_handlers[types.CallToolRequest]
    result = asyncio.run(
        call(
            types.CallToolRequest(
                method="tools/call",
                params=types.CallToolRequestParams(
                    name="redcon_rank",
                    arguments={"task": "user login", "repo": str(tmp_path), "top_k": 5},
                ),
            )
        )
    )
    payload = json.loads(result.root.content[0].text)
    assert "error" not in payload
    assert payload["files"]
    assert os.environ["REDCON_MCP_ROOT"] == str(tmp_path)
