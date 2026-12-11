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


class OIDCInteractiveLoginConfig(_StrictConfigModel):
    client_id: NonEmptyString
    client_secret: NonEmptyString = Field(repr=False)


class HTTPAuthConfig(_StrictConfigModel):
    issuer: NonEmptyString
    jwks_uri: NonEmptyString
    required_audience: NonEmptyString
    scopes: list[NonEmptyString] = Field(default_factory=lambda: ["openid", "email"])
    interactive_login: OIDCInteractiveLoginConfig | None = None


class HTTPDSSInstanceConfig(_DSSInstanceConfig):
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
    dss_instances: dict[NonEmptyString, HTTPDSSInstanceConfig] = Field(min_length=1)
    user_selections: dict[
        NonEmptyString,
        dict[NonEmptyString, NonEmptyString],
    ] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_provider_configuration(self) -> "HTTPConfig":
        interactive_login_enabled = self.auth.interactive_login is not None
        if interactive_login_enabled and not self.server.public_url:
            raise ValueError(
                "server.public_url is required when auth.interactive_login is enabled"
            )

        if interactive_login_enabled:
            if self.auth.required_audience != self.auth.interactive_login.client_id:
                raise ValueError(
                    "required_audience must match the interactive client_id"
                )
        if interactive_login_enabled and "openid" not in self.auth.scopes:
            raise ValueError("auth.scopes must include openid for interactive login")
        return self
