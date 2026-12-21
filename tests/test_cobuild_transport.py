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

"""Exercise real SDK response loss against a local HTTP fixture, without DSS."""

import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from dataiku_mcp import auth, executors
from dataiku_mcp.config import request
from dataiku_mcp.config.models import DSSInstance
from dataiku_mcp.tools import cobuild


class Context:
    async def info(self, _message):
        pass


@pytest.mark.parametrize(
    "mode", ["no_headers", "partial_body", "invalid_json", 408, 502, 503, 504]
)
def test_accepted_post_response_loss_releases_worker_without_replaying(
    monkeypatch, mode
):
    accepted = threading.Event()
    release = threading.Event()
    message_paths = []

    class Handler(BaseHTTPRequestHandler):
        def reply(self, value, status=200):
            body = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path.endswith("/conversations"):
                project = self.path.split("/")[4]
                self.reply({"conversationId": f"fixture-{project}"})
                return
            assert self.path.endswith("/messages")
            message_paths.append(self.path)
            if "/projects/OTHER/" in self.path:
                self.reply(
                    {"type": "assistant_message", "message": "Other work complete"}
                )
                return

            accepted.set()
            if isinstance(mode, int):
                self.reply({"message": "sensitive gateway details"}, mode)
            elif mode == "invalid_json":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"sensitive invalid response")
            else:
                if mode == "partial_body":
                    self.send_response(200)
                    self.send_header("Content-Length", "1000")
                    self.end_headers()
                    self.wfile.write(b'{"type":')
                    self.wfile.flush()
                # Only cleanup releases this accepted request, after the client timed out.
                release.wait(timeout=5)
                self.close_connection = True

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(
        target=lambda: server.serve_forever(poll_interval=0.01), daemon=True
    )
    thread.start()
    instance = DSSInstance(
        name="fixture",
        url=f"http://127.0.0.1:{server.server_port}",
        api_key="fixture-key",
        no_check_certificate=False,
        source="config",
        instance_type="design",
    )
    monkeypatch.setattr(request, "get_pinned_instance", lambda: instance)
    monkeypatch.setattr(request, "is_http_request", lambda: False)
    monkeypatch.setenv("DKU_COBUILD_READ_TIMEOUT_SECONDS", "0.2")
    monkeypatch.setattr(cobuild, "_conversations", {})
    original_client = auth.get_dss_client
    clients = []

    def local_client(application="dataiku-headless"):
        client = original_client(application)
        client._session.trust_env = False
        clients.append(client)
        return client

    monkeypatch.setattr(auth, "get_dss_client", local_client)
    monkeypatch.setattr(cobuild, "get_dss_client", local_client)

    async def scenario():
        created = json.loads(
            await cobuild.start_cobuild_conversation("PROJECT", Context())
        )
        conversation_id = created["conversation_id"]
        result = json.loads(
            await asyncio.wait_for(
                cobuild.send_cobuild_message(
                    conversation_id,
                    "PROJECT",
                    "Create fixture",
                    Context(),
                    allow_edit_project=True,
                ),
                timeout=3,
            )
        )
        assert accepted.is_set()
        assert result["status"] == "outcome_unknown"
        assert result["conversation_id"] == conversation_id
        assert result["project_key"] == "PROJECT"
        assert "sensitive" not in json.dumps(result)
        assert "fixture-key" not in json.dumps(result)
        if isinstance(mode, int):
            assert result["error_type"] == "HTTPError"

        assert (
            json.loads(
                await cobuild.get_cobuild_turn_status(
                    conversation_id, "PROJECT", result["turn_id"], Context()
                )
            )
            == result
        )
        with pytest.raises(ValueError, match="unknown outcome"):
            await cobuild.send_cobuild_message(
                conversation_id,
                "PROJECT",
                "Do not replay",
                Context(),
                allow_edit_project=True,
            )

        # Independent work can use the one worker while the first server request
        # remains unreleased: a cancelled asyncio waiter alone cannot ensure this.
        other = json.loads(await cobuild.start_cobuild_conversation("OTHER", Context()))
        completed = json.loads(
            await asyncio.wait_for(
                cobuild.send_cobuild_message(
                    other["conversation_id"], "OTHER", "Independent fixture", Context()
                ),
                timeout=3,
            )
        )
        assert completed["status"] == "completed"
        assert len([p for p in message_paths if "/projects/PROJECT/" in p]) == 1

    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            monkeypatch.setattr(executors, "_cobuild_executor", executor)
            try:
                asyncio.run(scenario())
            finally:
                release.set()
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        for client in clients:
            client._session.close()
