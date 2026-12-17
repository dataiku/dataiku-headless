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
    HTTPServerConfig,
)


def _server_settings():
    return HTTPServerConfig(
        host="127.0.0.1",
        port=8000,
        path="/mcp",
        public_url="https://mcp.example",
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


@pytest.mark.parametrize("state_path", [None, Path("/tmp/state.json")])
def test_run_http_server_uses_streamable_http(monkeypatch, state_path):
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

    states = []
    monkeypatch.setattr(http, "set_state_path", lambda path: states.append(path))
    dataiku_mcp.run_http_server(Path("/tmp/http.json"), state_path=state_path)
    assert states == [state_path]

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
@pytest.mark.parametrize(
    "extra_params", [{}, {"access_type": "offline", "prompt": "consent"}]
)
def test_http_auth_always_uses_oidc_login(monkeypatch, issuer, jwks_uri, extra_params):
    settings = HTTPAuthConfig(
        issuer=issuer,
        client_id="dataiku-mcp",
        client_secret="secret",
        extra_authorize_params=extra_params,
    )
    monkeypatch.setattr(http, "get_auth_settings", lambda: settings)
    monkeypatch.setattr(http, "get_server_settings", _server_settings)
    calls = {}
    proxy = SimpleNamespace(
        update_default_scopes=lambda scopes: calls.update(scopes=scopes)
    )
    monkeypatch.setattr(
        server, "IDTokenOIDCProxy", lambda **kwargs: calls.update(proxy=kwargs) or proxy
    )
    result = server._http_auth()
    assert result is proxy
    assert calls["proxy"] == dict(
        issuer=settings.issuer,
        client_id=settings.client_id,
        client_secret="secret",
        base_url="https://mcp.example",
        extra_authorize_params=extra_params,
    )
    assert calls["scopes"] == ["openid", "email"]
