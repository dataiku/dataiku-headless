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

"""Permission probes preserve request context and run off the event loop."""

import asyncio
import threading
from types import SimpleNamespace

import pytest
from dataikuapi.utils import DataikuException

from dataiku_mcp.config import request, stdio
from dataiku_mcp.utils import permissions


@pytest.mark.parametrize("failure", [None, "denied", "unavailable"])
def test_admin_probe_uses_worker_and_pinned_instance(monkeypatch, failure):
    main_thread = threading.get_ident()
    instance = object()
    calls = []
    monkeypatch.setattr(stdio, "get_current_instance", lambda: instance)

    def settings():
        assert threading.get_ident() != main_thread
        calls.append("settings")
        if failure == "denied":
            raise DataikuException("Forbidden")
        if failure == "unavailable":
            raise ConnectionError("unavailable")
        return {}

    def client():
        assert threading.get_ident() != main_thread
        assert request.get_pinned_instance() is instance
        calls.append("client")
        return SimpleNamespace(get_general_settings=settings)

    monkeypatch.setattr(permissions, "get_dss_client", client)
    pinned = request.pin_current_instance()
    try:
        if failure == "denied":
            with pytest.raises(
                PermissionError, match="administrator access could not be verified"
            ):
                asyncio.run(permissions.require_admin())
        elif failure == "unavailable":
            with pytest.raises(ConnectionError, match="unavailable"):
                asyncio.run(permissions.require_admin())
        else:
            assert asyncio.run(permissions.require_admin()) is None
        assert request.get_pinned_instance() is instance
        assert calls == ["client", "settings"]
    finally:
        request.reset_pinned_instance(pinned)
