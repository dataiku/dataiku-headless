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

"""Optional two-tool catalog and sandboxed dispatch over registered Dataiku tools."""

import asyncio
from collections import defaultdict
from contextvars import ContextVar
from difflib import get_close_matches
from itertools import islice
import json
import re
from typing import Annotated, Any, Literal

from anyio import CancelScope, fail_after
from fastmcp import Context, FastMCP
from fastmcp.exceptions import NotFoundError, ToolError, ValidationError
from fastmcp.server.transforms.catalog import CatalogTransform
from fastmcp.tools import Tool
from pydantic import Field
from pydantic_core import to_json
from pydantic_monty import AsyncMonty, MontyRuntimeError

from .config import request
from .executors import run_blocking
from .instance_policy import INSTANCE_MANAGEMENT_POLICY
from .operations.catalog import OPERATIONS
from .server import DSS_INDEPENDENT_TOOL_TAG

SCRIPT_TIMEOUT_SECONDS = 660
MAX_TOOL_CALLS = 200
OUTPUT_LIMIT = 20_000
_VISIBLE = {"search", "execute"}
_DOMAINS = {op.domain for op in OPERATIONS.values()}
_nested_name: ContextVar[str | None] = ContextVar("nested_tool_name", default=None)


# Headless currently returns JSON-in-text. Describe only verified, decoded fields.
_RESULT_SHAPES = {
    "list_projects": "{projects: [{projectKey, name, ...}]}",
    "get_project_variables": "{standard, local, ...}",
    "get_current_instance": "{name, instance_type, dataiku_version?, ...}",
    "get_insight_settings": "{id, name, type, params, ...} (chart: params.datasetSmartName, params.def)",
    "get_dataset_metrics": "{refreshed, metrics?: [{metric, lastValues, ...}], ...}",
    "send_cobuild_message": "{conversation_id, turn_id, status, ...}",
    "get_cobuild_turn_status": "{conversation_id, turn_id, status, ...}",
    "list_datasets": "[{name, type, connection, shared}]",
    "list_recipes": "[{name, type, inputs, outputs}]",
    "get_dataset_info": "{type?, columns: [{name, type, meaning, comment}], ...}",
    "get_dataset_sample": "{dataset, columns, types, rows: [[...]], ...}",
    "list_insights": "{insights: [{id, name, type, listed, owner, tags}]}",
    "start_cobuild_conversation": "{conversation_id, project_key, ...}",
}

# A boolean argument can narrow the tool's worst-case effect.
_FALSE_EFFECTS = {
    "get_dataset_metrics": ("refresh", "read"),
    "export_dataset": ("overwrite", "write"),
    "write_project_library_file": ("overwrite", "write"),
    "send_cobuild_message": ("allow_edit_project", "write"),
}


class _CodeCatalog(CatalogTransform):
    async def transform_tools(self, tools):
        return [tool for tool in tools if tool.name in _VISIBLE]

    async def get_tool(self, name, call_next, *, version=None):
        if name not in _VISIBLE and name != _nested_name.get():
            return None
        return await call_next(name, version=version)


def _effect(tool: Tool) -> str:
    hints = tool.annotations
    if hints and hints.destructiveHint is False:
        return "read" if hints.readOnlyHint is True else "write"
    return "destructive"


def _group(tool: Tool) -> str:
    return tool.fn.__module__.rsplit(".", 1)[-1]


def _words(text: str) -> set[str]:
    return {word.removesuffix("s") for word in re.findall(r"[a-z0-9]+", text.lower())}


def _type(schema: dict) -> str:
    if "anyOf" in schema:
        return " | ".join(_type(item) for item in schema["anyOf"])
    if "enum" in schema:
        return "Literal[" + ", ".join(map(repr, schema["enum"])) + "]"
    if schema.get("type") == "array":
        return f"list[{_type(schema.get('items', {}))}]"
    return {
        "string": "str",
        "integer": "int",
        "number": "float",
        "boolean": "bool",
        "object": "dict",
        "null": "None",
    }.get(schema.get("type"), "Any")


def _parameters(tool: Tool):
    for name, schema in tool.parameters.get("properties", {}).items():
        # Python 3.10 can wrap an annotated nullable parameter in a second Optional.
        branches = schema.get("anyOf", [])
        if (
            len(branches) == 2
            and branches[1] == {"type": "null"}
            and {"type": "null"} in branches[0].get("anyOf", [])
        ):
            schema = {**schema, **branches[0]}
        yield name, schema


