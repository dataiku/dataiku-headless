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

"""HTTP instance selection is a preference, not an authorization allow-list."""

import json
from pathlib import Path

import pytest

from dataiku_mcp.config import http, request
from dataiku_mcp.config.models import (
    DSSInstance,
    HTTPAuthConfig,
    OIDCInteractiveLoginConfig,
    HTTPConfig,
    HTTPDSSInstanceConfig,
    HTTPServerConfig,
)


@pytest.fixture(autouse=True)
def isolated_http_state(monkeypatch):
    monkeypatch.setattr(http, "_config", None)
    monkeypatch.setattr(http, "_user_selections", None)


@pytest.fixture
def http_config(monkeypatch, tmp_path):
    path = tmp_path / "http-config.json"
    path.write_text(
        json.dumps(
            {
                "server": {
                    "host": "127.0.0.1",
                    "port": 8000,
                    "path": "/mcp",
                    "public_url": "https://mcp.example",
                },
                "auth": {
                    "issuer": "https://idp.example",
                    "jwks_uri": "https://idp.example/jwks",
                    "required_audience": "dataiku-mcp",
                    "interactive_login": {
                        "client_id": "dataiku-mcp",
                        "client_secret": "interactive-secret",
                    },
                },
                "dss_instances": {
                    "sandbox": {
                        "instance_type": "design",
                        "url": "https://sandbox.example",
                    },
                    "prod": {
                        "instance_type": "automation",
                        "url": "https://prod.example",
                    },
                },
                "user_selections": {},
            }
        )
    )
    http.set_settings_path(path)
    yield path
    http.set_settings_path(None)


def test_http_config_uses_canonical_default(monkeypatch):
    default_path = Path.home() / ".dataiku" / "http-config.json"
    monkeypatch.setattr(http, "_settings_path", None)

    assert http.DEFAULT_SETTINGS_PATH == default_path
    assert http.get_settings_path() == default_path


def test_http_getters_require_initialization():
    with pytest.raises(RuntimeError, match="has not been initialized"):
        http.get_server_settings()


def test_setting_http_path_invalidates_cached_state(http_config):
    http.initialize_config()

    http.set_settings_path(http_config)

    with pytest.raises(RuntimeError, match="has not been initialized"):
        http.get_server_settings()


def test_http_config_requires_existing_settings_file(tmp_path, monkeypatch):
    path = tmp_path / "missing.json"
    monkeypatch.setattr(http, "_settings_path", path)

    with pytest.raises(
        ValueError,
        match="HTTP instance configuration was not found",
    ):
        http.initialize_config()


def test_http_config_rejects_non_object(tmp_path, monkeypatch):
    path = tmp_path / "http-config.json"
    path.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(http, "_settings_path", path)

    with pytest.raises(
        ValueError,
        match="HTTP instance configuration must be a JSON object",
    ):
        http.initialize_config()


@pytest.mark.parametrize(
    "location",
    [(), ("server",), ("dss_instances", "sandbox")],
)
def test_http_config_rejects_unknown_fields(http_config, location):
    document = json.loads(http_config.read_text())
    target = document
    for key in location:
        target = target[key]
    target["unexpected"] = True
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        http.initialize_config()


def test_http_config_rejects_api_keys(http_config):
    document = json.loads(http_config.read_text())
    document["dss_instances"]["prod"]["api_key"] = "not-allowed"
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        http.initialize_config()


def test_http_instance_config_converts_to_runtime_instance():
    config = HTTPDSSInstanceConfig(
        instance_type="automation",
        url="https://prod.example.com",
        no_check_certificate=True,
        description="Production",
    )

    assert config.to_instance("prod") == DSSInstance(
        name="prod",
        url="https://prod.example.com",
        no_check_certificate=True,
        source="http",
        instance_type="automation",
        description="Production",
    )


