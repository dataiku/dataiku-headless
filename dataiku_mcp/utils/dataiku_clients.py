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

"""Dataiku SDK clients using request-pinned instances and credentials."""

import dataikuapi

from ..config import request


def get_dss_client(
    client_application: str = "dataiku-headless",
) -> dataikuapi.DSSClient:
    """Get a Dataiku API client for the currently active instance."""
    current_instance = request.get_pinned_instance()
    extra_headers = {"X-DKU-Client-Application": client_application}

    if request.is_http_request():
        client = dataikuapi.DSSClient(
            current_instance.url,
            jwt_bearer_token=request.get_http_dss_token(),
            extra_headers=extra_headers,
        )
    elif current_instance.api_ticket is not None:
        client = dataikuapi.DSSClient(
            current_instance.url,
            internal_ticket=current_instance.api_ticket,
            extra_headers=extra_headers,
        )
    else:
        client = dataikuapi.DSSClient(
            current_instance.url,
            api_key=current_instance.api_key,
            extra_headers=extra_headers,
        )
    client._session.verify = (
        False
        if current_instance.no_check_certificate
        else current_instance.encrypted_rpc_cert_path or True
    )
    return client


def get_agent_management_client() -> dataikuapi.AgentManagementClient:
    """Reuse the pinned DSS transport for Agent Management."""
    if request.get_pinned_instance().instance_type != "agent-management":
        raise ValueError("Select an agent-management profile")
    return get_dss_client().get_agent_management_client()


def get_govern_client() -> dataikuapi.GovernClient:
    """Construct a Govern client with the pinned profile’s request credentials."""
    instance = request.get_pinned_instance()
    if instance.instance_type != "govern":
        raise ValueError(
            "Select an instance of type govern before using Govern operations."
        )
    if request.is_http_request():
        raise ValueError(
            "Govern operations require stdio; HTTP authentication is unsupported."
        )
    client = dataikuapi.GovernClient(
        instance.url,
        api_key=instance.api_key,
        internal_ticket=instance.api_ticket,
        extra_headers={"X-DKU-Client-Application": "dataiku-headless"},
    )
    client._session.verify = (
        False
        if instance.no_check_certificate
        else instance.encrypted_rpc_cert_path or True
    )
    return client
