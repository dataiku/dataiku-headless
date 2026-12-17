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

"""Real signed ID tokens through the FastMCP OIDC session adapter."""

import asyncio
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from joserfc import jwk, jwt
from key_value.aio.stores.memory import MemoryStore
from fastmcp.server.auth.oidc_proxy import OIDCConfiguration
from fastmcp.server.auth.oauth_proxy.models import (
    ClientCode,
    JTIMapping,
    UpstreamTokenSet,
)

from dataiku_mcp.http_auth import IDTokenOIDCProxy, IDTokenVerifier


@pytest.fixture
def signing_keys():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public = (
        private.public_key()
        .public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        .decode()
    )
    return jwk.import_key(pem, "RSA"), public


def signed_token(keys, **overrides):
    now = int(time.time())
    claims = dict(
        iss="https://idp.example",
        sub="alice",
        aud="login-client",
        exp=now + 600,
        iat=now - 1,
        email="alice@example.com",
    )
    claims.update(overrides)
    claims = {key: value for key, value in claims.items() if value is not None}
    return jwt.encode({"alg": "RS256"}, claims, keys[0])


def verifier(keys):
    return IDTokenVerifier(
        public_key=keys[1], issuer="https://idp.example", audience="login-client"
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "https://other.example"},
        {"aud": "other-client"},
        {"exp": 1},
        {"exp": None},
        {"iat": None},
        {"iat": int(time.time()) + 3600},
        {"sub": None},
        {"sub": ""},
        {"nbf": int(time.time()) + 3600},
        {"azp": "other-client"},
    ],
)
def test_invalid_id_tokens_are_rejected(signing_keys, changes):
    assert (
        asyncio.run(
            verifier(signing_keys).verify_token(signed_token(signing_keys, **changes))
        )
        is None
    )


@pytest.mark.parametrize("claim", ["iat", "nbf"])
def test_small_clock_skew_is_tolerated(signing_keys, claim):
    token = signed_token(signing_keys, **{claim: int(time.time()) + 30})
    assert asyncio.run(verifier(signing_keys).verify_token(token)) is not None


@pytest.mark.parametrize("audience", ["login-client", ["login-client", "dataiku"]])
def test_id_tokens_need_no_api_scopes_and_support_audience_arrays(
    signing_keys, audience
):
    token = signed_token(signing_keys, aud=audience)
    verified = asyncio.run(verifier(signing_keys).verify_token(token))
    assert verified.token == token
    assert verified.claims["email"] == "alice@example.com"
    assert verified.scopes == []


def test_opaque_and_bad_signature_rejected(signing_keys):
    check = verifier(signing_keys)
    assert asyncio.run(check.verify_token("ya29.opaque")) is None
    token = signed_token(signing_keys)
    header, payload, _ = token.split(".")
    assert asyncio.run(check.verify_token(f"{header}.{payload}.AAAA")) is None


@pytest.fixture
def proxy(monkeypatch, signing_keys):
    config = OIDCConfiguration(
        strict=True,
        response_types_supported=["code"],
        subject_types_supported=["public"],
        id_token_signing_alg_values_supported=["RS256"],
        issuer="https://idp.example",
        authorization_endpoint="https://idp.example/authorize",
        token_endpoint="https://idp.example/token",
        jwks_uri="https://idp.example/keys",
    )
    monkeypatch.setattr(
        OIDCConfiguration, "get_oidc_configuration", lambda *args, **kwargs: config
    )

    async def verification_key(self, token):
        return signing_keys[1]

    monkeypatch.setattr(IDTokenVerifier, "_get_verification_key", verification_key)
    provider = IDTokenOIDCProxy(
        issuer="https://idp.example",
        client_id="login-client",
        client_secret="test-secret",
        base_url="https://mcp.example",
        client_storage=MemoryStore(),
        jwt_signing_key="test-session-signing-key",
        extra_authorize_params={"access_type": "offline", "prompt": "consent"},
    )
    provider.set_mcp_path("/mcp")
    return provider


