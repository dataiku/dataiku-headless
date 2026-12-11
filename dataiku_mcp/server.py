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

"""FastMCP server construction, request middleware, and transport startup."""

import logging
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import NotFoundError
from fastmcp.server.auth import MultiAuth
from fastmcp.server.dependencies import get_access_token
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from mcp.types import CallToolRequestParams

from .http_auth import IDTokenOIDCProxy, IDTokenVerifier
from .config import http, request, stdio
from .instance_policy import (
    INSTANCE_MANAGEMENT_POLICY,
    SUPPORTED_DSS_INSTANCE_TYPES,
    require_instance_type,
)

logger = logging.getLogger("dataiku-mcp")


# Tools with this tag only manage MCP-local state and never create a DSS client.
DSS_INDEPENDENT_TOOL_TAG = "dss-independent"


def _http_auth() -> IDTokenVerifier | MultiAuth:
    auth_settings = http.get_auth_settings()
    direct_token_verifier = IDTokenVerifier(
        jwks_uri=auth_settings.jwks_uri,
        issuer=auth_settings.issuer,
        audience=auth_settings.required_audience,
    )
    interactive_enabled = auth_settings.interactive_login is not None
    if not interactive_enabled:
        return direct_token_verifier

    server_settings = http.get_server_settings()
    interactive_settings = auth_settings.interactive_login
    interactive_provider = IDTokenOIDCProxy(
        config_url=f"{auth_settings.issuer.rstrip('/')}/.well-known/openid-configuration",
        client_id=interactive_settings.client_id,
        client_secret=interactive_settings.client_secret,
        token_verifier=direct_token_verifier,
        base_url=server_settings.public_url,
        verify_id_token=True,
        forward_resource=False,
    )
    interactive_provider.update_default_scopes(auth_settings.scopes)
    return MultiAuth(server=interactive_provider, verifiers=direct_token_verifier)


class RequestContextMiddleware(Middleware):
    """Bind request identity, active instance, and provider ID tokens."""

    async def on_call_tool(
        self,
        context: MiddlewareContext[CallToolRequestParams],
        call_next: CallNext[CallToolRequestParams, Any],
    ) -> Any:
        http_identity_reset_token = None
        dss_token_reset_token = None
        pinned_instance_reset_token = None

        access_token = get_access_token()
        if access_token is not None:
            claims = access_token.claims
            http_identity_reset_token = request.bind_http_identity(
                claims.get("iss"), claims.get("sub")
            )

        try:
            pinned_instance_reset_token = request.pin_current_instance()
            tool_name = context.message.name
            tool_server = (
                context.fastmcp_context.fastmcp if context.fastmcp_context else mcp
            )
            tool = await tool_server.get_tool(tool_name)
            if tool is None:
                raise NotFoundError(f"Unknown tool: {tool_name!r}")
            try:
                instance = request.get_pinned_instance()
            except ValueError:
                if tool.meta != INSTANCE_MANAGEMENT_POLICY:
                    raise
                instance = None
            require_instance_type(
                tool_name, instance.instance_type if instance else None, tool.meta
            )
            requires_dss_token = (
                instance is not None and DSS_INDEPENDENT_TOOL_TAG not in tool.tags
            )
            if tool_name == "get_current_instance" and instance is not None:
                requires_dss_token = (
                    instance.instance_type in SUPPORTED_DSS_INSTANCE_TYPES
                )
            if access_token is not None and requires_dss_token:
                if instance.instance_type == "govern":
                    raise ValueError(
                        "Govern operations require stdio; HTTP authentication is unsupported."
                    )
                dss_token_reset_token = request.bind_http_dss_token(access_token.token)
            return await call_next(context)
        finally:
            if dss_token_reset_token is not None:
                request.reset_http_dss_token(dss_token_reset_token)
            if pinned_instance_reset_token is not None:
                request.reset_pinned_instance(pinned_instance_reset_token)
            if http_identity_reset_token is not None:
                request.reset_http_identity(http_identity_reset_token)


mcp = FastMCP("Dataiku", middleware=[RequestContextMiddleware()])


def run_stdio_server(settings_path: Path | None = None):
    """Run the MCP server in stdio mode."""
    logging.basicConfig(level=logging.INFO)
    logger.info("Starting Dataiku MCP server (stdio)")
    stdio.set_settings_path(settings_path)
    stdio.initialize_config()
    mcp.run(transport="stdio")


def run_http_server(settings_path: Path | None = None):
    """Run the MCP server with authenticated Streamable HTTP transport."""
    logging.basicConfig(level=logging.INFO)
    logger.info("Starting Dataiku MCP server (streamable HTTP)")
    http.set_settings_path(settings_path)
    http.initialize_config()
    server_settings = http.get_server_settings()
    mcp.auth = _http_auth()
    mcp.run(
        transport="streamable-http",
        host=server_settings.host,
        port=server_settings.port,
        path=server_settings.path,
    )
