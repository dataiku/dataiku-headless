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

"""OIDC login that retains the verified provider ID token for Dataiku."""

import math
import time

from fastmcp.server.auth.oidc_proxy import OIDCProxy
from fastmcp.server.auth.providers.jwt import JWTVerifier
from fastmcp.server.auth.auth import AccessToken
from fastmcp.server.auth.oauth_proxy.models import UpstreamTokenSet
from fastmcp.utilities.auth import decode_jwt_payload
from mcp.server.auth.provider import AuthorizationParams
from mcp.shared.auth import OAuthClientInformationFull

# Tolerate small clock differences between the identity provider and this host
# when checking that a token is already valid (iat/nbf). Expiry stays strict.
CLOCK_SKEW_SECONDS = 60


class IDTokenVerifier(JWTVerifier):
    """Require the OIDC identity and lifetime claims in addition to JWT checks."""

    async def verify_token(self, token: str) -> AccessToken | None:
        verified = await super().verify_token(token)
        if verified is None:
            return None
        claims = verified.claims
        now = time.time()
        for name in ("exp", "iat"):
            value = claims.get(name)
            if (
                not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(value)
            ):
                return None
        if claims["iat"] > now + CLOCK_SKEW_SECONDS:
            return None
        if "nbf" in claims:
            nbf = claims["nbf"]
            if (
                not isinstance(nbf, (int, float))
                or isinstance(nbf, bool)
                or nbf > now + CLOCK_SKEW_SECONDS
            ):
                return None
        if not isinstance(claims.get("sub"), str) or not claims["sub"]:
            return None
        # OIDC authorized-party claims, when present, must identify our client.
        if "azp" in claims and claims["azp"] != self.audience:
            return None
        return verified


class IDTokenOIDCProxy(OIDCProxy):
    """Keep the ID token instead of substituting the upstream access token.

    FastMCP still owns client-facing OAuth credentials, storage, and refresh.
    These hooks are exercised against both supported FastMCP lockfiles.
    """

    def __init__(self, *, issuer: str, **kwargs):
        self._expected_issuer = issuer
        super().__init__(
            config_url=f"{issuer.rstrip('/')}/.well-known/openid-configuration",
            strict=True,
            verify_id_token=True,
            forward_resource=False,
            **kwargs,
        )

    def get_oidc_configuration(self, config_url, strict, timeout_seconds):
        metadata = super().get_oidc_configuration(config_url, strict, timeout_seconds)
        if str(metadata.issuer) != self._expected_issuer:
            raise ValueError("OIDC discovery issuer does not match configured issuer")
        return metadata

    def get_token_verifier(
        self,
        *,
        algorithm=None,
        audience=None,
        required_scopes=None,
        timeout_seconds=None,
    ):
        return IDTokenVerifier(
            jwks_uri=str(self.oidc_config.jwks_uri),
            issuer=self._expected_issuer,
            audience=audience,
            algorithm=algorithm,
            required_scopes=required_scopes,
        )

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        # OIDC must still be requested when a client supplies a narrower scope
        # list than the server's advertised login defaults.
        scopes = list(
            dict.fromkeys([*self._default_scope_str.split(), *(params.scopes or [])])
        )
        return await super().authorize(
            client, params.model_copy(update={"scopes": scopes})
        )

    def _uses_alternate_verification(self) -> bool:
        # The normal proxy overwrites the verified ID token, scopes, and expiry
        # with access-token values. Dataiku needs the verified ID token itself.
        return False

    def _get_verification_token(
        self, upstream_token_set: UpstreamTokenSet
    ) -> str | None:
        token = super()._get_verification_token(upstream_token_set)
        if token is not None:
            # This unverified payload is used ONLY to schedule refresh sooner.
            # FastMCP's JWTVerifier must still authenticate the token before use.
            # Access-token expiry alone can outlive the ID token's expiry.
            try:
                expiry = decode_jwt_payload(token).get("exp")
                if isinstance(expiry, (int, float)) and not isinstance(expiry, bool):
                    upstream_token_set.expires_at = min(
                        upstream_token_set.expires_at, expiry
                    )
            except (ValueError, TypeError):
                return None
        return token

    async def _try_transparent_refresh(
        self, upstream_token_set: UpstreamTokenSet
    ) -> UpstreamTokenSet:
        # Providers MAY omit id_token on refresh. FastMCP then keeps the old one,
        # whose expiry would trigger another upstream refresh on every request.
        # End the session instead so the client signs in again.
        previous = upstream_token_set.raw_token_data.get("id_token")
        refreshed = await super()._try_transparent_refresh(upstream_token_set)
        current = refreshed.raw_token_data.get("id_token")
        if current is None or current == previous:
            try:
                expiry = decode_jwt_payload(current).get("exp") if current else None
            except (ValueError, TypeError):
                expiry = None
            if (
                not isinstance(expiry, (int, float))
                or isinstance(expiry, bool)
                or (expiry <= time.time() + self._token_expiry_threshold_seconds)
            ):
                await self._upstream_token_store.delete(key=refreshed.upstream_token_id)
                raise ValueError(
                    "Provider refresh returned no new ID token; sign in again."
                )
        return refreshed
