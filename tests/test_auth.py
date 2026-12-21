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

import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
import requests

from dataiku_mcp import auth
from dataiku_mcp.config import request, stdio
from dataiku_mcp.config.models import DSSInstance


@pytest.mark.parametrize("client_application", [None, "dataiku-migrate"])
@pytest.mark.parametrize("no_check_certificate", [False, True])
@pytest.mark.parametrize("credential", ["api_key", "api_ticket", "http"])
@pytest.mark.parametrize("factory", [auth.get_dss_client, auth.get_cobuild_client])
def test_client_uses_selected_authentication(
    monkeypatch, credential, no_check_certificate, client_application, factory
):
    instance = DSSInstance(
        name="dev",
        url="https://dev.example.com",
        api_key="api-key" if credential == "api_key" else None,
        api_ticket="api-ticket" if credential == "api_ticket" else None,
        no_check_certificate=no_check_certificate,
        source="http" if credential == "http" else "environment",
        instance_type="design",
    )
    monkeypatch.setattr(request, "get_pinned_instance", lambda: instance)
    monkeypatch.setattr(request, "is_http_request", lambda: credential == "http")

    def delegated_token():
        assert credential == "http"
        return "delegated-token"

    monkeypatch.setattr(request, "get_http_dss_token", delegated_token)
    captured = {}
    client = SimpleNamespace(_session=requests.Session())

    def create_client(url, **kwargs):
        captured.update(url=url, **kwargs)
        return client

    monkeypatch.setattr(auth.dataikuapi, "DSSClient", create_client)

    arguments = (
        {} if client_application is None else {"client_application": client_application}
    )
    assert factory(**arguments) is client
    expected = {
        "api_key": {"api_key": "api-key"},
        "api_ticket": {"internal_ticket": "api-ticket"},
        "http": {"jwt_bearer_token": "delegated-token"},
    }
    assert captured == {
        "url": instance.url,
        "extra_headers": {
            "X-DKU-Client-Application": client_application or "dataiku-headless"
        },
        **expected[credential],
    }
    assert client._session.verify is not no_check_certificate


@pytest.mark.parametrize("client_application", [None, "dataiku-migrate"])
@pytest.mark.parametrize("credential", ["api_key", "api_ticket", "http"])
def test_client_application_is_sent_in_request_headers(
    monkeypatch, credential, client_application
):
    instance = DSSInstance(
        name="dev",
        url="https://dev.example.com",
        api_key="api-key" if credential == "api_key" else None,
        api_ticket="api-ticket" if credential == "api_ticket" else None,
        no_check_certificate=False,
        source="http" if credential == "http" else "environment",
        instance_type="design",
    )
    monkeypatch.setattr(request, "get_pinned_instance", lambda: instance)
    monkeypatch.setattr(request, "is_http_request", lambda: credential == "http")
    monkeypatch.setattr(request, "get_http_dss_token", lambda: "delegated-token")
    arguments = (
        {} if client_application is None else {"client_application": client_application}
    )
    client = auth.get_dss_client(**arguments)
    with client._session:
        prepared = client._session.prepare_request(
            requests.Request("GET", instance.url)
        )
    assert prepared.headers["X-DKU-Client-Application"] == (
        client_application or "dataiku-headless"
    )


def test_client_ticket_uses_sdk_ticket_header(monkeypatch):
    instance = DSSInstance(
        name="studio",
        url="https://studio.example.com",
        no_check_certificate=False,
        source="environment",
        api_ticket="studio-ticket",
        instance_type="design",
    )
    monkeypatch.setattr(request, "get_pinned_instance", lambda: instance)
    monkeypatch.setattr(request, "is_http_request", lambda: False)

    # SDK construction is local: no HTTP request is made.
    client = auth.get_dss_client()

    assert client.api_key is None
    assert client._session.auth is None
    assert client._session.headers["X-DKU-APITicket"] == "studio-ticket"


