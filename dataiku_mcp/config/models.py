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

"""Shared configuration models."""

from dataclasses import dataclass, field
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)


InstanceType = Literal["design", "automation", "deployer", "govern", "agent-management"]


@dataclass(frozen=True)
class DSSInstance:
    name: str
    url: str
    no_check_certificate: bool
    source: str
    instance_type: InstanceType
    api_key: str | None = field(default=None, repr=False)
    api_ticket: str | None = field(default=None, repr=False)
    encrypted_rpc_cert_path: str | None = field(default=None, repr=False)
    description: str = ""
    delegated_audience: str = ""
    delegated_scope: str = ""


NonEmptyString = Annotated[str, StringConstraints(min_length=1)]


class _StrictConfigModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        hide_input_in_errors=True,
    )


class _DSSInstanceConfig(_StrictConfigModel):
    url: NonEmptyString
    no_check_certificate: bool = False
    description: str = ""
    instance_type: InstanceType


class StdioDSSInstanceConfig(_DSSInstanceConfig):
    api_key: NonEmptyString | None = Field(default=None, repr=False)
    api_ticket: NonEmptyString | None = Field(default=None, repr=False)

    @model_validator(mode="after")
    def validate_credentials(self) -> "StdioDSSInstanceConfig":
        if (self.api_key is None) == (self.api_ticket is None):
            raise ValueError("Exactly one of api_key or api_ticket must be provided")
        return self

    def to_instance(
        self,
        name: str,
        *,
        source: str = "config",
        encrypted_rpc_cert_path: str | None = None,
    ) -> DSSInstance:
        return DSSInstance(
            name=name,
            url=self.url,
            api_key=self.api_key,
            api_ticket=self.api_ticket,
            encrypted_rpc_cert_path=encrypted_rpc_cert_path,
            no_check_certificate=self.no_check_certificate,
            source=source,
            description=self.description,
            instance_type=self.instance_type,
        )


class StdioConfig(_StrictConfigModel):
    default_instance: str | None = None
    dss_instances: dict[NonEmptyString, StdioDSSInstanceConfig] = Field(
        default_factory=dict
    )

    @model_validator(mode="after")
    def validate_default_instance(self) -> "StdioConfig":
        if self.default_instance == "":
            self.default_instance = None
        if (
            self.default_instance is not None
            and self.default_instance not in self.dss_instances
        ):
            raise ValueError(
                f"Default instance '{self.default_instance}' was not found in "
                f"dss_instances. Available: {list(self.dss_instances)}"
            )
        return self


class HTTPServerConfig(_StrictConfigModel):
    host: NonEmptyString
    port: int
    path: NonEmptyString
    public_url: str = ""


class GenericOIDCInteractiveLoginConfig(_StrictConfigModel):
    client_id: NonEmptyString
    client_secret: NonEmptyString = Field(repr=False)


class GenericOIDCDelegationConfig(_StrictConfigModel):
    token_endpoint: NonEmptyString
    client_id: NonEmptyString
    client_secret: NonEmptyString = Field(repr=False)


class GenericOIDCAuthConfig(_StrictConfigModel):
    provider: Literal["generic_oidc"]
    issuer: NonEmptyString
    jwks_uri: NonEmptyString
    required_audience: NonEmptyString
    required_scope: NonEmptyString
    interactive_login: GenericOIDCInteractiveLoginConfig | None = None
    delegation: GenericOIDCDelegationConfig


