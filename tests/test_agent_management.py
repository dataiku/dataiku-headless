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


"""Exercise public SDK methods at the HTTP boundary, without a live server."""

import asyncio
import json
import threading
from types import SimpleNamespace
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit
import pytest
import requests
from dataiku_mcp.utils import dataiku_clients
from dataiku_mcp.config import request
from dataiku_mcp.operations.catalog import _AGENT_MANAGEMENT_OPERATIONS, get_operation
from dataiku_mcp.operations.handlers import agent_management as am
from dataiku_mcp.tools import connections
from tests.test_instance_policy import _instance

SECRET = "test-secret"


@pytest.fixture
def admin_access():
    return True


@pytest.fixture
def boundary(monkeypatch, admin_access):
    monkeypatch.setattr(
        request, "get_pinned_instance", lambda: _instance("agent-management")
    )
    monkeypatch.setattr(request, "is_http_request", lambda: False)
    calls = []
    main = threading.get_ident()

    def send(session, prepared, **kw):
        assert threading.get_ident() != main
        calls.append(prepared)
        path = urlsplit(prepared.url).path
        status = 200
        payload = {"id": "created", "password": SECRET}
        if path.endswith("/instance-info"):
            payload = {"nodeType": "DESIGN", "dssVersion": "15.3"}
        elif path.endswith("/auth/info"):
            payload = {"authIdentifier": "caller"}
        elif not admin_access and "/admin/" in path:
            status = 403
            payload = {"message": "Admin access required"}
        elif path.endswith("/connections/get-names"):
            connection_type = parse_qs(urlsplit(prepared.url).query)["type"][0]
            payload = {
                "Databricks": ["monitoring", "monitoring"],
                "CustomPresent": ["custom-connection"],
                "DatabricksVolume": ["monitoring", "workspace-volume"],
                "DatabricksModelDeployment": ["agent-workspace"],
                "SnowflakeAgents": ["snowflake-agents"],
            }.get(connection_type, [])
        elif path.endswith("/admin/users-activity"):
            payload = [{"login": "operator", "lastSuccessfulLogin": 123}]
        elif path.endswith(("/users", "/users/")):
            payload = [
                {
                    "login": "operator",
                    "displayName": "Agent Operator",
                    "groups": ["operators"],
                    "enabled": True,
                }
            ]
        elif path.endswith("/admin/groups/"):
            payload = [{"name": "operators", "description": "Agent operators"}]
        elif path.endswith("/groups"):
            payload = [{"name": "operators"}]
        elif path.endswith("/executors"):
            payload = {"executors": []}
        elif path.endswith("/platforms"):
            payload = [] if prepared.method == "GET" else {"id": "created"}
        elif path.endswith("/agents/search"):
            payload = {"agents": [], "facets": {}}
        elif path.endswith("/operations/search"):
            payload = {"operations": [], "hasMore": True}
        elif path.endswith("/alerts/search"):
            payload = {"alerts": [], "hasMore": True}
        elif path.endswith("/history"):
            payload = {"entries": [], "hasMore": True}
        elif "applicable-alert-configurations" in path:
            payload = []
        elif path.endswith("/alert-configurations"):
            payload = [] if prepared.method == "GET" else {"id": "created"}
        elif "/alert-configurations/" in path:
            payload = {
                "id": "config",
                "subjectId": "metric",
                "name": "original",
                "evaluationSettings": {},
            }
            if prepared.method == "PUT":
                payload = json.loads(prepared.body)["configuration"]
        elif path.endswith("/settings"):
            payload = {
                "fetchedRevision": "revision-from-read",
                "configuration": {"displayName": "old", "password": SECRET},
                "permissions": [],
            }
            if prepared.method == "PUT":
                payload = json.loads(prepared.body)
        elif path.endswith("/risk-exposure"):
            payload = {
                "exposure": {
                    "agents": [{"key": "p:a"}],
                    "riskExposures": [{"agentKey": "p:a"}],
                }
            }
        elif "risk-taxonomy" in path:
            payload = {"taxonomy": {}, "fetchedRevision": "r"}
        elif "risk-assessment" in path:
            payload = {
                "assessment": {"associatedRisks": [], "evidence": [{"id": "retained"}]},
                "fetchedRevision": "r",
            }
        elif (
            "/metrics/" in path
            or path.endswith("/metrics")
            or path.endswith("/uptime-results")
            or path.endswith("/tags")
        ):
            payload = []
        elif path.endswith("/evaluate-alerts"):
            payload = {"queuedAgentCount": 2}
        elif "/actions/" in path:
            payload = {"operation": {"id": "task"}}
        elif path.endswith("/result"):
            payload = {"result": {"value": 0}, "logs": [SECRET]}
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps(payload).encode()
        return response

    monkeypatch.setattr(requests.Session, "send", send)
    return calls


