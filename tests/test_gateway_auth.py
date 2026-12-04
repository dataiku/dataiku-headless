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

"""Native Gateway authentication and request isolation over real MCP HTTP."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from fastmcp import Client, FastMCP
from fastmcp.client.transports import StreamableHttpTransport
from pydantic import ValidationError

from dataiku_mcp import auth, server
from dataiku_mcp.config import http, request
from dataiku_mcp.config.models import HTTPConfig
from dataiku_mcp.instance_policy import PROJECT_READ_POLICY

SERVICE_TOKEN = "test-service-token-" + "x" * 32


def config(credential_header="X-MCP-API-Key", identity_header="X-MCP-Connection"):
    return HTTPConfig.model_validate(
        {
            "server": {"host": "127.0.0.1", "port": 8000, "path": "/mcp"},
            "auth": {
                "provider": "gateway",
                "gateway_token": SERVICE_TOKEN,
                "credential_header": credential_header,
                "identity_header": identity_header,
            },
            "dss_instances": {
                name: {"url": f"https://{name}.example", "instance_type": "design"}
                for name in ("sandbox", "prod")
            },
        }
    )


def test_gateway_configuration_does_not_require_oidc_or_delegation():
    value = config()
    assert value.dss_instances["sandbox"].to_instance("sandbox").api_key is None
    assert SERVICE_TOKEN not in repr(value)
    for bad in ("", "short", "x" * 32 + "\n"):
        document = value.model_dump()
        document["auth"]["gateway_token"] = bad
        with pytest.raises(ValidationError):
            HTTPConfig.model_validate(document)


def test_gateway_verifier_rejects_dss_pat_as_service_auth():
    verifier = auth.GatewayTokenVerifier(SERVICE_TOKEN)
    assert asyncio.run(verifier.verify_token("native-dss-pat")) is None
    accepted = asyncio.run(verifier.verify_token(SERVICE_TOKEN))
    assert accepted.client_id == "gateway"
    assert accepted.claims["iss"] == "urn:mcp:gateway"
    assert "native-dss-pat" not in repr(verifier)


@pytest.mark.parametrize(
    "credential_header,identity_header",
    [("X-MCP-API-Key", "X-MCP-Connection"), ("api-key", "X-Connection-Id")],
)
def test_http_forwarded_keys_are_isolated_without_exchange(
    monkeypatch, credential_header, identity_header
):
    settings = config(credential_header, identity_header)
    monkeypatch.setattr(http, "_config", settings)
    monkeypatch.setattr(http, "_user_selections", {})
    verifier = auth.GatewayTokenVerifier(SERVICE_TOKEN)
    app_server = FastMCP(
        "PAT test", auth=verifier, middleware=[server.RequestContextMiddleware()]
    )
    seen = []

    def create_client(url, **kwargs):
        assert "jwt_bearer_token" not in kwargs
        key = kwargs["api_key"]
        assert key in {"designer-pat", "admin-pat"}
        seen.append((url, key, request.get_request_owner()))
        return SimpleNamespace(
            _session=SimpleNamespace(verify=True),
            role="admin" if key == "admin-pat" else "designer",
        )

    monkeypatch.setattr(auth.dataikuapi, "DSSClient", create_client)

    async def no_exchange(_token):
        pytest.fail("PAT mode must not call an identity provider")

    monkeypatch.setattr(server, "exchange_http_token", no_exchange)

    @app_server.tool(meta=PROJECT_READ_POLICY)
    async def inspect_target() -> str:
        client = auth.get_dss_client()
        await asyncio.sleep(0)
        return json.dumps(
            {"instance": request.get_pinned_instance().name, "role": client.role}
        )

    app = app_server.http_app(path="/mcp", stateless_http=True, json_response=True)

    def factory(**kwargs):
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), **kwargs)

    async def invoke(instance, pat, owner, service=SERVICE_TOKEN):
        transport = StreamableHttpTransport(
            "https://headless.example/mcp",
            headers={
                "Authorization": "Bearer " + service,
                "X-Dataiku-Instance": instance,
                credential_header: pat,
                identity_header: owner,
            },
            httpx_client_factory=factory,
        )
        async with Client(transport) as client:
            return await client.call_tool("inspect_target")

    async def run():
        async with app.lifespan(app):
            results = await asyncio.gather(
                invoke("sandbox", "designer-pat", "a" * 64),
                invoke("sandbox", "admin-pat", "b" * 64),
                invoke("prod", "designer-pat", "c" * 64),
            )
            assert [json.loads(result.content[0].text) for result in results] == [
                {"instance": "sandbox", "role": "designer"},
                {"instance": "sandbox", "role": "admin"},
                {"instance": "prod", "role": "designer"},
            ]
            assert len({owner for _, _, owner in seen}) == 3
            count = len(seen)
            for instance, pat, owner in (
                ("unknown", "designer-pat", "a" * 64),
                ("sandbox", "", "a" * 64),
                ("sandbox", "designer-pat", ""),
            ):
                with pytest.raises(Exception):
                    await invoke(instance, pat, owner)
            with pytest.raises(Exception):
                await invoke(
                    "sandbox", "designer-pat", "a" * 64, service="wrong-service"
                )
            assert len(seen) == count
        assert not request.is_http_request()
        assert request.get_http_api_key() is None

    asyncio.run(run())


def test_oauth_requests_cannot_inject_native_pat_headers(monkeypatch):
    monkeypatch.setattr(
        server,
        "get_access_token",
        lambda: SimpleNamespace(
            token="oauth-token", claims={"iss": "https://idp.example", "sub": "alice"}
        ),
    )
    monkeypatch.setattr(
        server, "get_http_headers", lambda: {"x-mcp-api-key": "native-pat"}
    )

    async def no_call(_):
        pytest.fail("Mixed authentication paths must not dispatch")

    with pytest.raises(ValueError, match="explicit gateway"):
        asyncio.run(
            server.RequestContextMiddleware().on_call_tool(SimpleNamespace(), no_call)
        )
    assert not request.is_http_request()


@pytest.mark.parametrize(
    "credential_header,identity_header",
    [
        ("Authorization", "X-Identity"),
        ("api-key", "API-KEY"),
        ("X-Dataiku-Instance", "X-Identity"),
        ("X-Forwarded-User", "X-Identity"),
    ],
)
def test_gateway_headers_cannot_override_transport_or_routing(
    credential_header, identity_header
):
    with pytest.raises(ValidationError):
        config(credential_header, identity_header)