def _signature(tool: Tool) -> str:
    parameters = []
    for name, schema in _parameters(tool):
        default = f" = {schema['default']!r}" if "default" in schema else ""
        parameters.append(f"{name}: {_type(schema)}{default}")
    schema = tool.output_schema or {}
    if schema.get("x-fastmcp-wrap-result"):
        schema = schema["properties"]["result"]
    fields = schema.get("properties")
    shape = "{" + ", ".join(fields) + "}" if fields else _RESULT_SHAPES.get(tool.name)
    suffix = f" -> {shape}" if shape else ""
    return f"{tool.name}({', '.join(parameters)}){suffix}"


def _hit(tool: Tool) -> str:
    effect = _effect(tool)
    if effect != "read":
        effect += ': use execute(access="write")'
    if condition := _FALSE_EFFECTS.get(tool.name):
        param, narrower = condition
        effect += f" ({narrower} with {param}=False)"
    lines = [f"{_signature(tool)}  # {effect}", tool.description or ""]
    for name, schema in _parameters(tool):
        if description := schema.get("description"):
            if "JSON" in description and "str" in _type(schema).split(" | "):
                description += " For the text form, pass a JSON string."
            lines.append(f"{name}: {description}")
    return "\n    ".join(lines)


def _suggest(name: str, tools: list[Tool]) -> list[str]:
    return get_close_matches(
        name, [t.name for t in tools if t.name not in _VISIBLE], n=3
    )


# Deployer and Govern operations are catalog IDs passed to the registry tools,
# which own their schemas, examples and checks. Code mode only points there.
def _is_operation_id(name: str) -> bool:
    domain, _, rest = name.partition(".")
    return domain in _DOMAINS and bool(rest)


def _unknown(name: str, tools: list[Tool]) -> str:
    if _is_operation_id(name):
        label, nearby = "operation", get_close_matches(name, list(OPERATIONS), n=3)
    else:
        label, nearby = "tool", _suggest(name, tools)
    hint = f" Did you mean {', '.join(nearby)}?" if nearby else ""
    return f"Unknown {label}: {name}.{hint}"


def _operation_hint(name: str) -> str:
    """Route a domain name or operation ID to the registry tools."""
    operations = [
        op for op in OPERATIONS.values() if name in (op.domain, op.operation_id)
    ]
    types = "/".join(
        sorted({t for op in operations for t in op.allowed_instance_types})
    )
    transports = "/".join(sorted({t for op in operations for t in op.transports}))
    profile = (
        f"Use a configured {types} profile (execute instance=NAME). "
        f"Supported transports: {transports}."
    )
    if name not in OPERATIONS:
        return (
            f"Discover {name} operation IDs "
            'in execute(access="read") with await call_tool("search_operations", '
            f'{{"domain": "{name}", "query": "KEYWORDS"}}) and return each '
            f"operation_id and description. {profile}"
        )
    operation = operations[0]
    effect = "destructive" if operation.destructive else operation.effect
    return (
        f"{name} ({effect}). Read its schema with "
        f'await call_tool("describe_operation", {{"operation_id": "{name}"}}), '
        f'then run it in execute(access="{operation.effect}") with '
        f'await call_tool("run_{operation.effect}_operation", '
        f'{{"operation_id": "{name}", "arguments": ARGUMENTS}}). {profile}'
    )


def _search_results(entries: list[str], total: int, limit: int) -> str:
    text = "\n\n".join(entries[:limit]) or "No matches."
    if total > limit:
        text += (
            f"\nShowing {limit} of {total} matches. Narrow the query or increase limit."
        )
    return text


def _call_effect(tool: Tool, params: dict) -> str:
    if condition := _FALSE_EFFECTS.get(tool.name):
        param, narrower = condition
        default = tool.parameters["properties"][param].get("default")
        if params.get(param, default) is False:
            return narrower
    return _effect(tool)


def _decode_table(obj: dict) -> dict | list:
    if obj.keys() != {"columns", "rows"}:
        return obj
    columns, rows = obj["columns"], obj["rows"]
    if (
        isinstance(columns, list)
        and all(isinstance(name, str) for name in columns)
        and len(set(columns)) == len(columns)
        and isinstance(rows, list)
        and all(isinstance(row, list) and len(row) == len(columns) for row in rows)
    ):
        return [dict(zip(columns, row)) for row in rows]
    return obj


def _nested_search(*args, **kwargs):
    raise ToolError(
        'Call Dataiku search directly with {"query": "tool name or keywords"}, '
        "then call execute with code and access."
    )