@pytest.mark.parametrize(
    "operation", _AGENT_MANAGEMENT_OPERATIONS, ids=lambda o: o.operation_id
)
def test_public_sdk_boundary(boundary, operation):
    result = asyncio.run(operation.handler(**operation.validate(operation.example)))
    assert boundary
    assert SECRET not in json.dumps(result, default=str)


@pytest.mark.parametrize("admin_access", [False])
def test_list_connections_labels_unfiltered_results(boundary):
    records = asyncio.run(am.list_connections())["connections"]
    assert [dict(zip(records["columns"], row)) for row in records["rows"]] == [
        {"name": "monitoring", "type": "Databricks", "category": "sql_dbs"},
        {
            "name": "agent-workspace",
            "type": "DatabricksModelDeployment",
            "category": "external_ml_model_providers",
        },
        {
            "name": "snowflake-agents",
            "type": "SnowflakeAgents",
            "category": "agent_providers",
        },
    ]
    assert boundary
    assert {urlsplit(req.url).path for req in boundary} == {
        "/dip/publicapi/connections/get-names"
    }


@pytest.mark.parametrize(
    ("connection_type", "category", "names"),
    [
        (
            "DatabricksModelDeployment",
            "external_ml_model_providers",
            ["agent-workspace"],
        ),
        ("Databricks", "sql_dbs", ["monitoring"]),
        ("SnowflakeAgents", "agent_providers", ["snowflake-agents"]),
        ("Bedrock", "llm_providers", []),
    ],
)
@pytest.mark.parametrize("admin_access", [False])
def test_list_connections_filters_and_labels_types(
    boundary, connection_type, category, names
):
    operation = get_operation("agent-management.list_connections")
    arguments = operation.validate({"connection_type": connection_type})

    assert asyncio.run(operation.handler(**arguments)) == {
        "connections": {
            "columns": ["name", "type", "category"],
            "rows": [[name, connection_type, category] for name in names],
        }
    }
    assert [req.path_url for req in boundary] == [
        f"/dip/publicapi/connections/get-names?type={connection_type}"
    ]


@pytest.mark.parametrize("admin_access", [False])
def test_list_connections_matches_design_category_discovery(boundary):
    async def info(_message):
        pass

    category = "agent_providers"
    operation = get_operation("agent-management.list_connections")
    arguments = operation.validate({"connection_category": category})
    result = asyncio.run(operation.handler(**arguments))
    agent_management_requests = [req.path_url for req in boundary]
    boundary.clear()

    design = json.loads(
        asyncio.run(
            connections.list_connections(
                SimpleNamespace(info=info), connection_category=category
            )
        )
    )["connections"]
    assert result["connections"] == design
    assert agent_management_requests == [req.path_url for req in boundary]


def test_list_connections_rejects_combined_filters(boundary):
    with pytest.raises(ValueError, match="Provide only one"):
        asyncio.run(am.list_connections("Databricks", "sql_dbs"))
    assert not boundary


@pytest.mark.parametrize("admin_access", [True, False])
def test_directory_results_match_caller_permissions(boundary, admin_access):
    users = asyncio.run(am.list_users())
    assert users["returned_users"] == 1
    assert users["users"]["rows"][0][:2] == ["operator", "Agent Operator"]
    groups = asyncio.run(am.list_groups())
    assert groups["returned_groups"] == 1
    assert groups["groups"]["rows"][0][0] == "operators"
    if admin_access:
        assert groups["groups"]["rows"][0][1] == "Agent operators"

    paths = [urlsplit(req.url).path.removeprefix("/dip/publicapi") for req in boundary]
    assert paths == [
        "/admin/general-settings",
        "/admin/users/" if admin_access else "/users",
        "/admin/general-settings",
        "/admin/groups/" if admin_access else "/groups",
    ]


def test_alert_update_example_renames_without_changing_other_settings(boundary):
    operation = get_operation("agent-management.update_alert_configuration")
    result = asyncio.run(operation.handler(**operation.validate(operation.example)))

    update = json.loads(boundary[-1].body)
    original = update["initialConfiguration"]
    assert original["name"] == "original"
    assert update["configuration"] == {**original, "name": "Requested name"}
    assert result == update["configuration"]