async def store_session(proxy, id_token, *, refresh=False):
    now = time.time()
    upstream = UpstreamTokenSet(
        upstream_token_id="upstream",
        access_token="ya29.opaque-access-token",
        refresh_token="refresh" if refresh else None,
        refresh_token_expires_at=now + 7200 if refresh else None,
        expires_at=now + 3600,
        token_type="Bearer",
        scope="openid email",
        client_id="agent",
        created_at=now,
        raw_token_data={"id_token": id_token} if id_token is not None else {},
    )
    await proxy._upstream_token_store.put(key="upstream", value=upstream)
    await proxy._jti_mapping_store.put(
        key="session",
        value=JTIMapping(jti="session", upstream_token_id="upstream", created_at=now),
    )
    return proxy.jwt_issuer.issue_access_token(
        client_id="agent", scopes=["openid", "email"], jti="session"
    )


def test_session_resolves_to_exact_id_token_and_its_expiry(proxy, signing_keys):
    async def run():
        token = signed_token(signing_keys)
        session = await store_session(proxy, token)
        verified = await proxy.load_access_token(session)
        assert session != token
        assert verified.token == token
        assert (
            verified.expires_at
            == jwt.decode(token, jwk.import_key(signing_keys[1], "RSA")).claims["exp"]
        )
        assert verified.claims["sub"] == "alice"

    asyncio.run(run())


@pytest.mark.parametrize("replacement", ["valid", "missing", "expired", "failed"])
def test_expired_id_token_refreshes_even_when_access_token_is_not_expired(
    proxy, signing_keys, monkeypatch, replacement
):
    calls = []

    @asynccontextmanager
    async def client():
        async def refresh_token(**kwargs):
            calls.append(kwargs)
            assert "access_type" not in kwargs and "prompt" not in kwargs
            if replacement == "failed":
                raise ValueError("refresh revoked")
            response = dict(
                access_token="new-access-token",
                expires_in=3600,
                refresh_token="rotated-refresh",
            )
            if replacement != "missing":
                response["id_token"] = signed_token(
                    signing_keys,
                    exp=int(time.time()) + 600 if replacement == "valid" else 1,
                )
            return response

        yield SimpleNamespace(refresh_token=refresh_token)

    monkeypatch.setattr(proxy, "_upstream_oauth_client", client)

    async def run():
        session = await store_session(
            proxy, signed_token(signing_keys, exp=1), refresh=True
        )
        verified = await proxy.load_access_token(session)
        if replacement == "valid":
            assert verified is not None
            assert verified.token != "new-access-token"
            assert verified.claims["sub"] == "alice"
            stored = await proxy._upstream_token_store.get(key="upstream")
            assert stored.refresh_token == "rotated-refresh"
        else:
            assert verified is None
        assert len(calls) == 1

    asyncio.run(run())


@pytest.mark.parametrize("id_token", [None, "not-a-jwt"])
def test_missing_or_malformed_id_token_does_not_fall_back_to_access_token(
    proxy, id_token
):
    async def run():
        session = await store_session(proxy, id_token)
        assert await proxy.load_access_token(session) is None

    asyncio.run(run())


@pytest.mark.parametrize("refresh", [False, True])
def test_authorization_code_session_keeps_provider_id_token_server_side(
    proxy, signing_keys, refresh
):
    async def run():
        token = signed_token(signing_keys)
        code = ClientCode(
            code="login-code",
            client_id="agent",
            redirect_uri="http://localhost/callback",
            code_challenge=None,
            code_challenge_method="plain",
            scopes=["openid", "email"],
            idp_tokens={
                "access_token": "opaque-access-token",
                "id_token": token,
                "expires_in": 3600,
            },
            expires_at=time.time() + 60,
            created_at=time.time(),
        )
        if refresh:
            code.idp_tokens["refresh_token"] = "provider-refresh"
        await proxy._code_store.put(key=code.code, value=code)
        result = await proxy.exchange_authorization_code(
            SimpleNamespace(client_id="agent"),
            SimpleNamespace(code=code.code, scopes=code.scopes),
        )
        assert bool(result.refresh_token) is refresh
        assert result.refresh_token != "provider-refresh"
        assert result.access_token not in {token, "opaque-access-token"}
        verified = await proxy.load_access_token(result.access_token)
        assert verified.token == token
        assert await proxy._code_store.get(key=code.code) is None

    asyncio.run(run())


