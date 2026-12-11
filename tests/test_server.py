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

"""Runtime tests for MCP server startup."""

from pathlib import Path
from types import SimpleNamespace

import pytest

import dataiku_mcp
import dataiku_mcp.server as server
from dataiku_mcp.config import http, stdio
from dataiku_mcp.config.models import (
    HTTPAuthConfig,
    OIDCInteractiveLoginConfig,
    HTTPServerConfig,
)


def _server_settings():
    return HTTPServerConfig(
        host="127.0.0.1",
        port=8000,
        path="/mcp",
        public_url="https://mcp.example",
    )


def _generic_auth_settings(interactive_login=None):
    return HTTPAuthConfig(
        issuer="https://idp.example",
        jwks_uri="https://idp.example/jwks",
        required_audience="dataiku-mcp",
        interactive_login=interactive_login,
    )


def test_run_stdio_server_uses_stdio(monkeypatch):
    calls = []
    paths = []
    monkeypatch.setattr(stdio, "set_settings_path", lambda path: paths.append(path))
    monkeypatch.setattr(
        stdio,
        "initialize_config",
        lambda: calls.append("initialize_stdio"),
    )
    monkeypatch.setattr(
        dataiku_mcp.mcp,
        "run",
        lambda **kwargs: calls.append(("run", kwargs)),
    )

    dataiku_mcp.run_stdio_server(Path("/tmp/stdio-config.json"))

    assert paths == [Path("/tmp/stdio-config.json")]
    assert calls == ["initialize_stdio", ("run", {"transport": "stdio"})]


def test_run_http_server_uses_streamable_http(monkeypatch):
    calls = []
    paths = []
    stdio_initializations = []
    monkeypatch.setattr(
        stdio,
        "initialize_config",
        lambda: stdio_initializations.append(True),
    )
    monkeypatch.setattr(
        http, "initialize_config", lambda: calls.append("initialize_http")
    )
    monkeypatch.setattr(
        http,
        "get_server_settings",
        _server_settings,
    )
    auth = object()
    monkeypatch.setattr(server, "_http_auth", lambda: auth)
    monkeypatch.setattr(http, "set_settings_path", lambda path: paths.append(path))
    monkeypatch.setattr(dataiku_mcp.mcp, "run", lambda **kwargs: calls.append(kwargs))

    dataiku_mcp.run_http_server(Path("/tmp/http.json"))

    assert calls == [
        "initialize_http",
        {
            "transport": "streamable-http",
            "host": "127.0.0.1",
            "port": 8000,
            "path": "/mcp",
        },
    ]
    assert dataiku_mcp.mcp.auth is auth
    assert paths == [Path("/tmp/http.json")]
    assert stdio_initializations == []


@pytest.mark.parametrize(
    "issuer,jwks_uri",
    [
        ("https://accounts.google.com", "https://www.googleapis.com/oauth2/v3/certs"),
        (
            "https://login.microsoftonline.com/tenant/v2.0",
            "https://login.microsoftonline.com/tenant/discovery/v2.0/keys",
        ),
        ("https://org.okta.com", "https://org.okta.com/oauth2/v1/keys"),
        (
            "https://auth.example/realms/headless",
            "https://auth.example/realms/headless/protocol/openid-connect/certs",
        ),
    ],
)
@pytest.mark.parametrize("interactive", [False, True])
def test_http_auth_validates_id_tokens_and_optionally_proxies_login(
    monkeypatch, interactive, issuer, jwks_uri
):
    settings = _generic_auth_settings(
        OIDCInteractiveLoginConfig(client_id="dataiku-mcp", client_secret="secret")
        if interactive
        else None
    )
    settings = settings.model_copy(update={"issuer": issuer, "jwks_uri": jwks_uri})
    monkeypatch.setattr(http, "get_auth_settings", lambda: settings)
    monkeypatch.setattr(http, "get_server_settings", _server_settings)
    calls = {}
    verifier = object()
    proxy = SimpleNamespace(
        update_default_scopes=lambda scopes: calls.update(scopes=scopes)
    )
    monkeypatch.setattr(
        server,
        "IDTokenVerifier",
        lambda **kwargs: calls.update(verifier=kwargs) or verifier,
    )
    monkeypatch.setattr(
        server, "IDTokenOIDCProxy", lambda **kwargs: calls.update(proxy=kwargs) or proxy
    )
    monkeypatch.setattr(
        server, "MultiAuth", lambda **kwargs: calls.update(multi=kwargs) or "combined"
    )
    result = server._http_auth()
    assert calls["verifier"] == dict(
        jwks_uri=settings.jwks_uri,
        issuer=settings.issuer,
        audience=settings.required_audience,
    )
    if interactive:
        assert result == "combined"
        assert calls["proxy"] == dict(
            config_url=f"{settings.issuer}/.well-known/openid-configuration",
            client_id=settings.required_audience,
            client_secret="secret",
            token_verifier=verifier,
            base_url="https://mcp.example",
            verify_id_token=True,
            forward_resource=False,
        )
        assert calls["scopes"] == ["openid", "email"]
        assert calls["multi"] == dict(server=proxy, verifiers=verifier)
    else:
        assert result is verifier
        assert "proxy" not in calls