@pytest.mark.parametrize("disabled", [False, True])
@pytest.mark.parametrize("factory", [auth.get_dss_client, auth.get_cobuild_client])
def test_client_reuses_certificate_path(
    monkeypatch, localhost_certificate, disabled, factory
):
    pem, _, _ = localhost_certificate
    path = stdio._write_encrypted_rpc_certificate(pem)
    instance = DSSInstance(
        name="studio",
        url="https://localhost",
        source="environment",
        api_ticket="ticket",
        no_check_certificate=disabled,
        encrypted_rpc_cert_path=path,
        instance_type="design",
    )
    monkeypatch.setattr(request, "get_pinned_instance", lambda: instance)
    monkeypatch.setattr(request, "is_http_request", lambda: False)
    for _ in range(2):
        client = factory()
        assert client._session.verify == (False if disabled else path)
        client._session.close()


@pytest.mark.parametrize("mode", ["trusted", "untrusted", "wrong_hostname"])
def test_client_verifies_local_https(monkeypatch, localhost_certificate, mode):
    pem, cert_path, key_path = localhost_certificate

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            assert self.headers["X-DKU-APITicket"] == "test-ticket"
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"verified")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(cert_path), str(key_path))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        hostname = "127.0.0.1" if mode == "wrong_hostname" else "localhost"
        instance = DSSInstance(
            name="studio",
            url=f"https://{hostname}:{server.server_port}",
            source="code-studio-environment",
            instance_type="design",
            no_check_certificate=False,
            api_ticket="test-ticket",
            encrypted_rpc_cert_path=(
                None
                if mode == "untrusted"
                else stdio._write_encrypted_rpc_certificate(pem)
            ),
        )
        monkeypatch.setattr(request, "get_pinned_instance", lambda: instance)
        monkeypatch.setattr(request, "is_http_request", lambda: False)
        client = auth.get_dss_client()
        # Keep the test independent of workstation proxies and CA overrides.
        client._session.trust_env = False
        with client._session:
            if mode == "trusted":
                response = client._session.get(instance.url, timeout=3)
                assert response.status_code == 200
                assert response.content == b"verified"
            else:
                with pytest.raises(requests.exceptions.SSLError):
                    client._session.get(instance.url, timeout=3)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


@pytest.mark.parametrize("setting,expected", [(None, 480), ("0.25", 0.25)])
def test_cobuild_client_bounds_only_its_own_session(monkeypatch, setting, expected):
    variable = "DKU_COBUILD_READ_TIMEOUT_SECONDS"
    if setting is None:
        monkeypatch.delenv(variable, raising=False)
    else:
        monkeypatch.setenv(variable, setting)
    calls = []
    applications = []

    def get_client(application):
        applications.append(application)

        def request(*args, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(status_code=200)

        return SimpleNamespace(_session=SimpleNamespace(request=request))

    monkeypatch.setattr(auth, "get_dss_client", get_client)
    ordinary = auth.get_dss_client("dataiku-headless")
    bounded = auth.get_cobuild_client("dataiku-migrate")
    ordinary._session.request("GET", "https://example.com")
    bounded._session.request("POST", "https://example.com", timeout=None)
    assert calls == [{}, {"timeout": (10, expected)}]
    assert applications == ["dataiku-headless", "dataiku-migrate"]


@pytest.mark.parametrize("setting", ["", "0", "-1", "nan", "inf", "1e999", "secret"])
def test_invalid_cobuild_timeout_fails_before_client_construction(monkeypatch, setting):
    variable = "DKU_COBUILD_READ_TIMEOUT_SECONDS"
    monkeypatch.setenv(variable, setting)

    def unexpected_client(*args):
        pytest.fail("invalid transport configuration must fail before making a client")

    monkeypatch.setattr(auth, "get_dss_client", unexpected_client)
    with pytest.raises(ValueError, match=variable) as error:
        auth.get_cobuild_client()
    assert str(error.value) == f"{variable} must be a finite positive number"