@pytest.mark.parametrize(
    "instance_type", ["design", "automation", "deployer", "govern", "agent-management"]
)
def test_http_instance_type_survives_selection_save(
    http_config, monkeypatch, instance_type
):
    document = json.loads(http_config.read_text())
    document["dss_instances"]["prod"]["instance_type"] = instance_type
    http_config.write_text(json.dumps(document))

    def unexpected_client(*args, **kwargs):
        pytest.fail("Instance configuration must not construct a DSS client")

    monkeypatch.setattr("dataikuapi.DSSClient", unexpected_client)
    http.initialize_config()
    identity = request.bind_http_identity("https://idp.example", "alice")
    try:
        result = request.set_current_instance("prod")
        pinned = request.pin_current_instance()
        try:
            assert request.get_pinned_instance().instance_type == instance_type
        finally:
            request.reset_pinned_instance(pinned)
    finally:
        request.reset_http_identity(identity)

    saved = json.loads(http_config.read_text())
    assert result["instance_type"] == instance_type
    assert saved["dss_instances"]["prod"]["instance_type"] == instance_type
    assert http._load_config().dss_instances["prod"].instance_type == instance_type


@pytest.mark.parametrize(
    "instance_type", ["", "unsupported", "DESIGN", " design", None, 1]
)
def test_http_config_rejects_invalid_instance_types(http_config, instance_type):
    document = json.loads(http_config.read_text())
    document["dss_instances"]["prod"]["instance_type"] = instance_type
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError, match="instance_type") as error:
        http.initialize_config()
    assert "exchange-secret" not in str(error.value)


def test_http_requires_explicit_type_without_migrating_catalog(http_config):
    document = json.loads(http_config.read_text())
    document["dss_instances"]["prod"].pop("instance_type")
    http_config.write_text(json.dumps(document))
    original = http_config.read_bytes()

    with pytest.raises(ValueError, match="instance_type"):
        http.initialize_config()
    assert http_config.read_bytes() == original


def test_http_config_rejects_obsolete_user_defaults_key(http_config):
    document = json.loads(http_config.read_text())
    document["user_defaults"] = document.pop("user_selections")
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError, match="user_defaults"):
        http.initialize_config()


def test_http_config_validates_the_complete_document(http_config):
    document = json.loads(http_config.read_text())
    document.pop("auth")
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError, match="Field required"):
        http.initialize_config()


def test_http_config_rejects_previous_authentication_sections(http_config):
    document = json.loads(http_config.read_text())
    document["oidc"] = document.pop("auth")
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError, match="auth"):
        http.initialize_config()


@pytest.mark.parametrize(
    "public_url",
    ["https://mcp.example/", "mcp.example", "/mcp", "ftp://mcp.example"],
)
def test_direct_bearer_config_preserves_public_url(http_config, public_url):
    document = json.loads(http_config.read_text())
    document["server"]["public_url"] = public_url
    document["auth"].pop("interactive_login")
    http_config.write_text(json.dumps(document))
    http.initialize_config()

    assert http.get_server_settings().public_url == public_url


def test_http_config_allows_direct_bearer_only(http_config):
    document = json.loads(http_config.read_text())
    document["server"].pop("public_url")
    document["auth"].pop("interactive_login")
    http_config.write_text(json.dumps(document))
    http.initialize_config()

    assert http.get_server_settings().public_url == ""
    assert http.get_auth_settings().interactive_login is None


def test_http_config_requires_public_url_for_interactive_login(http_config):
    document = json.loads(http_config.read_text())
    document["server"].pop("public_url")
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError, match="server.public_url is required"):
        http.initialize_config()


def test_http_config_rejects_provider_specific_tenant(http_config):
    document = json.loads(http_config.read_text())
    document["auth"]["interactive_login"]["tenant_id"] = "tenant-id"
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError, match="tenant_id"):
        http.initialize_config()


def test_http_config_requires_oidc_audience(http_config):
    document = json.loads(http_config.read_text())
    document["auth"].pop("required_audience")
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError, match="required_audience"):
        http.initialize_config()


def test_http_config_rejects_empty_generic_oidc_interactive_login(http_config):
    document = json.loads(http_config.read_text())
    document["auth"]["interactive_login"] = {}
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError, match="Field required"):
        http.initialize_config()


@pytest.mark.parametrize("missing", ["client_id", "client_secret"])
def test_http_config_rejects_partial_oidc_interactive_client(http_config, missing):
    document = json.loads(http_config.read_text())
    document["auth"]["interactive_login"].pop(missing)
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError, match="Field required"):
        http.initialize_config()


def test_http_config_rejects_provider_selector(http_config):
    document = json.loads(http_config.read_text())
    document["auth"]["provider"] = "unknown"
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError):
        http.initialize_config()


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("server", "port"), "8000"),
        (("dss_instances", "prod", "no_check_certificate"), "false"),
    ],
)
def test_http_config_does_not_coerce_types(http_config, path, value):
    document = json.loads(http_config.read_text())
    target = document
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError):
        http.initialize_config()