def test_login_requests_configured_identity_scopes_without_mutating_client_params(
    proxy, monkeypatch
):
    from fastmcp.server.auth.oidc_proxy import OIDCProxy
    from mcp.server.auth.provider import AuthorizationParams

    captured = []

    async def authorize(self, client, params):
        captured.append(params.scopes)
        return "https://mcp.example/consent"

    monkeypatch.setattr(OIDCProxy, "authorize", authorize)
    proxy.update_default_scopes(["openid", "email", "profile"])
    params = AuthorizationParams(
        state="state",
        scopes=["email"],
        code_challenge="challenge",
        redirect_uri="http://localhost/callback",
        redirect_uri_provided_explicitly=True,
    )
    asyncio.run(proxy.authorize(SimpleNamespace(client_id="agent"), params))
    assert captured == [["openid", "email", "profile"]]
    assert params.scopes == ["email"]


def test_http_boundary_accepts_only_headless_sessions(proxy, signing_keys):
    import httpx
    from fastmcp import FastMCP

    async def run():
        app = FastMCP("auth-boundary", auth=proxy).http_app(
            path="/mcp", stateless_http=True, json_response=True
        )
        async with app.router.lifespan_context(app):
            token = signed_token(signing_keys)
            session = await store_session(proxy, token)
            body = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            }
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="https://mcp.example"
            ) as client:
                headers = {"Accept": "application/json, text/event-stream"}
                expired_session = proxy.jwt_issuer.issue_access_token(
                    client_id="agent",
                    scopes=["openid", "email"],
                    jti="session",
                    expires_in=-10,
                )
                missing_session = proxy.jwt_issuer.issue_access_token(
                    client_id="agent", scopes=["openid", "email"], jti="missing-session"
                )
                for rejected in (
                    None,
                    token,
                    "invalid-session",
                    expired_session,
                    missing_session,
                ):
                    auth = {"Authorization": f"Bearer {rejected}"} if rejected else {}
                    response = await client.post(
                        "/mcp", json=body, headers={**headers, **auth}
                    )
                    assert response.status_code == 401
                response = await client.post(
                    "/mcp",
                    json=body,
                    headers={**headers, "Authorization": f"Bearer {session}"},
                )
                assert response.status_code == 200, response.text
                assert (
                    response.json()["result"]["serverInfo"]["name"] == "auth-boundary"
                )

    asyncio.run(run())


@pytest.mark.parametrize(
    "issuer",
    [
        "https://accounts.google.com",
        "https://login.microsoftonline.com/tenant/v2.0",
        "https://org.okta.com",
        "https://auth.example/realms/headless",
    ],
)
def test_discovery_builds_id_verifier_once(monkeypatch, issuer):
    calls = []

    def discovery(url, **kwargs):
        assert kwargs["strict"] is True
        calls.append(str(url))
        return OIDCConfiguration(
            strict=kwargs["strict"],
            response_types_supported=["code"],
            subject_types_supported=["public"],
            id_token_signing_alg_values_supported=["RS256"],
            issuer=issuer,
            jwks_uri=f"{issuer}/keys",
            authorization_endpoint=f"{issuer}/authorize",
            token_endpoint=f"{issuer}/token",
        )

    monkeypatch.setattr(OIDCConfiguration, "get_oidc_configuration", discovery)
    proxy = IDTokenOIDCProxy(
        issuer=issuer,
        client_id="login-client",
        client_secret="test-secret",
        base_url="https://mcp.example",
        client_storage=MemoryStore(),
    )
    assert calls == [f"{issuer}/.well-known/openid-configuration"]
    assert isinstance(proxy._token_validator, IDTokenVerifier)
    assert proxy._token_validator.issuer == issuer
    assert proxy._token_validator.audience == "login-client"
    assert proxy._token_validator.jwks_uri == f"{issuer}/keys"