@pytest.mark.parametrize("kind", ["key", "ticket", "http"])
def test_native_client_preserves_auth_tls(monkeypatch, kind):
    instance = replace(
        _instance("agent-management"),
        api_key=SECRET if kind == "key" else None,
        api_ticket=SECRET if kind == "ticket" else None,
        encrypted_rpc_cert_path="/test/ca.pem",
    )
    monkeypatch.setattr(request, "get_pinned_instance", lambda: instance)
    monkeypatch.setattr(request, "is_http_request", lambda: kind == "http")
    monkeypatch.setattr(request, "get_http_dss_token", lambda: SECRET)
    c = dataiku_clients.get_agent_management_client()
    assert c._session.verify == "/test/ca.pem"
    assert (
        c.api_key
        if kind == "key"
        else c.internal_ticket
        if kind == "ticket"
        else c.jwt_bearer_token
    ) == SECRET


def test_disable_never_permits_irreversible_action(boundary):
    result = asyncio.run(am.start_disable_agent("p", "a"))
    assert "allowDestructive=False" in boundary[-1].url
    assert result["operation_id"] == "task"


def test_agent_rename_preserves_hidden_configuration(boundary):
    asyncio.run(am.update_agent_settings("p", "a", "r", {"displayName": "new"}))
    body = json.loads(boundary[-1].body)
    assert body["configuration"] == {"displayName": "new", "password": SECRET}
    assert body["fetchedRevision"] == "r"


def test_monitoring_defaults_are_inactive(boundary):
    asyncio.run(am.setup_monitoring("p", "a"))
    body = json.loads(boundary[-1].body)
    assert body["runFirstFetch"] is False
    assert body["includeInUptimeTests"] is False


@pytest.mark.parametrize("agent_filter", [None, {}, {"favorites": None}])
def test_empty_evaluation_filter_requires_explicit_scope(agent_filter):
    operation = get_operation("agent-management.evaluate_alerts")
    arguments = operation.validate({"agent_filter": agent_filter})
    with pytest.raises(ValueError, match="scope"):
        asyncio.run(operation.handler(**arguments))


@pytest.mark.parametrize("favorites", [True, False])
def test_evaluate_alerts_filters_on_favorites(boundary, favorites):
    operation = get_operation("agent-management.evaluate_alerts")
    arguments = operation.validate({"agent_filter": {"favorites": favorites}})

    result = asyncio.run(operation.handler(**arguments))

    assert result == {"queued_agent_count": 2}
    assert json.loads(boundary[-1].body) == {"favorites": favorites}


def test_alert_subject_is_immutable():
    with pytest.raises(ValueError, match="subjectId"):
        asyncio.run(
            am.update_alert_configuration(
                am.AlertScope(level="global"), "id", {"subjectId": "new"}
            )
        )


def test_risk_join_survives_redaction(boundary):
    result = asyncio.run(am.get_risk_exposure())
    assert result["agents"][0]["agentKey"] == result["riskExposures"][0]["agentKey"]


def test_assessment_edit_retains_other_risks_and_evidence(monkeypatch):
    from dataikuapi.agentmanagement.risk import RiskAssessment

    saved = []
    raw = {
        "fetchedRevision": "r",
        "assessment": {
            "associatedRisks": [
                {"riskId": "risk", "likelihood": 1, "controls": [{"evidenceId": "e"}]},
                {"riskId": "other", "impact": 2},
            ],
            "evidence": [{"id": "e"}],
        },
    }
    client = SimpleNamespace(
        _perform_json=lambda *a, **kw: saved.append(kw["files"]) or raw
    )
    assessment = RiskAssessment(client, "p", "a", raw)
    sdk = SimpleNamespace(
        get_agent=lambda *a: SimpleNamespace(get_risk_assessment=lambda: assessment)
    )
    monkeypatch.setattr(am, "get_agent_management_client", lambda: sdk)
    asyncio.run(
        am.update_risk_assessment("p", "a", "r", [{"riskId": "risk", "likelihood": 3}])
    )
    data = json.loads(saved[0][0][1][1])
    assert data["evidence"] == [{"id": "e"}]
    assert data["associatedRisks"][0]["controls"] == [{"evidenceId": "e"}]
    assert data["associatedRisks"][1] == {"riskId": "other", "impact": 2}


