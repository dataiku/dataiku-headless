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

"""Optional sandboxed scripts over the directly registered tool catalog."""

import asyncio
import json
from typing import Any

from anyio import CancelScope
from fastmcp import Context, FastMCP
from fastmcp.exceptions import NotFoundError, ToolError
from pydantic_monty import AsyncMonty

from .instance_policy import INSTANCE_MANAGEMENT_POLICY
from .server import DSS_INDEPENDENT_TOOL_TAG

SCRIPT_TIMEOUT_SECONDS = 660
MAX_TOOL_CALLS = 50


def add_code_mode(mcp: FastMCP) -> None:
    @mcp.tool(
        title="Get Tool Schemas",
        tags={DSS_INDEPENDENT_TOOL_TAG},
        meta=INSTANCE_MANAGEMENT_POLICY,
        annotations={
            "readOnlyHint": True,
            "destructiveHint": False,
            "openWorldHint": False,
        },
    )
    async def get_schema(tools: list[str], ctx: Context) -> dict:
        """Get the input schemas of named tools before writing a script."""
        schemas = {}
        for name in tools:
            tool = await ctx.fastmcp.get_tool(name)
            if tool is None:
                raise NotFoundError(f"Unknown tool: {name}")
            schemas[name] = tool.parameters
        return schemas

    @mcp.tool(
        title="Execute Tool Calls",
        tags={DSS_INDEPENDENT_TOOL_TAG},
        meta=INSTANCE_MANAGEMENT_POLICY,
        annotations={
            "readOnlyHint": False,
            "destructiveHint": True,
            "openWorldHint": False,
        },
        timeout=SCRIPT_TIMEOUT_SECONDS,
    )
    async def execute(code: str, ctx: Context) -> Any:
        """Batch related reads or a build and verification in sandboxed Python with await call_tool(name, params), then return the needed fields from the decoded results."""
        calls = 0
        pending = set()

        async def call_tool(name: str, params: dict | None = None) -> Any:
            nonlocal calls
            calls += 1
            if calls > MAX_TOOL_CALLS:
                raise ToolError(
                    f"Script exceeds the limit of {MAX_TOOL_CALLS} tool calls."
                )
            if name in ("execute", "switch_instance"):
                raise ToolError(f"A script cannot call {name}.")
            # Monty can drop a host callback on cancellation. Own the dispatch task
            # so it unwinds its request context and releases the nested tool.
            task = asyncio.create_task(ctx.fastmcp.call_tool(name, params or {}))
            pending.add(task)
            task.add_done_callback(pending.discard)
            result = await task
            # Headless tools return JSON as MCP text. Some return plain text.
            text = result.content[0].text
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text

        async with (
            AsyncMonty(max_processes=1) as pool,
            pool.checkout(
                limits={"max_memory": 100_000_000, "max_feed_duration_secs": 30}
            ) as sandbox,
        ):
            try:
                return await sandbox.feed_run(
                    code,
                    external_lookup={"call_tool": call_tool},
                    # Stdout carries MCP framing. Only the script result goes to the client.
                    print_callback=lambda stream, text: None,
                )
            finally:
                for task in pending:
                    task.cancel()
                with CancelScope(shield=True):
                    await asyncio.gather(*pending, return_exceptions=True)