def _structure(value: Any) -> str:
    label = "top-level keys"
    if isinstance(value, list) and value and isinstance(value[0], dict):
        value = value[0]
        label = "row keys"
    if isinstance(value, dict):
        keys = [repr(key[:48]) for key in islice(value, 8)]
        if len(value) > len(keys):
            keys.append("...")
        return f"{label}: [{', '.join(keys)}]"
    return type(value).__name__


def _bounded(value: Any, text: str, size: int) -> Any:
    if size > OUTPUT_LIMIT:
        return {
            "truncated": True,
            "size": size,
            "limit": OUTPUT_LIMIT,
            "preview": text[:2000],
        }
    return value


def add_code_mode(mcp: FastMCP) -> None:
    catalog = _CodeCatalog()

    @mcp.tool(
        title="Search Dataiku Tools",
        tags={DSS_INDEPENDENT_TOOL_TAG},
        meta=INSTANCE_MANAGEMENT_POLICY,
        annotations={
            "readOnlyHint": True,
            "destructiveHint": False,
            "openWorldHint": False,
        },
    )
    async def search(
        query: str, ctx: Context, limit: Annotated[int, Field(ge=1)] = 8
    ) -> str:
        """Call this tool directly. Find hidden Dataiku tools by exact name or keywords, and Deployer or Govern operations by group or exact ID. Separate exact names with spaces or commas. An empty query lists names by module."""
        tools = [
            t for t in await catalog.get_tool_catalog(ctx) if t.name not in _VISIBLE
        ]
        if not query.strip():
            groups = defaultdict(list)
            for tool in tools:
                groups[_group(tool)].append(tool.name)
            groups["operation domains"].extend(_DOMAINS)
            return "\n".join(
                f"{group}: {', '.join(sorted(groups[group]))}"
                for group in sorted(groups)
            )
        by_name = {t.name: t for t in tools}
        names = list(
            dict.fromkeys(re.split(r"[\s,]+", query.lower().strip(" ,\n\t\r")))
        )
        if all(
            n in by_name or _is_operation_id(n) or ("_" in n and n.isidentifier())
            for n in names
        ):
            entries = []
            for name in names[:limit]:
                if name in by_name:
                    entries.append(_hit(by_name[name]))
                elif name in OPERATIONS:
                    entries.append(_operation_hint(name))
                else:
                    entries.append(_unknown(name, tools))
            return _search_results(entries, len(names), limit)
        terms = _words(query)
        # Whole words only: dotted data IDs such as bp.system.govern_project
        # are not group names.
        groups = {
            part.removesuffix("s") for name in names for part in name.split("-")
        } & _DOMAINS
        routes = [_operation_hint(domain) for domain in sorted(groups)]
        scored = []
        for tool in tools:
            score = (
                3 * len(terms & _words(tool.name))
                + 2 * len(terms & _words(_group(tool)))
                + len(terms & _words(tool.description or ""))
            )
            if score or tool.name in names:
                scored.append(
                    (
                        tool.name not in names,
                        -score,
                        _effect(tool) != "read",
                        tool.name,
                        tool,
                    )
                )
        hits = [row[-1] for row in sorted(scored)]
        if not hits and not routes and query.strip().isidentifier():
            nearby = _suggest(query.strip().lower(), tools)[:limit]
            if nearby:
                return f"Did you mean {', '.join(nearby)}?"
        entries = routes + [_hit(t) for t in hits[:limit]]
        return _search_results(entries, len(routes) + len(hits), limit)

    @mcp.tool(
        title="Execute Dataiku Calls",
        tags={DSS_INDEPENDENT_TOOL_TAG},
        meta=INSTANCE_MANAGEMENT_POLICY,
        annotations={
            "readOnlyHint": False,
            "destructiveHint": True,
            "openWorldHint": False,
        },
    )
    async def execute(
        code: str,
        ctx: Context,
        access: Literal["read", "write"],
        instance: str | None = None,
    ) -> Any:
        """Run Python with await call_tool(name, params). Choose read or write access for every script. Use write for mutations, including opening a Cobuild conversation. Return the answer or the write IDs."""
        calls = 0
        completed = []
        completed_writes = []
        unconfirmed_writes = []
        result_tools = {}
        pending = set()
        printed = []
        print_size = 0

        def capture(stream, text):
            nonlocal print_size
            if print_size < OUTPUT_LIMIT:
                printed.append(text[: OUTPUT_LIMIT - print_size])
            print_size += len(text)

        async def dispatch(name, params):
            token = _nested_name.set(name)
            try:
                if name in OPERATIONS:
                    raise ToolError(_operation_hint(name))
                tool = await ctx.fastmcp.get_tool(name)
                if tool is None:
                    tools = await catalog.get_tool_catalog(ctx)
                    raise NotFoundError(_unknown(name, tools))
                if not isinstance(params, dict):
                    raise ToolError(
                        f"Expected an argument dictionary.\n{_signature(tool)}"
                    )
                writes = _call_effect(tool, params) != "read"
                if writes and access == "read":
                    raise ToolError(
                        f'{name} writes. Re-run this script with execute(..., access="write").'
                    )
                if writes:
                    unconfirmed_writes.append(name)
                try:
                    result = await ctx.fastmcp.call_tool(name, params)
                except (ToolError, ValidationError, ValueError, TypeError) as exc:
                    detail = str(exc).replace(
                        "Use switch_instance", "Use execute(..., instance=NAME)"
                    )
                    raise ToolError(
                        f"{detail[:4000]}\nExpected: {_signature(tool)}"
                    ) from exc
                completed.append(name)
                if writes:
                    unconfirmed_writes.remove(name)
                    completed_writes.append(name)
            finally:
                _nested_name.reset(token)
            text = result.content[0].text
            try:
                value = json.loads(text, object_hook=_decode_table)
            except json.JSONDecodeError:
                value = text
            result_tools[name] = (tool, _structure(value))
            return value

        async def call_tool(name: str, params: dict | None = None) -> Any:
            nonlocal calls
            calls += 1
            if calls > MAX_TOOL_CALLS:
                raise ToolError(
                    f"Script exceeds the limit of {MAX_TOOL_CALLS} tool calls."
                )
            if name == "search":
                _nested_search()
            if name in {"execute", "switch_instance"}:
                raise ToolError(f"A script cannot call {name}.")
            # Own the callback even if Monty drops its awaiter on cancellation.
            task = asyncio.create_task(dispatch(name, {} if params is None else params))
            pending.add(task)
            task.add_done_callback(pending.discard)
            return await task

        instance_token = None
        if instance is not None:
            selected = await run_blocking(request.select_instance, instance)
            instance_token = request.pin_current_instance(selected)

        try:
            with fail_after(SCRIPT_TIMEOUT_SECONDS):
                async with (
                    AsyncMonty(max_processes=1) as pool,
                    pool.checkout(
                        limits={"max_memory": 100_000_000, "max_feed_duration_secs": 30}
                    ) as sandbox,
                ):
                    value = await sandbox.feed_run(
                        code,
                        external_lookup={
                            "call_tool": call_tool,
                            "search": _nested_search,
                        },
                        print_callback=capture,
                    )
            if value is None and print_size:
                text = "".join(printed)
                return _bounded(text, text, print_size)
            text = value if isinstance(value, str) else to_json(value).decode()
            # FastMCP otherwise emits no content blocks for these values.
            if value is None or (isinstance(value, (list, tuple)) and not value):
                return text
            return _bounded(value, text, len(text))
        except Exception as exc:
            detail = "Script timed out" if isinstance(exc, TimeoutError) else str(exc)
            inspect_state = bool(completed_writes or unconfirmed_writes)
            if (
                isinstance(exc, MontyRuntimeError)
                and isinstance(exc.exception(), (KeyError, AttributeError, TypeError))
                and result_tools
            ):
                results = "\n".join(
                    f"{_signature(tool)} — {structure}"
                    for tool, structure in result_tools.values()
                )
                detail = f"{type(exc.exception()).__name__}."
                if not inspect_state:
                    detail += " Re-run only the affected read."
                detail += f"\nCompleted result structures:\n{results}"
            message = (
                f"{detail[:8000]}\nCompleted calls: {', '.join(completed) or 'none'}."
            )
            if completed_writes:
                message += f"\nCompleted write calls: {', '.join(completed_writes)}."
            if unconfirmed_writes:
                message += f"\nWrite outcomes unknown: {', '.join(unconfirmed_writes)}."
            if inspect_state:
                message += "\nInspect state before retrying."
            raise ToolError(message) from exc
        finally:
            if instance_token is not None:
                request.reset_pinned_instance(instance_token)
            for task in pending:
                task.cancel()
            with CancelScope(shield=True):
                await asyncio.gather(*pending, return_exceptions=True)

    mcp.add_transform(catalog)