class EntraAuthConfig(_StrictConfigModel):
    provider: Literal["entra"]
    tenant_id: NonEmptyString
    client_id: NonEmptyString
    client_secret: NonEmptyString = Field(repr=False)
    required_scope: NonEmptyString
    interactive_login: bool = False

    @property
    def issuer(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}/v2.0"

    @property
    def jwks_uri(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}/discovery/v2.0/keys"

    @property
    def required_audience(self) -> str:
        return self.client_id

    @property
    def token_endpoint(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/token"


class GatewayAuthConfig(_StrictConfigModel):
    provider: Literal["gateway"]
    gateway_token: Annotated[
        str,
        StringConstraints(
            min_length=32, max_length=512, pattern=r"^[A-Za-z0-9._~+/-]+=*$"
        ),
    ] = Field(repr=False)
    credential_header: Annotated[
        str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9-]{0,79}$")
    ] = "X-MCP-API-Key"
    identity_header: Annotated[
        str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9-]{0,79}$")
    ] = "X-MCP-Connection"

    @model_validator(mode="after")
    def validate_headers(self) -> "GatewayAuthConfig":
        names = [self.credential_header.lower(), self.identity_header.lower()]
        reserved = {
            "authorization",
            "proxy-authorization",
            "cookie",
            "set-cookie",
            "host",
            "connection",
            "content-length",
            "content-type",
            "transfer-encoding",
            "te",
            "trailer",
            "upgrade",
            "forwarded",
            "origin",
            "referer",
            "x-real-ip",
            "x-dataiku-instance",
        }
        if len(set(names)) != len(names) or any(
            name in reserved or name.startswith("x-forwarded-") for name in names
        ):
            raise ValueError(
                "Gateway credential and identity headers must be distinct and must not override transport or routing headers"
            )
        return self


HTTPAuthConfig = Annotated[
    EntraAuthConfig | GenericOIDCAuthConfig | GatewayAuthConfig,
    Field(discriminator="provider"),
]


class HTTPDSSInstanceConfig(_DSSInstanceConfig):
    delegated_scope: NonEmptyString
    delegated_audience: NonEmptyString | None = None

    def to_instance(self, name: str) -> DSSInstance:
        return DSSInstance(
            name=name,
            url=self.url,
            no_check_certificate=self.no_check_certificate,
            source="http",
            description=self.description,
            delegated_audience=self.delegated_audience or "",
            delegated_scope=self.delegated_scope,
            instance_type=self.instance_type,
        )


class DirectDSSInstanceConfig(_DSSInstanceConfig):
    def to_instance(self, name: str) -> DSSInstance:
        return DSSInstance(
            name=name,
            url=self.url,
            no_check_certificate=self.no_check_certificate,
            source="http",
            description=self.description,
            instance_type=self.instance_type,
        )


class HTTPConfig(_StrictConfigModel):
    server: HTTPServerConfig
    auth: HTTPAuthConfig
    dss_instances: dict[
        NonEmptyString, HTTPDSSInstanceConfig | DirectDSSInstanceConfig
    ] = Field(min_length=1)
    user_selections: dict[
        NonEmptyString,
        dict[NonEmptyString, NonEmptyString],
    ] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_provider_configuration(self) -> "HTTPConfig":
        if self.auth.provider == "gateway":
            if any(
                not isinstance(instance, DirectDSSInstanceConfig)
                for instance in self.dss_instances.values()
            ):
                raise ValueError(
                    "Gateway instances must not declare delegated token settings"
                )
            return self
        if any(
            not isinstance(instance, HTTPDSSInstanceConfig)
            for instance in self.dss_instances.values()
        ):
            raise ValueError("delegated_scope is required for OAuth DSS instances")
        interactive_login_enabled = (
            self.auth.interactive_login
            if self.auth.provider == "entra"
            else self.auth.interactive_login is not None
        )
        if interactive_login_enabled and not self.server.public_url:
            raise ValueError(
                "server.public_url is required when auth.interactive_login is enabled"
            )

        if self.auth.provider == "entra":
            invalid_instances = [
                name
                for name, instance in self.dss_instances.items()
                if "delegated_audience" in instance.model_fields_set
            ]
            if invalid_instances:
                raise ValueError(
                    "delegated_audience must be omitted for Entra DSS instances: "
                    f"{sorted(invalid_instances)}"
                )
        else:
            missing_instances = [
                name
                for name, instance in self.dss_instances.items()
                if instance.delegated_audience is None
            ]
            if missing_instances:
                raise ValueError(
                    "delegated_audience is required for generic OIDC DSS instances: "
                    f"{sorted(missing_instances)}"
                )
        return self
