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


from dataclasses import replace
from types import SimpleNamespace

import pytest

from dataiku_mcp import setup_server
from dataiku_mcp.utils import dataiku_clients
from dataiku_mcp.config import request
from tests.test_instance_policy import _instance

SECRET = "do-not-return-this-secret"


@pytest.mark.parametrize("field", ["api_key", "api_ticket"])
@pytest.mark.parametrize("verification", [True, False, "/private/certificate.pem"])
def test_govern_client_preserves_pinned_auth_and_certificate(
    monkeypatch, field, verification
):
    instance = replace(
        _instance("govern"),
        api_key=SECRET if field == "api_key" else None,
        api_ticket=SECRET if field == "api_ticket" else None,
        no_check_certificate=verification is False,
        encrypted_rpc_cert_path=verification if isinstance(verification, str) else None,
    )
    monkeypatch.setattr(request, "get_pinned_instance", lambda: instance)
    monkeypatch.setattr(request, "is_http_request", lambda: False)
    captured = {}
    fake = SimpleNamespace(_session=SimpleNamespace(verify=None))

    def create(url, **kwargs):
        captured.update(url=url, **kwargs)
        return fake

    monkeypatch.setattr(dataiku_clients.dataikuapi, "GovernClient", create)
    assert dataiku_clients.get_govern_client() is fake
    assert fake._session.verify == verification
    assert captured["api_key" if field == "api_key" else "internal_ticket"] == SECRET
    assert captured["extra_headers"]["X-DKU-Client-Application"] == "dataiku-headless"


def test_govern_client_rejects_http(monkeypatch):
    monkeypatch.setattr(request, "get_pinned_instance", lambda: _instance("govern"))
    monkeypatch.setattr(request, "is_http_request", lambda: True)
    with pytest.raises(ValueError, match="stdio"):
        dataiku_clients.get_govern_client()


def test_govern_client_rejects_wrong_profile(monkeypatch):
    monkeypatch.setattr(request, "get_pinned_instance", lambda: _instance("design"))
    with pytest.raises(ValueError, match="govern"):
        dataiku_clients.get_govern_client()


def test_govern_setup_tests_the_govern_client(monkeypatch):
    captured = []

    def create(url, **kwargs):
        captured.append("govern")
        return SimpleNamespace(
            _session=SimpleNamespace(request=lambda *a, **k: None, close=lambda: None),
            get_auth_info=lambda: {},
            get_instance_info=lambda: SimpleNamespace(raw={"nodeType": "GOVERN"}),
        )

    monkeypatch.setattr(setup_server.dataikuapi, "GovernClient", create)
    monkeypatch.setattr(
        setup_server.dataikuapi,
        "DSSClient",
        lambda *a, **k: pytest.fail("Wrong client"),
    )
    setup_server._test_connection(
        {
            "url": "https://govern.example",
            "api_key": "placeholder",
            "api_ticket": None,
            "no_check_certificate": False,
            "instance_type": "govern",
        }
    )
    assert captured == ["govern"]


@pytest.mark.parametrize("node_type", ["DESIGN", None])
def test_setup_rejects_non_govern_identity(monkeypatch, node_type):
    client = SimpleNamespace(
        _session=SimpleNamespace(request=lambda *args: None, close=lambda: None),
        get_auth_info=lambda: {},
        get_instance_info=lambda: SimpleNamespace(raw={"nodeType": node_type}),
    )
    monkeypatch.setattr(
        setup_server.dataikuapi, "GovernClient", lambda *args, **kwargs: client
    )
    with pytest.raises(ValueError, match="did not report a GOVERN node"):
        setup_server._test_connection(
            {
                "url": "https://example.com",
                "api_key": "placeholder",
                "api_ticket": None,
                "instance_type": "govern",
                "no_check_certificate": False,
            }
        )


def test_govern_setup_and_status_hide_credential_diagnostics(monkeypatch):
    import asyncio
    import json
    from requests.exceptions import InvalidHeader
    from dataiku_mcp.tools import instances

    def fail():
        raise InvalidHeader(SECRET)

    client = SimpleNamespace(
        _session=SimpleNamespace(request=lambda *args: None, close=lambda: None),
        get_auth_info=fail,
        get_instance_info=fail,
    )
    monkeypatch.setattr(
        setup_server.dataikuapi, "GovernClient", lambda *args, **kwargs: client
    )
    with pytest.raises(ValueError) as error:
        setup_server._test_connection(
            {
                "url": "https://example.com",
                "api_key": "placeholder",
                "api_ticket": None,
                "instance_type": "govern",
                "no_check_certificate": False,
            }
        )
    assert SECRET not in str(error.value)
    monkeypatch.setattr(request, "get_pinned_instance", lambda: _instance("govern"))
    monkeypatch.setattr(instances, "get_govern_client", lambda: client)
    status = json.loads(asyncio.run(instances.get_current_instance(None)))
    assert status["connection_status"] == "failed"
    assert SECRET not in status["error"]
