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

"""Exercise application TLS activation in fresh processes, without patching pytest."""

import os
import subprocess
import sys
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _run(code, *args, env=None):
    result = subprocess.run(
        [sys.executable, "-c", code, *map(str, args)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("transport", ["stdio", "http"])
def test_launcher_activates_system_trust_before_server_import(transport):
    _run(
        """
import runpy
import ssl
import sys
import types
import truststore

assert ssl.SSLContext is not truststore.SSLContext
calls = []

class Server(types.ModuleType):
    def __getattr__(self, name):
        assert ssl.SSLContext is truststore.SSLContext
        if name not in ("run_http_server", "run_stdio_server"):
            raise AttributeError(name)
        return lambda path: calls.append((name, path))

sys.modules["dataiku_mcp"] = Server("dataiku_mcp")
transport = sys.argv[1]
sys.argv = ["runtime/run_mcp.py", "--transport", transport]
runpy.run_path("runtime/run_mcp.py", run_name="__main__")
assert calls == [("run_" + transport + "_server", None)]
""",
        transport,
    )


def test_package_import_does_not_patch_ssl():
    _run(
        """
import ssl
original_context = ssl.SSLContext
import dataiku_mcp
assert ssl.SSLContext is original_context
"""
    )


@pytest.mark.parametrize("entry", ["setup", "client", "govern", "agent_management"])
@pytest.mark.parametrize(
    "localhost_certificate, mode",
    [
        (1, "trusted"),
        (1, "system_trusted"),
        (1, "untrusted"),
        (1, "wrong_hostname"),
        (1, "disabled"),
        (3650, "long_lived_disabled"),
    ],
    indirect=["localhost_certificate"],
)
def test_injected_trust_preserves_https_verification(
    localhost_certificate, entry, mode
):
    if mode == "system_trusted" and sys.platform != "linux":
        pytest.skip("Isolated system CA file uses the Linux/OpenSSL backend")
    _, cert_path, key_path = localhost_certificate

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(cert_path), str(key_path))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    env = {
        key: value
        for key, value in os.environ.items()
        if key.lower()
        not in {
            "http_proxy",
            "https_proxy",
            "all_proxy",
            "requests_ca_bundle",
            "curl_ca_bundle",
            "ssl_cert_file",
            "ssl_cert_dir",
        }
    }
    if mode in ("trusted", "wrong_hostname"):
        env["REQUESTS_CA_BUNDLE"] = str(cert_path)
    if mode == "system_trusted":
        env["SSL_CERT_FILE"] = str(cert_path)
    hostname = "127.0.0.1" if mode == "wrong_hostname" else "localhost"
    try:
        _run(
            """
import sys
import ssl
import truststore
truststore.inject_into_ssl()

import requests
from dataiku_mcp import auth, setup_server
from dataiku_mcp.config import request
from dataiku_mcp.config.models import DSSInstance

url, entry, mode = sys.argv[1:]
disabled = mode in ("disabled", "long_lived_disabled")
# Model native policy failures on all platforms. The macOS ten-year case
# exercises the real verifier instead, without requiring it to keep failing
# if a future OS or truststore version fixes the underlying bug.
if mode == "disabled" or (disabled and sys.platform != "darwin"):
    import truststore._api as truststore_api
    def reject(*args, **kwargs):
        raise ssl.SSLCertVerificationError("certificate is not standards compliant")
    truststore_api._verify_peercerts = reject

instance = DSSInstance(
    name="test", url=url, api_key="test-key", source="config",
    instance_type={"govern": "govern", "agent_management": "agent-management"}.get(entry, "design"),
    no_check_certificate=disabled,
)
request.get_pinned_instance = lambda: instance
request.is_http_request = lambda: False
get_client = {
    "govern": auth.get_govern_client,
    "agent_management": auth.get_agent_management_client,
}.get(entry, auth.get_dss_client)
try:
    if entry == "setup":
        setup_server._test_connection({
            "url": url, "api_key": "test-key", "api_ticket": None,
            "instance_type": "design",
            "no_check_certificate": disabled,
        })
    else:
        with get_client()._session as session:
            session.get(url, timeout=3).raise_for_status()
except (requests.exceptions.SSLError, ValueError) as exc:
    assert mode in ("untrusted", "wrong_hostname"), repr(exc)
else:
    assert mode in ("trusted", "system_trusted") or disabled, "Invalid certificate was accepted"

assert ssl.SSLContext is truststore.SSLContext
if disabled:
    # Opting out must not affect other sessions or a verified request made
    # through the same adapter, even after a successful unverified connection.
    for session in (get_client()._session, requests.Session()):
        with session:
            if session.verify is False:
                session.get(url, timeout=3).raise_for_status()
            try:
                session.get(url, verify=True, timeout=3)
            except requests.exceptions.SSLError:
                pass
            else:
                raise AssertionError("Verification leaked from the opted-out connection")
""",
            f"https://{hostname}:{server.server_port}",
            entry,
            mode,
            env=env,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_unverified_tls_in_tls_and_proxy_pool(localhost_certificate):
    _, cert_path, key_path = localhost_certificate
    _run(
        """
import ssl
import sys

server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
server_context.load_cert_chain(sys.argv[1], sys.argv[2])
import truststore
truststore.inject_into_ssl()
import truststore._api as truststore_api

def reject(*args, **kwargs):
    raise AssertionError("Native policy checks ran for unverified TLS")
truststore_api._verify_peercerts = reject

import requests
from dataiku_mcp.utils.tls import disable_certificate_verification

with requests.Session() as session:
    disable_certificate_verification(session)
    adapter = session.get_adapter("https://localhost")
    prepared = requests.Request("GET", "https://localhost").prepare()
    pool = adapter.get_connection_with_tls_context(
        prepared, verify=False, proxies={"https": "http://localhost:8080"},
    )
    context = pool.conn_kw["ssl_context"]
    assert "proxy_ssl_context" not in pool.conn_kw

    # urllib3 uses wrap_bio for TLS inside an HTTPS proxy tunnel.
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    server_incoming, server_outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    client = context.wrap_bio(incoming, outgoing, server_hostname="localhost")
    server = server_context.wrap_bio(server_incoming, server_outgoing, server_side=True)
    completed = set()
    for _ in range(10):
        for peer in (client, server):
            try:
                peer.do_handshake()
                completed.add(peer)
            except ssl.SSLWantReadError:
                pass
        server_incoming.write(outgoing.read())
        incoming.write(server_outgoing.read())
        if len(completed) == 2:
            break
    assert len(completed) == 2
    assert client.version().startswith("TLS")
    context.verify_mode = ssl.CERT_REQUIRED
    for wrap in (context.wrap_socket, context.wrap_bio):
        try:
            wrap(None, None)
        except ValueError:
            pass
        else:
            raise AssertionError("Unverified context accepted a verified connection")
""",
        cert_path,
        key_path,
    )


def test_truststore_private_internals_still_exist():
    """Fail loudly if truststore renames internals the TLS opt-out relies on."""
    import truststore
    import truststore._api as truststore_api

    from dataiku_mcp.utils.tls import _UnverifiedSSLContext

    assert callable(truststore_api._verify_peercerts)
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    assert isinstance(context._ctx, ssl.SSLContext)
    assert not isinstance(context._ctx, truststore.SSLContext)
    # truststore hooks verification into SSLObject; the workaround must undo it.
    assert context._ctx.sslobject_class is not ssl.SSLObject
    assert hasattr(context._ctx, "sslsocket_class")

    unverified = _UnverifiedSSLContext(ssl.PROTOCOL_TLS_CLIENT)
    assert unverified._ctx.sslsocket_class is ssl.SSLSocket
    assert unverified._ctx.sslobject_class is ssl.SSLObject
    assert unverified.verify_mode == ssl.CERT_NONE
    assert unverified._ctx.verify_mode == ssl.CERT_NONE
    assert not unverified.check_hostname