def test_failure_is_sanitized_without_retry(monkeypatch):
    from dataikuapi.utils import DataikuException

    calls = []

    def fail():
        calls.append(1)
        raise DataikuException(SECRET)

    monkeypatch.setattr(am, "get_agent_management_client", fail)
    with pytest.raises(RuntimeError) as error:
        asyncio.run(am.list_platforms())
    assert SECRET not in str(error.value)
    assert calls == [1]


def test_filter_facets_use_sdk_builders():
    selection = am.AgentSelection(
        platform_ids=["p"], ownership=["mine"], dynamic_fields={"region": ["west"]}
    )
    sdk = selection.to_sdk()
    assert sdk._as_dict()["platformName"] == ["p"]


@pytest.mark.parametrize(
    "changes", [{"id": "new"}, {"type": "new"}, {"fetchedRevision": "r"}]
)
def test_platform_identity_cannot_be_patched(boundary, changes):
    with pytest.raises(ValueError):
        asyncio.run(am.update_platform_settings("p", changes, "r"))
    assert not boundary


def test_http_agent_management_status_forwards_id_token(monkeypatch):
    from tests.test_http_middleware import _call_middleware

    events = _call_middleware(
        monkeypatch, "get_current_instance", instance_type="agent-management"
    )
    assert ("set_dss", "mcp-token") in events


@pytest.mark.parametrize("failure_stage", ["construction", "request"])
def test_tls_errors_propagate_unchanged(monkeypatch, failure_stage):
    from requests.exceptions import SSLError

    error = SSLError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate has expired")

    def fail():
        raise error

    client = SimpleNamespace(list_platforms=fail)
    monkeypatch.setattr(
        am,
        "get_agent_management_client",
        fail if failure_stage == "construction" else lambda: client,
    )
    with pytest.raises(SSLError) as caught:
        asyncio.run(am.list_platforms())
    assert caught.value is error


@pytest.mark.parametrize("admin_access", [True, False])
@pytest.mark.parametrize("kind", ["users", "groups"])
@pytest.mark.parametrize(
    "options", [{}, {"search": "operator", "limit": 1}, {"offset": 1, "limit": 1000}]
)
def test_directory_interface_parity(boundary, admin_access, kind, options):
    from dataiku_mcp.tools import users, groups
    from tests.utils.fakes import FakeContext

    operation = get_operation("agent-management.list_" + kind)
    from dataiku_mcp.tools.operations import run_read_operation

    envelope = json.loads(
        asyncio.run(run_read_operation(operation.operation_id, options))
    )
    assert envelope["operation_id"] == operation.operation_id
    expected = envelope["result"]
    tool = getattr(users if kind == "users" else groups, "list_" + kind)
    actual = json.loads(asyncio.run(tool(FakeContext(), **options)))
    assert actual == expected


@pytest.mark.parametrize(
    "kind, options",
    [
        ("users", {"include_activity": True}),
        ("users", {"groups": ["operators"]}),
        ("groups", {"include_permissions": True}),
        ("groups", {"source_type": "LOCAL", "is_admin": False}),
        ("users", {"offset": -1}),
        ("groups", {"limit": 0}),
    ],
)
@pytest.mark.parametrize("admin_access", [True, False])
def test_directory_options_and_errors_match(boundary, kind, options):
    from dataiku_mcp.tools import users, groups
    from tests.utils.fakes import FakeContext

    operation = get_operation("agent-management.list_" + kind)
    tool = getattr(users if kind == "users" else groups, "list_" + kind)

    async def invoke(call):
        try:
            value = await call()
            return json.loads(value) if isinstance(value, str) else value
        except (ValueError, PermissionError) as exc:
            return type(exc), str(exc)

    expected = asyncio.run(
        invoke(lambda: operation.handler(**operation.validate(options)))
    )
    actual = asyncio.run(invoke(lambda: tool(FakeContext(), **options)))
    assert actual == expected


@pytest.mark.parametrize("kind", ["users", "groups"])
def test_directory_argument_schemas_match(kind):
    import inspect
    from typing import get_type_hints
    from pydantic import TypeAdapter
    from dataiku_mcp.tools import users, groups

    tool = getattr(users if kind == "users" else groups, "list_" + kind)
    handler = get_operation("agent-management.list_" + kind).handler
    tool_hints = get_type_hints(tool, include_extras=True)
    handler_hints = get_type_hints(handler, include_extras=True)
    for name, parameter in inspect.signature(handler).parameters.items():
        assert parameter.default == inspect.signature(tool).parameters[name].default
        assert (
            TypeAdapter(handler_hints[name]).json_schema()
            == TypeAdapter(tool_hints[name]).json_schema()
        )