def test_http_config_validation_errors_do_not_expose_secrets(http_config):
    document = json.loads(http_config.read_text())
    secret = "do-not-print-this-secret"
    document["auth"]["interactive_login"]["client_secret"] = [secret]
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError) as exc_info:
        http.initialize_config()

    assert secret not in str(exc_info.value)


def test_oidc_http_config_example_is_valid(monkeypatch):
    example_path = Path(__file__).parents[1] / ".dataiku" / "http-config.json.example"
    monkeypatch.setattr(http, "_settings_path", example_path)
    http.initialize_config()

    assert http.get_server_settings() == HTTPServerConfig(
        host="127.0.0.1",
        port=8000,
        path="/mcp",
        public_url="https://mcp.example",
    )
    assert http.get_auth_settings() == HTTPAuthConfig(
        issuer="https://idp.example/oauth2/mcp",
        jwks_uri="https://idp.example/oauth2/mcp/keys",
        required_audience="dataiku-mcp",
        interactive_login=OIDCInteractiveLoginConfig(
            client_id="dataiku-mcp",
            client_secret="replace-with-secret",
        ),
    )
    instances, selections = http.get_instances_and_selections()
    assert isinstance(http._load_config(), HTTPConfig)
    assert set(instances) == {"prod"}
    assert instances["prod"].url == "https://dataiku.example"
    assert instances["prod"].instance_type == "automation"
    assert selections == {}


def test_http_user_can_select_any_catalog_instance(http_config):
    http.initialize_config()
    identity = request.bind_http_identity("https://idp.example", "alice")
    try:
        assert set(request.get_instances()) == {"sandbox", "prod"}
        pinned = request.pin_current_instance()
        try:
            with pytest.raises(ValueError, match="No active Dataiku instance"):
                request.get_pinned_instance()
        finally:
            request.reset_pinned_instance(pinned)

        request.set_current_instance("prod")
        pinned = request.pin_current_instance()
        try:
            assert request.get_pinned_instance().name == "prod"
        finally:
            request.reset_pinned_instance(pinned)
    finally:
        request.reset_http_identity(identity)

    document = json.loads(http_config.read_text())
    assert document["user_selections"] == {"https://idp.example": {"alice": "prod"}}


@pytest.mark.parametrize(
    ("issuer", "subject", "field_name"),
    [
        ("", "alice", "issuer"),
        (None, "alice", "issuer"),
        ("https://idp.example", "", "subject"),
        ("https://idp.example", None, "subject"),
    ],
)
def test_http_user_selection_rejects_invalid_identity_without_saving(
    http_config,
    issuer,
    subject,
    field_name,
):
    original = http_config.read_text()
    http.initialize_config()

    with pytest.raises(ValueError, match=f"non-empty {field_name}"):
        http.set_user_selection(issuer, subject, "prod")

    assert http_config.read_text() == original


def test_direct_bearer_config_remains_minimal_when_selection_is_saved(http_config):
    document = json.loads(http_config.read_text())
    document["server"].pop("public_url")
    document["auth"].pop("interactive_login")
    http_config.write_text(json.dumps(document))
    http.initialize_config()

    identity = request.bind_http_identity("https://idp.example", "alice")
    try:
        request.set_current_instance("prod")
    finally:
        request.reset_http_identity(identity)

    saved = json.loads(http_config.read_text())
    assert "public_url" not in saved["server"]
    assert "interactive_login" not in saved["auth"]


def test_stale_http_selection_can_be_replaced(http_config):
    document = json.loads(http_config.read_text())
    document["dss_instances"].pop("prod")
    document["user_selections"] = {
        "https://idp.example": {"alice": "prod", "bob": "sandbox"}
    }
    http_config.write_text(json.dumps(document))
    http.initialize_config()

    identity = request.bind_http_identity("https://idp.example", "alice")
    try:
        assert set(request.get_instances()) == {"sandbox"}
        pinned = request.pin_current_instance()
        try:
            with pytest.raises(ValueError, match="No active Dataiku instance"):
                request.get_pinned_instance()
        finally:
            request.reset_pinned_instance(pinned)

        request.set_current_instance("sandbox")
    finally:
        request.reset_http_identity(identity)

    document = json.loads(http_config.read_text())
    assert document["user_selections"] == {
        "https://idp.example": {"alice": "sandbox", "bob": "sandbox"}
    }


