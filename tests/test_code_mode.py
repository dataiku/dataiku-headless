# Copyright 2026 Dataiku SAS
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Code mode keeps script limits and dispatches each nested call as the caller."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from fastmcp import Client, Context, FastMCP
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from mcp.shared.exceptions import McpError
import httpx
import pytest

from dataiku_mcp import code_mode, mcp, server
from dataiku_mcp.config import http, request
from dataiku_mcp.instance_policy import INSTANCE_MANAGEMENT_POLICY
from dataiku_mcp.tools import cobuild, projects
from tests.test_instance_policy import _instance


def test_nested_http_read_write_and_cobuild(monkeypatch):
    issuer = "https://issuer.example"
    selection = {issuer: {"alice": "design"}}
    monkeypatch.setattr(
        http,
        "get_instances_and_selections",
        lambda: (
            {"design": _instance("design"), "automation": _instance("automation")},
            selection,
        ),
    )
    exchange = AsyncMock(return_value="delegated")
    monkeypatch.setattr(server, "exchange_http_token", exchange)
    sdk = Mock()
    project = sdk.get_project.return_value
    project.get_variables.return_value = {"standard": {"limit": 4}}
    project.new_cobuild_conversation.return_value = SimpleNamespace(
        conversation_id="conversation"
    )

    def get_client(*args):
        assert request.get_request_owner() == ("oidc", issuer, "alice")
        assert request.get_pinned_instance().name == "design"
        assert request.get_http_dss_token() == "delegated"
        return sdk

    monkeypatch.setattr(projects, "get_dss_client", get_client)
    monkeypatch.setattr(cobuild, "get_dss_client", get_client)
    monkeypatch.setattr(cobuild, "_conversations", {})

    async def verify():
        verifier = StaticTokenVerifier(
            {"fixture": {"client_id": "test", "iss": issuer, "sub": "alice"}}
        )
        app = FastMCP(
            "test", middleware=[server.RequestContextMiddleware()], auth=verifier
        )
        code_mode.add_code_mode(app)
        for name in (
            "set_project_variables",
            "get_project_variables",
            "start_cobuild_conversation",
        ):
            app.add_tool(await mcp.get_tool(name))
        for name in ("execute", "get_schema"):
            tool = await app.get_tool(name)
            assert tool.tags == {server.DSS_INDEPENDENT_TOOL_TAG}
            assert tool.meta == INSTANCE_MANAGEMENT_POLICY

        asgi = app.http_app(stateless_http=True, json_response=True)
        transport = StreamableHttpTransport(
            "http://localhost/mcp",
            auth="fixture",
            httpx_client_factory=lambda **kw: httpx.AsyncClient(
                transport=httpx.ASGITransport(app=asgi), **kw
            ),
        )
        async with asgi.router.lifespan_context(asgi), Client(transport) as client:
            schema = await client.call_tool(
                "get_schema", {"tools": ["get_project_variables"]}
            )
            assert schema.data["get_project_variables"]["required"] == ["project_key"]
            exchange.assert_not_awaited()
            result = await client.call_tool(
                "execute",
                {
                    "code": """
p = {"project_key": "EXAMPLE"}
v = await call_tool("get_project_variables", p)
await call_tool("set_project_variables", dict(p, variables=v))
c = await call_tool("start_cobuild_conversation", p)
return c["conversation_id"]
"""
                },
            )
            assert result.content[0].text == "conversation"
            assert cobuild._conversations["conversation"].owner == (
                "oidc",
                issuer,
                "alice",
            )
            assert exchange.await_count == 3
            # A selection change during a script does not move its later calls.
            project.get_variables.side_effect = lambda: (
                selection[issuer].update(alice="automation") or {}
            )
            pinned = await client.call_tool(
                "execute",
                {
                    "code": """
p = {"project_key": "EXAMPLE"}
await call_tool("get_project_variables", p)
c = await call_tool("start_cobuild_conversation", p)
return c["conversation_id"]
"""
                },
            )
            assert pinned.content[0].text == "conversation"
            assert exchange.await_count == 5
            switch = await client.call_tool(
                "execute",
                {"code": 'return await call_tool("switch_instance", {"name": "x"})'},
                raise_on_error=False,
            )
            assert switch.is_error and "cannot call switch_instance" in (
                switch.content[0].text
            )

    asyncio.run(verify())
    project.set_variables.assert_called_once_with({"standard": {"limit": 4}})
    assert project.new_cobuild_conversation.call_count == 2


def test_script_failure_preserves_completed_calls_and_bounds_dispatch(capfd):
    app = FastMCP("test")
    code_mode.add_code_mode(app)
    writes = []

    @app.tool
    async def save() -> str:
        writes.append(1)
        return "saved"

    @app.tool
    async def fail() -> str:
        raise ValueError("could not save")

    async def verify():
        async with Client(app) as client:
            for code, message in [
                (
                    "await call_tool('save', {})\nawait call_tool('fail', {})",
                    "could not save",
                ),
                ("await call_tool('missing', {})", "missing"),
                ("await call_tool('execute', {})", "cannot call execute"),
                (
                    "for i in range(51):\n    await call_tool('save', {})",
                    "50 tool calls",
                ),
            ]:
                response = await client.call_tool(
                    "execute", {"code": code}, raise_on_error=False
                )
                assert response.is_error and message in response.content[0].text
            result = await client.call_tool(
                "execute", {"code": "print('sandbox-output-marker')\nreturn 42"}
            )
            assert result.content[0].text == "42"

    asyncio.run(verify())
    assert len(writes) == 51
    assert "sandbox-output-marker" not in capfd.readouterr().out


@pytest.mark.parametrize("interrupt", ["cancel", "timeout"])
def test_interrupted_script_stops_before_next_call(monkeypatch, interrupt):
    if interrupt == "timeout":
        monkeypatch.setattr(code_mode, "SCRIPT_TIMEOUT_SECONDS", 0.3)
    app = FastMCP("test")
    code_mode.add_code_mode(app)
    started, cancelled = asyncio.Event(), asyncio.Event()
    request_id = None
    writes = []

    @app.tool
    async def pending(ctx: Context) -> str:
        nonlocal request_id
        request_id = ctx.request_context.request_id
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    @app.tool
    async def write() -> str:
        writes.append(1)
        return "saved"

    async def verify():
        async with Client(app) as client:
            task = asyncio.create_task(
                client.call_tool(
                    "execute",
                    {
                        "code": "await call_tool('pending', {})\nawait call_tool('write', {})"
                    },
                    raise_on_error=False,
                )
            )
            await asyncio.wait_for(started.wait(), 2)
            if interrupt == "cancel":
                await client.cancel(request_id)
                with pytest.raises(McpError, match="[Cc]ancel"):
                    await task
            else:
                result = await task
                assert result.is_error and "timed out" in result.content[0].text
            await asyncio.wait_for(cancelled.wait(), 2)
            result = await client.call_tool("execute", {"code": "return 2"})
            assert result.content[0].text == "2"

    asyncio.run(verify())
    assert writes == []