@pytest.mark.parametrize("kind", ["users", "groups"])
@pytest.mark.parametrize(
    "error",
    [
        requests.exceptions.SSLError("certificate failed"),
        requests.exceptions.ReadTimeout("timed out"),
    ],
)
def test_directory_network_failures_do_not_fall_back(
    boundary, monkeypatch, kind, error
):
    from dataiku_mcp.utils import directory
    from dataiku_mcp.tools import users, groups
    from tests.utils.fakes import FakeContext

    async def fail():
        raise error

    monkeypatch.setattr(directory, "require_admin", fail)
    tool = getattr(users if kind == "users" else groups, "list_" + kind)
    handler = get_operation("agent-management.list_" + kind).handler
    for call in [lambda: handler(), lambda: tool(FakeContext())]:
        with pytest.raises(type(error)) as caught:
            asyncio.run(call())
        assert caught.value is error
    assert not boundary


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"connection_type": "Databricks"},
        {"connection_type": "  Databricks  "},
        {"connection_category": "agent_providers"},
        {"connection_type": "Bedrock"},
        {"connection_type": "MissingCustomType"},
        {"connection_type": "CustomPresent"},
        {"connection_type": ""},
        {"connection_type": "Databricks", "connection_category": "sql_dbs"},
    ],
)
@pytest.mark.parametrize("admin_access", [False])
def test_connection_listing_full_interface_parity(boundary, options):
    from dataiku_mcp.tools.operations import run_read_operation
    from tests.utils.fakes import FakeContext

    async def invoke(call):
        try:
            return json.loads(await call())
        except ValueError as exc:
            return type(exc), str(exc)

    envelope = asyncio.run(
        invoke(lambda: run_read_operation("agent-management.list_connections", options))
    )
    operation_requests = [req.path_url for req in boundary]
    boundary.clear()
    actual = asyncio.run(
        invoke(lambda: connections.list_connections(FakeContext(), **options))
    )
    expected = envelope["result"] if isinstance(envelope, dict) else envelope
    assert actual == expected
    assert operation_requests == [req.path_url for req in boundary]
    assert all(
        urlsplit(req.url).path.endswith("/connections/get-names") for req in boundary
    )
    assert all(
        req.url.startswith(request.get_pinned_instance().url) for req in boundary
    )
    if options.get("connection_type") == "MissingCustomType":
        assert "not a known Dataiku connection type" in actual["warning"]
    elif isinstance(actual, dict):
        assert "warning" not in actual
    if options.get("connection_type") == "CustomPresent":
        assert actual["connections"]["rows"] == [
            ["custom-connection", "CustomPresent", None]
        ]
    if not options:
        rows = actual["connections"]["rows"]
        assert sum(row[0] == "monitoring" for row in rows) == 1


def test_connection_listing_argument_schemas_match():
    import inspect
    from typing import get_type_hints
    from pydantic import TypeAdapter

    handler = get_operation("agent-management.list_connections").handler
    tool = connections.list_connections
    tool_hints = get_type_hints(tool, include_extras=True)
    handler_hints = get_type_hints(handler, include_extras=True)
    for name, parameter in inspect.signature(handler).parameters.items():
        assert parameter.default == inspect.signature(tool).parameters[name].default
        assert (
            TypeAdapter(handler_hints[name]).json_schema()
            == TypeAdapter(tool_hints[name]).json_schema()
        )


@pytest.mark.parametrize(
    "error",
    [
        requests.exceptions.SSLError("certificate failed"),
        requests.exceptions.ReadTimeout("timeout"),
        requests.exceptions.ConnectionError("connection failed"),
    ],
)
def test_connection_listing_errors_match(boundary, monkeypatch, error):
    from dataiku_mcp.tools.operations import run_read_operation
    from tests.utils.fakes import FakeContext

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(requests.Session, "send", fail)
    for call in [
        lambda: run_read_operation("agent-management.list_connections", {}),
        lambda: connections.list_connections(FakeContext()),
    ]:
        with pytest.raises(type(error)) as caught:
            asyncio.run(call())
        assert caught.value is error