@pytest.mark.parametrize("failure", ["issuer", "jwks", "endpoint", "unavailable"])
def test_discovery_fails_closed(monkeypatch, failure):
    def discovery(url, **kwargs):
        if failure == "unavailable":
            raise ValueError("discovery unavailable")
        return OIDCConfiguration(
            strict=kwargs["strict"],
            response_types_supported=["code"],
            subject_types_supported=["public"],
            id_token_signing_alg_values_supported=["RS256"],
            issuer="https://other.example"
            if failure == "issuer"
            else "https://idp.example",
            jwks_uri=None if failure == "jwks" else "https://idp.example/keys",
            authorization_endpoint=None
            if failure == "endpoint"
            else "https://idp.example/authorize",
            token_endpoint="https://idp.example/token",
        )

    monkeypatch.setattr(OIDCConfiguration, "get_oidc_configuration", discovery)
    with pytest.raises(ValueError):
        IDTokenOIDCProxy(
            issuer="https://idp.example",
            client_id="login-client",
            client_secret="test-secret",
            base_url="https://mcp.example",
            client_storage=MemoryStore(),
        )


@pytest.mark.parametrize("missing", ["jwks_uri", "response_types_supported"])
def test_discovery_enforces_strict_metadata_even_if_provider_disables_it(
    monkeypatch, missing
):
    import httpx

    metadata = dict(
        strict=False,
        issuer="https://idp.example",
        authorization_endpoint="https://idp.example/authorize",
        token_endpoint="https://idp.example/token",
        jwks_uri="https://idp.example/keys",
        response_types_supported=["code"],
        subject_types_supported=["public"],
        id_token_signing_alg_values_supported=["RS256"],
    )
    del metadata[missing]
    monkeypatch.setattr(
        httpx,
        "get",
        lambda url, **kwargs: httpx.Response(
            200, json=metadata, request=httpx.Request("GET", str(url))
        ),
    )
    with pytest.raises(ValueError, match=missing):
        IDTokenOIDCProxy(
            issuer="https://idp.example",
            client_id="login-client",
            client_secret="test-secret",
            base_url="https://mcp.example",
            client_storage=MemoryStore(),
        )


def test_authorization_extras_only_reach_upstream_login_url(proxy):
    from urllib.parse import parse_qs, urlsplit

    params = parse_qs(
        urlsplit(
            proxy._build_upstream_authorize_url(
                "transaction-state",
                {
                    "scopes": ["openid", "email"],
                    "proxy_code_verifier": "pkce-secret",
                    "resource": "https://mcp.example/mcp",
                    "client_redirect_uri": "http://localhost/callback",
                },
            )
        ).query
    )
    assert params["access_type"] == ["offline"]
    assert params["prompt"] == ["consent"]
    assert params["state"] == ["transaction-state"]
    assert params["scope"] == ["openid email"]
    assert params["client_id"] == ["login-client"]
    assert params["redirect_uri"] == ["https://mcp.example/auth/callback"]
    assert params["response_type"] == ["code"]
    assert params["code_challenge_method"] == ["S256"]
    assert params["code_challenge"] and params["code_challenge"] != ["pkce-secret"]
    assert "resource" not in params
    assert proxy._extra_token_params == {}


def test_refresh_without_new_id_token_ends_session(proxy, signing_keys, monkeypatch):
    calls = []

    @asynccontextmanager
    async def client():
        async def refresh_token(**kwargs):
            calls.append(kwargs)
            return dict(
                access_token="new-access-token",
                expires_in=3600,
                refresh_token=f"rotated-{len(calls)}",
            )

        yield SimpleNamespace(refresh_token=refresh_token)

    monkeypatch.setattr(proxy, "_upstream_oauth_client", client)

    async def run():
        session = await store_session(
            proxy, signed_token(signing_keys, exp=1), refresh=True
        )
        for _ in range(3):
            assert await proxy.load_access_token(session) is None
        assert len(calls) == 1
        assert await proxy._upstream_token_store.get(key="upstream") is None

    asyncio.run(run())