def test_http_settings_are_read_from_the_settings_file(http_config):
    http.initialize_config()
    assert http.get_server_settings() == HTTPServerConfig(
        host="127.0.0.1",
        port=8000,
        path="/mcp",
        public_url="https://mcp.example",
    )
    assert http.get_auth_settings().issuer == "https://idp.example"


def test_http_getters_use_the_startup_snapshot(http_config, monkeypatch):
    http.initialize_config()
    document = json.loads(http_config.read_text())
    document["server"]["host"] = "changed.example"
    document["auth"]["issuer"] = "https://changed-idp.example"
    document["dss_instances"]["prod"]["url"] = "https://changed-prod.example"
    http_config.write_text(json.dumps(document))

    monkeypatch.setattr(
        http,
        "_load_config",
        lambda: pytest.fail("cached getters must not reload the settings file"),
    )

    assert http.get_server_settings().host == "127.0.0.1"
    assert http.get_auth_settings().issuer == "https://idp.example"
    instances, selections = http.get_instances_and_selections()
    assert instances["prod"].url == "https://prod.example"
    assert selections == {}

    identity = request.bind_http_identity("https://idp.example", "alice")
    try:
        pinned = request.pin_current_instance()
        request.reset_pinned_instance(pinned)
    finally:
        request.reset_http_identity(identity)


def test_http_selection_write_preserves_but_does_not_activate_operator_edits(
    http_config,
):
    http.initialize_config()
    document = json.loads(http_config.read_text())
    document["server"]["host"] = "changed.example"
    document["auth"]["issuer"] = "https://changed-idp.example"
    document["dss_instances"]["prod"]["url"] = "https://changed-prod.example"
    document["user_selections"] = {"https://idp.example": {"bob": "sandbox"}}
    http_config.write_text(json.dumps(document))

    http.set_user_selection("https://idp.example", "alice", "prod")

    saved = json.loads(http_config.read_text())
    assert saved["server"]["host"] == "changed.example"
    assert saved["auth"]["issuer"] == "https://changed-idp.example"
    assert saved["dss_instances"]["prod"]["url"] == "https://changed-prod.example"
    assert saved["user_selections"] == {
        "https://idp.example": {"alice": "prod", "bob": "sandbox"}
    }

    assert http.get_server_settings().host == "127.0.0.1"
    assert http.get_auth_settings().issuer == "https://idp.example"
    instances, selections = http.get_instances_and_selections()
    assert instances["prod"].url == "https://prod.example"
    assert selections == saved["user_selections"]


def test_http_selection_write_failure_leaves_cached_state_unchanged(
    http_config, monkeypatch
):
    http.initialize_config()

    def fail_save(_config):
        raise OSError("write failed")

    monkeypatch.setattr(http, "_save_config", fail_save)

    with pytest.raises(OSError, match="write failed"):
        http.set_user_selection("https://idp.example", "alice", "prod")

    _, selections = http.get_instances_and_selections()
    assert selections == {}


def test_http_selection_rejects_instance_removed_after_startup(http_config):
    http.initialize_config()
    document = json.loads(http_config.read_text())
    document["dss_instances"].pop("prod")
    http_config.write_text(json.dumps(document))

    with pytest.raises(ValueError, match="Restart the server"):
        http.set_user_selection("https://idp.example", "alice", "prod")

    _, selections = http.get_instances_and_selections()
    assert selections == {}


@pytest.mark.parametrize(
    "field", ["delegation", "required_scope", "token_type", "tenant_id"]
)
def test_http_auth_rejects_removed_fields(http_config, field):
    document = json.loads(http_config.read_text())
    document["auth"][field] = "unused"
    http_config.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        http.initialize_config()


def test_interactive_audience_must_identify_login_client(http_config):
    document = json.loads(http_config.read_text())
    document["auth"]["required_audience"] = "some-other-app"
    http_config.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="must match the interactive client_id"):
        http.initialize_config()


def test_interactive_login_requires_openid_scope(http_config):
    document = json.loads(http_config.read_text())
    document["auth"]["scopes"] = ["email"]
    http_config.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="must include openid"):
        http.initialize_config()
