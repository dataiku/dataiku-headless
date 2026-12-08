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

"""Dataiku connection discovery and inspection tools."""

from typing import Annotated

from fastmcp import Context
from pydantic import Field

from ..instance_policy import ADMIN_POLICY
from ..server import mcp
from ..executors import run_blocking
from dataiku_mcp.utils.serialization import columnar, compact_json, omit_empty
from ..utils.connections import (
    KNOWN_CONNECTION_TYPES,
    ConnectionCategoryFilter,
    ConnectionTypeFilter,
    connection_types_to_query,
    discover_connections,
)
from ..auth import get_dss_client
from dataiku_mcp.utils.validation import (
    require_non_empty_string as _require_non_empty_string,
)

from dataiku_mcp.utils.redaction import redact_sensitive_data as _redact_sensitive_data


@mcp.tool(
    meta=ADMIN_POLICY,
    title="List Connections",
    annotations={
        "readOnlyHint": True,
        "destructiveHint": False,
        "openWorldHint": False,
    },
)
async def list_connections(
    ctx: Context,
    connection_type: ConnectionTypeFilter = "all",
    connection_category: ConnectionCategoryFilter = "all",
) -> str:
    """Discover which connections exist before choosing where a new asset should live."""
    connection_type = _require_non_empty_string(connection_type, "connection_type")
    types_to_query = connection_types_to_query(connection_type, connection_category)

    await ctx.info(
        "Listing Dataiku connections "
        f"(type={connection_type}, category={connection_category})..."
    )

    connections = await run_blocking(
        lambda: discover_connections(
            get_dss_client().list_connections_names, types_to_query
        )
    )

    result: dict = {
        "connections": columnar(connections, ["name", "type", "category"]),
    }
    if (
        connection_type != "all"
        and not connections
        and connection_type not in KNOWN_CONNECTION_TYPES
    ):
        result["warning"] = (
            f"No connections found for type '{connection_type}', and it is not a known "
            f"Dataiku connection type. Known types: {sorted(KNOWN_CONNECTION_TYPES)}"
        )

    return compact_json(result)


@mcp.tool(
    meta=ADMIN_POLICY,
    title="Get Connection Info",
    annotations={
        "readOnlyHint": True,
        "destructiveHint": False,
        "openWorldHint": False,
    },
)
async def get_connection_info(
    connection_name: str,
    ctx: Context,
    contextual_project_key: Annotated[
        str | None,
        Field(description="Resolves project variables in the connection's settings."),
    ] = None,
) -> str:
    """Read one connection's type and non-secret settings."""
    connection_name = _require_non_empty_string(connection_name, "connection_name")
    if contextual_project_key is not None:
        contextual_project_key = _require_non_empty_string(
            contextual_project_key, "contextual_project_key"
        )

    await ctx.info(f"Loading info for Dataiku connection '{connection_name}'...")

    raw_info = await run_blocking(
        lambda: dict(
            get_dss_client()
            .get_connection(connection_name)
            .get_info(contextual_project_key=contextual_project_key)
        )
    )

    result = {
        "info": _redact_sensitive_data(raw_info),
    }

    # Lever 4: omit top-level fields whose value carries no information
    # (None / "" / [] / {}). Keeps False and 0. Does not recurse into the
    # raw `info` blob — only drops it when the whole object is empty.
    result = omit_empty(result)

    return compact_json(result)


@mcp.tool(
    meta=ADMIN_POLICY,
    title="Test Connection",
    annotations={
        "readOnlyHint": True,
        "destructiveHint": False,
        "openWorldHint": False,
    },
)
async def test_connection(connection_name: str, ctx: Context) -> str:
    """Check whether a connection can actually be reached right now."""
    connection_name = _require_non_empty_string(connection_name, "connection_name")
    await ctx.info(f"Testing Dataiku connection '{connection_name}'...")

    raw_result = await run_blocking(
        lambda: get_dss_client().get_connection(connection_name).test()
    )

    result = {
        "test": _redact_sensitive_data(raw_result),
    }

    # Lever 4: omit top-level fields whose value carries no information
    # (None / "" / [] / {}). Keeps False and 0. Does not recurse into the
    # raw `test` blob — only drops it when the whole object is empty.
    result = omit_empty(result)

    return compact_json(result)
