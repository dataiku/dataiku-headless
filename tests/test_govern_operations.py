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

"""Expanded product coverage, SDK routing, authentication and local-file boundaries."""

import asyncio
import copy
import json
import threading
from types import SimpleNamespace

import dataikuapi
import pytest
from dataikuapi.utils import DataikuException
from fastmcp import Client
from requests.exceptions import InvalidHeader, JSONDecodeError

from dataiku_mcp import mcp
from dataiku_mcp.utils import dataiku_clients
from dataiku_mcp.config import request, stdio
from dataiku_mcp.operations.catalog import OPERATIONS
from dataiku_mcp.operations.handlers import govern
from tests.test_instance_policy import _instance
from tests.test_operations import _call, _http_setup

SECRET = "do-not-return-this-secret"

EXPECTED_GOVERN_IDS = {
    "set_artifact_step_status",
    "list_signoff_configurations",
    "get_signoff_recurrence",
    "get_licensing_status",
    "list_users",
    "update_custom_pages_order",
    "get_time_series_values",
    "list_role_assignments",
    "search_artifacts",
    "get_blueprint",
    "delete_blueprint",
    "update_custom_page",
    "list_custom_pages",
    "get_signoff_details",
    "delete_signoff_configuration",
    "list_signoffs",
    "create_signoff_configuration",
    "create_signoff",
    "delete_artifact",
    "get_group",
    "delegate_signoff_approval",
    "delete_role_assignments",
    "create_blueprint",
    "get_auth_info",
    "create_time_series",
    "delete_signoff_approval",
    "update_user",
    "list_blueprint_versions",
    "list_signoff_feedbacks",
    "delete_user",
    "create_custom_page",
    "get_role_assignments",
    "list_blueprint_permissions",
    "create_role",
    "push_time_series_values",
    "update_group",
    "create_blueprint_version",
    "add_signoff_approval",
    "update_signoff_feedback",
    "get_signoff_configuration",
    "update_artifact",
    "get_custom_page_definition",
    "get_blueprint_version",
    "delegate_signoff_feedback",
    "download_uploaded_file",
    "update_role_assignments",
    "add_signoff_feedback",
    "delete_custom_page",
    "get_artifact",
    "upload_file",
    "get_user",
    "update_role",
    "get_uploaded_file",
    "update_signoff_recurrence",
    "list_roles",
    "get_signoff_feedback",
    "delete_signoff_feedback",
    "list_groups",
    "update_default_blueprint_permissions",
    "create_role_assignments",
    "delete_role",
    "get_own_user",
    "update_signoff_configuration",
    "delete_uploaded_file",
    "update_signoff_status",
    "get_signoff",
    "update_artifact_fields",
    "list_blueprints",
    "update_blueprint_permissions",
    "get_blueprint_permissions",
    "create_artifact",
    "get_role",
    "create_blueprint_permissions",
    "get_signoff_approval",
    "create_user",
    "delete_group",
    "get_instance_info",
    "delete_time_series_values",
    "update_blueprint",
    "get_default_blueprint_permissions",
    "delete_blueprint_version",
    "set_blueprint_version_status",
    "get_custom_pages_order",
    "get_custom_page",
    "create_group",
    "update_blueprint_version",
    "update_signoff_approval",
    "delete_blueprint_permissions",
}


@pytest.mark.parametrize(
    "id",
    ["govern.get_instance_info", "govern.search_artifacts", "govern.delete_artifact"],
)
def test_govern_http_denies_before_sdk_execution(monkeypatch, id):
    events = _http_setup(monkeypatch, "govern")
    op = OPERATIONS[id]
    monkeypatch.setattr(
        govern, "get_govern_client", lambda: pytest.fail("No Govern HTTP client")
    )

    async def run():
        async with Client(mcp) as client:
            result = await client.call_tool(
                "run_read_operation" if op.effect == "read" else "run_write_operation",
                {"operation_id": id, "arguments": op.example},
                raise_on_error=False,
            )
            assert result.is_error
            assert "unavailable over transport 'http'" in result.content[0].text
        assert not request.is_http_request()

    asyncio.run(run())
    assert events == ["bind"]


def test_govern_http_current_instance_reports_unsupported_without_sdk_call(monkeypatch):
    events = _http_setup(monkeypatch, "govern")
    monkeypatch.setattr(
        dataiku_clients.dataikuapi,
        "GovernClient",
        lambda *a, **k: pytest.fail("No Govern HTTP client"),
    )
    result = asyncio.run(_call("get_current_instance"))
    assert result["connection_status"] == "unsupported_authentication"
    assert events == ["bind"]


def test_all_govern_operations_are_stdio_only():
    assert all(
        op.transports == ("stdio",)
        for op in OPERATIONS.values()
        if op.domain == "govern"
    )


@pytest.mark.parametrize(
    ("field_id", "stored_value", "display_value"),
    [
        (
            "evidence",
            "https://review-user@example.org/report",
            "https://__DATAIKU_REDACTED__@example.org/report",
        ),
        ("token", 2400, "__DATAIKU_REDACTED__"),
    ],
)
def test_govern_artifact_field_merge_uses_real_sdk_and_preserves_definition(
    monkeypatch,
    field_id,
    stored_value,
    display_value,
):
    monkeypatch.setattr(stdio, "_current_instance", _instance("govern"))
    client = dataikuapi.GovernClient("https://govern.example", api_key="placeholder")
    state = {
        "id": "ar.example",
        "name": "Artifact",
        "fields": {field_id: stored_value},
        "workflow": {"state": "preserved"},
    }
    calls = []
    owner_thread = threading.get_ident()

    def perform(method, path, **kwargs):
        assert threading.get_ident() != owner_thread
        calls.append((method, path, copy.deepcopy(kwargs)))
        if method == "PUT":
            state.clear()
            state.update(copy.deepcopy(kwargs["body"]))
        if path == "/instance-info":
            return {"nodeType": "GOVERN"}
        return {"artifact": copy.deepcopy(state)}

    monkeypatch.setattr(client, "_perform_json", perform)
    monkeypatch.setattr(govern, "get_govern_client", lambda: client)
    read = asyncio.run(
        _call(
            "run_read_operation",
            operation_id="govern.get_artifact",
            arguments={"artifact_id": "ar.example"},
        )
    )
    definition = read["result"]
    assert definition["fields"][field_id] == display_value
    definition["name"] = "Edited"

    async def replace_from_read():
        async with Client(mcp) as session:
            return await session.call_tool(
                "run_write_operation",
                {
                    "operation_id": "govern.update_artifact",
                    "arguments": {
                        "artifact_id": "ar.example",
                        "definition": definition,
                    },
                },
                raise_on_error=False,
            )

    rejected = asyncio.run(replace_from_read())
    assert rejected.is_error
    assert "redacted result placeholders" in rejected.content[0].text
    assert [(method, path) for method, path, _ in calls] == [
        ("GET", "/artifact/ar.example")
    ]
    calls.clear()
    state["password"] = SECRET
    result = asyncio.run(
        _call(
            "run_write_operation",
            operation_id="govern.update_artifact_fields",
            arguments={"artifact_id": "ar.example", "fields": {"new": {"value": 0}}},
        )
    )
    assert state["fields"] == {field_id: stored_value, "new": {"value": 0}}
    assert state["workflow"] == {"state": "preserved"}
    assert state["password"] == SECRET
    assert SECRET not in json.dumps(result)
    assert result["result"]["fields"][field_id] == display_value
    assert [(method, path) for method, path, _ in calls] == [
        ("GET", "/instance-info"),
        ("GET", "/artifact/ar.example"),
        ("PUT", "/artifact/ar.example"),
        ("GET", "/artifact/ar.example"),
    ]


@pytest.mark.parametrize(
    ("arguments", "path", "statuses"),
    [
        ({}, "/blueprint/bp.example/versions", ["ACTIVE"]),
        (
            {"include_drafts": True},
            "/admin/blueprint/bp.example/versions",
            ["DRAFT", "ACTIVE"],
        ),
    ],
)
def test_govern_list_blueprint_versions_finds_drafts_only_with_designer_listing(
    monkeypatch, arguments, path, statuses
):
    monkeypatch.setattr(stdio, "_current_instance", _instance("govern"))
    client = dataikuapi.GovernClient("https://govern.example", api_key="placeholder")

    def version(version_id, status):
        return {
            "blueprintVersion": {
                "id": {"blueprintId": "bp.example", "versionId": version_id}
            },
            "blueprintVersionTrace": {"status": status},
        }

    versions = {
        "/blueprint/bp.example/versions": [version("bv.live", "ACTIVE")],
        "/admin/blueprint/bp.example/versions": [
            version("bv.draft", "DRAFT"),
            version("bv.live", "ACTIVE"),
        ],
    }
    calls = []

    def perform(method, called_path, **kwargs):
        calls.append((method, called_path))
        return copy.deepcopy(versions[called_path])

    monkeypatch.setattr(client, "_perform_json", perform)
    monkeypatch.setattr(govern, "get_govern_client", lambda: client)
    result = asyncio.run(
        _call(
            "run_read_operation",
            operation_id="govern.list_blueprint_versions",
            arguments={"blueprint_id": "bp.example", **arguments},
        )
    )
    assert calls == [("GET", path)]
    assert [
        item["blueprintVersionTrace"]["status"] for item in result["result"]
    ] == statuses


def test_govern_decision_defaults_do_not_send_notifications(monkeypatch):
    monkeypatch.setattr(stdio, "_current_instance", _instance("govern"))
    captured = {}
    signoff = SimpleNamespace(
        update_status=lambda *a, **k: captured.update(k),
        get_definition=lambda: SimpleNamespace(
            get_raw=lambda: {"status": "WAITING_FOR_APPROVAL"}
        ),
    )
    monkeypatch.setattr(
        govern,
        "get_govern_client",
        lambda: SimpleNamespace(
            get_instance_info=lambda: SimpleNamespace(raw={"nodeType": "GOVERN"}),
            get_artifact=lambda _: SimpleNamespace(get_signoff=lambda _: signoff),
        ),
    )
    asyncio.run(
        _call(
            "run_write_operation",
            operation_id="govern.update_signoff_status",
            arguments={
                "artifact_id": "ar.example",
                "step_id": "review",
                "status": "WAITING_FOR_APPROVAL",
            },
        )
    )
    assert captured["users_to_notify"] == []
    assert captured["reload_conf_for_reset"] is False


def test_govern_time_series_destructive_intent_and_upsert_default(monkeypatch):
    operation = OPERATIONS["govern.delete_time_series_values"]
    with pytest.raises(ValueError):
        operation.validate({"time_series_id": "ts.example"})
    operation.validate({"time_series_id": "ts.example", "delete_all": True})
    operation.validate({"time_series_id": "ts.example", "min_timestamp": 10})
    with pytest.raises(ValueError):
        operation.validate(
            {"time_series_id": "ts.example", "min_timestamp": 10, "max_timestamp": 5}
        )
    monkeypatch.setattr(stdio, "_current_instance", _instance("govern"))
    captured = {}
    series = SimpleNamespace(
        push_values=lambda values, **kwargs: captured.update(kwargs)
    )
    monkeypatch.setattr(
        govern,
        "get_govern_client",
        lambda: SimpleNamespace(
            get_instance_info=lambda: SimpleNamespace(raw={"nodeType": "GOVERN"}),
            get_time_series=lambda _: series,
        ),
    )
    asyncio.run(
        _call(
            "run_write_operation",
            operation_id="govern.push_time_series_values",
            arguments={
                "time_series_id": "ts.example",
                "datapoints": [{"timestamp": 1, "value": 2}],
            },
        )
    )
    assert captured["upsert"] is False


@pytest.mark.parametrize("include_capabilities", [False, True])
def test_govern_licensing_returns_only_summary(monkeypatch, include_capabilities):
    status = {
        "base": {
            "userProfiles": ["GOVERNANCE_MANAGER"],
            "expiresOn": 0,
            "licenseContent": SECRET,
        },
        "limits": {
            "profileLimits": {
                "GOVERNANCE_MANAGER": {
                    "licensed": {"licensedLimit": 5, "mayAdmin": False},
                    "directCount": 2,
                }
            }
        },
    }
    monkeypatch.setattr(stdio, "_current_instance", _instance("govern"))
    monkeypatch.setattr(
        govern,
        "get_govern_client",
        lambda: SimpleNamespace(get_licensing_status=lambda: status),
    )
    result = asyncio.run(
        _call(
            "run_read_operation",
            operation_id="govern.get_licensing_status",
            arguments={"include_profile_capabilities": True}
            if include_capabilities
            else {},
        )
    )["result"]
    (row,) = result["profiles"]
    assert (row["profile"], row["licensed_limit"], row["direct_count"]) == (
        "GOVERNANCE_MANAGER",
        5,
        2,
    )
    assert row.get("capabilities") == (
        {"mayAdmin": False} if include_capabilities else None
    )
    assert SECRET not in json.dumps(result)


def test_search_returns_all_operations_without_increasing_tool_catalog(monkeypatch):
    monkeypatch.setattr(stdio, "_current_instance", _instance("govern"))
    found = asyncio.run(_call("search_operations", domain="govern"))
    assert found["total"] == len(EXPECTED_GOVERN_IDS)
    assert len({item["operation_id"] for item in found["operations"]}) == len(
        EXPECTED_GOVERN_IDS
    )


def _govern_failure(monkeypatch, client, operation_id, arguments, tool):
    monkeypatch.setattr(stdio, "_current_instance", _instance("govern"))
    monkeypatch.setattr(govern, "get_govern_client", lambda: client)

    async def run():
        async with Client(mcp) as mcp_client:
            result = await mcp_client.call_tool(
                tool,
                {"operation_id": operation_id, "arguments": arguments},
                raise_on_error=False,
            )
            assert result.is_error
            return result.content[0].text

    return asyncio.run(run())


def test_govern_not_found_reports_reason_without_echoing_id_or_retrying(monkeypatch):
    calls = []

    def fail():
        calls.append(1)
        raise DataikuException(
            "com.dataiku.dip.server.controllers.NotFoundException: Artifact not found: ar.16"
        )

    text = _govern_failure(
        monkeypatch,
        SimpleNamespace(get_instance_info=fail),
        "govern.get_instance_info",
        {},
        "run_read_operation",
    )
    assert "Govern could not find the requested object" in text
    assert "ar.16" not in text
    assert "NotFoundException" not in text
    assert "Re-read" not in text
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("detail", "expected"),
    [
        (
            "The sign-off must be waiting for feedback",
            "The sign-off must be waiting for feedback",
        ),
        (
            "The sign-off must not be past waiting for feedback to delegate to a new user",
            "The sign-off must not be past waiting for feedback to delegate to a new user",
        ),
        (
            "The sign-off must not be past waiting for approval to delegate to a new user",
            "The sign-off must not be past waiting for approval to delegate to a new user",
        ),
        (
            f'You cannot set steps as finished if the corresponding final approval is mandatory but its status is not "Approved". Unvalidated Step Ids : [{SECRET}]',
            "A mandatory sign-off must be approved before its workflow step can be marked finished or skipped.",
        ),
        (
            f'You cannot have newly skipped steps if the corresponding final approval is mandatory but its status is not "Approved". Unvalidated Step Ids : [{SECRET}]',
            "A mandatory sign-off must be approved before its workflow step can be marked finished or skipped.",
        ),
        (
            f"View Component label is required in blueprint version: {{blueprintId: bp.test, versionId: {SECRET}}}",
            "A view component needs a non-empty label.",
        ),
        (
            f"Param label in ActionViewComponent is required in blueprint version `{{blueprintId: bp.test, versionId: bv.v1}}` and action id: {SECRET}",
            "An action view component needs a non-empty actionButtonLabel.",
        ),
        (
            f"A sign-off already exists for id {SECRET}",
            "A sign-off already exists. Read the existing sign-off for this step.",
        ),
        (
            f"This blueprint version has existing artifacts attached to it: {SECRET}",
            "This blueprint version has attached artifacts. Saving it requires a decision about migrating them.",
        ),
        (
            f"The sign-off must be waiting for feedback: {SECRET}",
            "Govern could not complete the request. Check the object, permissions and workflow state.",
        ),
    ],
)
def test_govern_validation_refusals_expose_only_the_known_reason(detail, expected):
    error = DataikuException(
        f"com.dataiku.gh.core.services.validation.errors.ValidationException: {detail}"
    )
    assert govern.govern_error_text(error) == expected


@pytest.mark.parametrize(
    ("detail", "expected"),
    [
        (
            "Your license does not allow you to use the Govern Blueprint Designer",
            "Your license does not allow you to use the Govern Blueprint Designer",
        ),
        (
            f"Your license does not allow you to govern item `{SECRET}`",
            "Govern could not complete the request. Check the object, permissions and workflow state.",
        ),
    ],
)
def test_govern_license_refusals_expose_only_the_fixed_texts(detail, expected):
    error = DataikuException(
        "com.dataiku.dip.server.services.licensing."
        f"LimitsStatusComputer$LicenseLimitException: {detail}"
    )
    assert govern.govern_error_text(error) == expected


def test_govern_backend_failure_hides_sensitive_message(monkeypatch):
    def fail():
        raise DataikuException(f"Backend diagnostic: {SECRET}")

    text = _govern_failure(
        monkeypatch,
        SimpleNamespace(get_instance_info=fail),
        "govern.get_instance_info",
        {},
        "run_read_operation",
    )
    assert SECRET not in text
    assert "Backend diagnostic" not in text


def test_govern_locked_artifact_reports_reason_and_asks_to_reread(monkeypatch):
    class Artifact:
        def delete(self):
            raise DataikuException(
                "com.dataiku.gh.core.services.validation.errors.ValidationException: "
                "Artifact is locked"
            )

    text = _govern_failure(
        monkeypatch,
        SimpleNamespace(
            get_instance_info=lambda: SimpleNamespace(raw={"nodeType": "GOVERN"}),
            get_artifact=lambda artifact_id: Artifact(),
        ),
        "govern.delete_artifact",
        {"artifact_id": "ar.1"},
        "run_write_operation",
    )
    assert "Govern request failed: Artifact is locked" in text
    assert "Re-read the affected object before retrying" in text


def test_govern_transport_failure_hides_the_requests_message(monkeypatch):
    class Artifact:
        def delete(self):
            raise InvalidHeader(f"Invalid header value: '{SECRET}\\n'")

    text = _govern_failure(
        monkeypatch,
        SimpleNamespace(
            get_instance_info=lambda: SimpleNamespace(raw={"nodeType": "GOVERN"}),
            get_artifact=lambda artifact_id: Artifact(),
        ),
        "govern.delete_artifact",
        {"artifact_id": "ar.1"},
        "run_write_operation",
    )
    assert SECRET not in text
    assert "Govern request failed: InvalidHeader" in text
    assert "Re-read the affected object before retrying" in text


def test_govern_empty_response_reports_a_possible_missing_object(monkeypatch):
    class Role:
        def get_definition(self):
            raise JSONDecodeError("Expecting value", "", 0)

    text = _govern_failure(
        monkeypatch,
        SimpleNamespace(
            get_roles_permissions_handler=lambda: SimpleNamespace(
                get_role=lambda role_id: Role()
            )
        ),
        "govern.get_role",
        {"role_id": "ro.missing"},
        "run_read_operation",
    )
    assert (
        "Govern request failed: Govern returned an empty or non-JSON response" in text
    )
    assert "The object may not exist" in text
    assert "Re-read the affected object" not in text


def test_govern_catalog_covers_expected_actions_without_new_mcp_tools():
    ids = {
        op.operation_id.split(".", 1)[1]
        for op in OPERATIONS.values()
        if op.domain == "govern"
    }
    assert ids == EXPECTED_GOVERN_IDS
    # tests/test_tool_surface.py pins the registered tool set.
    tools = asyncio.run(mcp.list_tools())
    assert not any(
        tool.name == "govern" or "mira" in tool.name or "deployer" in tool.name
        for tool in tools
    )
    assert not any(
        "mira" in op.operation_id or "MIRA" in op.description
        for op in OPERATIONS.values()
    )


def test_describe_blueprint_permissions_uses_govern_record_shape(monkeypatch):
    # Both a nested permissions wrapper and an empty object pass the outer
    # dict validator, but neither teaches callers the Govern permission model.
    monkeypatch.setattr(stdio, "_current_instance", _instance("govern"))
    description = asyncio.run(
        _call("describe_operation", operation_id="govern.create_blueprint_permissions")
    )
    record = description["example_arguments"]["blueprint_permissions"]
    assert record["blueprintId"]
    assert "artifactPermissionsItem" in record["everyonePermissions"]
    assert record["rolePermissions"]
    assert "permissions" not in record


def test_describe_gate_distinguishes_feedback_groups_from_approvers(monkeypatch):
    monkeypatch.setattr(stdio, "_current_instance", _instance("govern"))
    description = asyncio.run(
        _call("describe_operation", operation_id="govern.create_signoff_configuration")
    )
    gate = description["example_arguments"]["configuration"]
    group = gate["feedbackUsersGroups"][0]
    assert group["id"] and group["title"]
    assert group["users"][0]["usersContainer"]["login"]
    assert gate["approvers"][0]["usersContainer"]["roleId"]
    assert "id" not in gate


def test_govern_adapter_uses_only_public_sdk_methods():
    import ast
    import inspect

    for node in ast.walk(ast.parse(inspect.getsource(govern))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert not node.func.attr.startswith("_perform")
            assert node.func.attr not in {"request", "urlopen"}


def test_govern_write_checks_match_catalog_effects(monkeypatch):
    async def capture_execution_mode(operation, *, write=False):
        return write

    monkeypatch.setattr(govern, "_execute", capture_execution_mode)

    async def check_catalog():
        for op in OPERATIONS.values():
            if op.domain == "govern":
                write = await op.handler(**op.validate(op.example))
                assert write == (op.effect == "write"), op.operation_id

    asyncio.run(check_catalog())


def test_wrong_node_refuses_write_before_artifact_lookup(monkeypatch):
    client = SimpleNamespace(
        get_instance_info=lambda: SimpleNamespace(raw={"nodeType": "DESIGN"})
    )
    text = _govern_failure(
        monkeypatch,
        client,
        "govern.delete_artifact",
        {"artifact_id": "ar.test"},
        "run_write_operation",
    )
    assert "did not report a GOVERN node" in text
    assert "may have reached" not in text


def test_create_artifact_example_reaches_sdk(monkeypatch):
    operation = OPERATIONS["govern.create_artifact"]
    calls = []

    def create(definition):
        calls.append(definition)
        return SimpleNamespace(
            get_definition=lambda: SimpleNamespace(get_raw=lambda: definition)
        )

    client = SimpleNamespace(
        get_instance_info=lambda: SimpleNamespace(raw={"nodeType": "GOVERN"}),
        create_artifact=create,
    )
    monkeypatch.setattr(govern, "get_govern_client", lambda: client)
    with pytest.raises(ValueError):
        operation.validate({})
    args = operation.validate(operation.example)
    assert asyncio.run(operation.handler(**args))["name"] == args["name"]
    assert len(calls) == 1


def test_scoped_step_updates_only_selected_step_and_reports_signoff(monkeypatch):
    client = dataikuapi.GovernClient("https://govern.example", api_key="placeholder")
    state = {
        "workflow": {
            "steps": {
                "review": {"status": "NOT_STARTED"},
                "later": {"status": "NOT_STARTED"},
            }
        },
        "fields": {"evidence": 5},
    }

    def perform(method, path, **kwargs):
        if path == "/instance-info":
            return {"nodeType": "GOVERN"}
        if path.endswith("/signoffs"):
            return [{"signoffId": {"stepId": "review"}, "status": "NOT_STARTED"}]
        assert path == "/artifact/ar.test"
        if method == "PUT":
            state.update(copy.deepcopy(kwargs["body"]))
        return {"artifact": copy.deepcopy(state)}

    monkeypatch.setattr(client, "_perform_json", perform)
    monkeypatch.setattr(govern, "get_govern_client", lambda: client)
    op = OPERATIONS["govern.set_artifact_step_status"]
    args = {"artifact_id": "ar.test", "step_id": "review", "status": "ONGOING"}
    result = asyncio.run(op.handler(**op.validate(args)))
    assert result["step"]["status"] == "ONGOING"
    assert result["signoffs"][0]["signoffId"]["stepId"] == "review"
    assert state["fields"] == {"evidence": 5}
    assert state["workflow"]["steps"]["later"]["status"] == "NOT_STARTED"
    with pytest.raises(ValueError, match="does not exist"):
        asyncio.run(op.handler(**op.validate({**args, "step_id": "missing"})))


def test_search_workflow_projection_is_compact(monkeypatch):
    raw = {
        "artifact": {
            "id": "ar.test",
            "workflow": {"steps": {"review": {"status": "ONGOING"}}},
        },
        "signoffs": [
            {
                "signoffId": {"stepId": "review"},
                "status": "NOT_STARTED",
                "configuration": {"extra": True},
            }
        ],
        "uiArtifactDetails": {"dataikuLink": "https://design.example/projects/example"},
        "blueprintVersion": {"large": True},
    }
    hit = SimpleNamespace(get_raw=lambda: raw)
    batch = SimpleNamespace(get_response_hits=lambda: [hit])
    search = SimpleNamespace(fetch_next_batch=lambda **kwargs: batch)
    monkeypatch.setattr(
        govern,
        "get_govern_client",
        lambda: SimpleNamespace(new_artifact_search_request=lambda query: search),
    )
    op = OPERATIONS["govern.search_artifacts"]
    assert asyncio.run(op.handler())["hits"] == [{"id": "ar.test"}]
    assert asyncio.run(op.handler(include_workflow=True))["hits"] == [
        {
            "id": "ar.test",
            "steps": {"review": "ONGOING"},
            "signoffs": [{"step_id": "review", "status": "NOT_STARTED"}],
            "dataiku_link": "https://design.example/projects/example",
        }
    ]


def test_directory_reads_use_public_directory_endpoints(monkeypatch):
    client = dataikuapi.GovernClient("https://govern.example", api_key="placeholder")
    records = {
        "/users": [{"login": "reviewer", "displayName": "Reviewer"}],
        "/groups": [{"name": "reviewers"}],
    }
    monkeypatch.setattr(client, "_perform_json", lambda method, path: records[path])
    monkeypatch.setattr(govern, "get_govern_client", lambda: client)
    for op, path in (("list_users", "/users"), ("list_groups", "/groups")):
        assert asyncio.run(OPERATIONS["govern." + op].handler()) == records[path]


def test_designer_read_uses_admin_version_definition(monkeypatch):
    client = dataikuapi.GovernClient("https://govern.example", api_key="placeholder")

    def perform(method, path):
        assert path == "/admin/blueprint/bp.test/version/bv.draft"
        return {
            "blueprintVersion": {"logicalHookList": ["unchanged"]},
            "blueprintVersionTrace": {"status": "DRAFT"},
        }

    monkeypatch.setattr(client, "_perform_json", perform)
    monkeypatch.setattr(govern, "get_govern_client", lambda: client)
    op = OPERATIONS["govern.get_blueprint_version"]
    result = asyncio.run(
        op.handler(
            **op.validate(
                {"blueprint_id": "bp.test", "version_id": "bv.draft", "for_edit": True}
            )
        )
    )
    assert result == {
        "definition": {"logicalHookList": ["unchanged"]},
        "trace": {"status": "DRAFT"},
    }


def _designer_client(monkeypatch, stored):
    """A Govern client whose designer version holds `stored`; records the PUT body."""
    client = dataikuapi.GovernClient("https://govern.example", api_key="placeholder")
    saved = {}

    def perform(method, path, params=None, body=None):
        assert path == "/admin/blueprint/bp.test/version/bv.v1"
        if method == "PUT":
            saved["body"] = copy.deepcopy(body)
            return {"blueprintVersion": body}
        return {
            "blueprintVersion": copy.deepcopy(stored),
            "blueprintVersionTrace": {"status": "ACTIVE"},
        }

    monkeypatch.setattr(client, "_perform_json", perform)
    monkeypatch.setattr(govern, "get_govern_client", lambda: client)
    monkeypatch.setattr(govern, "verified_govern_info", lambda client: {})
    return saved


_WITH_CONDITIONS = {
    "id": {"blueprintId": "bp.test", "versionId": "bv.v1"},
    "fieldDefinitions": {"a": {"fieldType": "TEXT"}, "b": {"fieldType": "TEXT"}},
    "logicalHookList": [{"name": "h"}],
    "uiDefinition": {
        "views": {
            "v": {
                "viewComponent": {
                    "type": "text-field",
                    "fieldId": "a",
                    "visibilityCondition": {"negateCondition": True, "x": 1},
                }
            },
            "w": {
                "viewComponent": {
                    "type": "text-field",
                    "fieldId": "b",
                    "visibilityCondition": {"negateCondition": False, "x": 2},
                }
            },
        }
    },
}


def _run_update(arguments):
    op = OPERATIONS["govern.update_blueprint_version"]
    return asyncio.run(op.handler(**op.validate(arguments)))


def _runtime_view(definition):
    """What the runtime read returns: the same definition without any condition."""
    stripped = copy.deepcopy(definition)
    for view in stripped["uiDefinition"]["views"].values():
        view["viewComponent"].pop("visibilityCondition", None)
    return stripped


def test_update_refuses_runtime_read_that_drops_conditions(monkeypatch):
    saved = _designer_client(monkeypatch, _WITH_CONDITIONS)
    with pytest.raises(Exception) as excinfo:
        _run_update(
            {
                "blueprint_id": "bp.test",
                "version_id": "bv.v1",
                "definition": _runtime_view(_WITH_CONDITIONS),
            }
        )
    assert "visibility_conditions: 2 -> 0" in str(excinfo.value)
    assert "for_edit=true" in str(excinfo.value)
    assert "body" not in saved


def test_update_refuses_a_dropped_field_unless_allowed(monkeypatch):
    smaller = copy.deepcopy(_WITH_CONDITIONS)
    del smaller["fieldDefinitions"]["b"]
    saved = _designer_client(monkeypatch, _WITH_CONDITIONS)
    with pytest.raises(Exception) as excinfo:
        _run_update(
            {"blueprint_id": "bp.test", "version_id": "bv.v1", "definition": smaller}
        )
    assert "fields: 2 -> 1" in str(excinfo.value)
    assert "body" not in saved
    _run_update(
        {
            "blueprint_id": "bp.test",
            "version_id": "bv.v1",
            "definition": smaller,
            "allowed_removals": ["fields"],
        }
    )
    assert "b" not in saved["body"]["fieldDefinitions"]


def test_update_keeps_working_for_an_edit_that_removes_nothing(monkeypatch):
    edited = copy.deepcopy(_WITH_CONDITIONS)
    edited["fieldDefinitions"]["c"] = {"fieldType": "TEXT"}
    saved = _designer_client(monkeypatch, _WITH_CONDITIONS)
    _run_update(
        {"blueprint_id": "bp.test", "version_id": "bv.v1", "definition": edited}
    )
    assert "c" in saved["body"]["fieldDefinitions"]
    assert govern._count_conditions(saved["body"]) == (2, 1)


def test_blueprint_version_read_defaults_to_designer(monkeypatch):
    client = dataikuapi.GovernClient("https://govern.example", api_key="placeholder")
    paths = []

    def perform(method, path):
        paths.append(path)
        return {
            "blueprintVersion": {"logicalHookList": []},
            "blueprintVersionTrace": {"status": "ACTIVE"},
        }

    monkeypatch.setattr(client, "_perform_json", perform)
    monkeypatch.setattr(govern, "get_govern_client", lambda: client)
    op = OPERATIONS["govern.get_blueprint_version"]
    result = asyncio.run(
        op.handler(**op.validate({"blueprint_id": "bp.test", "version_id": "bv.v1"}))
    )
    assert set(paths) == {"/admin/blueprint/bp.test/version/bv.v1"}
    assert "warning" not in result


def test_update_names_the_kind_to_allow_for_a_dropped_negation(monkeypatch):
    flipped = copy.deepcopy(_WITH_CONDITIONS)
    condition = flipped["uiDefinition"]["views"]["v"]["viewComponent"]
    condition["visibilityCondition"]["negateCondition"] = False
    saved = _designer_client(monkeypatch, _WITH_CONDITIONS)
    with pytest.raises(Exception) as excinfo:
        _run_update(
            {"blueprint_id": "bp.test", "version_id": "bv.v1", "definition": flipped}
        )
    assert "negated_conditions: 1 -> 0" in str(excinfo.value)
    assert "allowed_removals with: visibility_conditions." in str(excinfo.value)
    assert "body" not in saved
    _run_update(
        {
            "blueprint_id": "bp.test",
            "version_id": "bv.v1",
            "definition": flipped,
            "allowed_removals": ["visibility_conditions"],
        }
    )
    assert govern._count_conditions(saved["body"]) == (2, 0)


def test_runtime_blueprint_version_read_carries_a_warning(monkeypatch):
    client = dataikuapi.GovernClient("https://govern.example", api_key="placeholder")
    paths = []

    def perform(method, path):
        paths.append(path)
        return {
            "blueprintVersion": {"logicalHookList": []},
            "blueprintVersionTrace": {"status": "ACTIVE"},
        }

    monkeypatch.setattr(client, "_perform_json", perform)
    monkeypatch.setattr(govern, "get_govern_client", lambda: client)
    op = OPERATIONS["govern.get_blueprint_version"]
    result = asyncio.run(
        op.handler(
            **op.validate(
                {"blueprint_id": "bp.test", "version_id": "bv.v1", "for_edit": False}
            )
        )
    )
    assert set(paths) == {"/blueprint/bp.test/version/bv.v1"}
    assert result["read"] == "runtime"
    assert "visibility conditions are omitted" in result["warning"]


@pytest.mark.parametrize("failure_stage", ["construction", "verification", "request"])
def test_tls_errors_propagate_unchanged(monkeypatch, failure_stage):
    from requests.exceptions import SSLError

    error = SSLError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate has expired")

    def fail(*args):
        raise error

    client = SimpleNamespace(get_auth_info=fail)
    monkeypatch.setattr(
        govern,
        "get_govern_client",
        fail if failure_stage == "construction" else lambda: client,
    )
    monkeypatch.setattr(
        govern,
        "verified_govern_info",
        fail if failure_stage == "verification" else lambda client: {},
    )
    with pytest.raises(SSLError) as caught:
        asyncio.run(govern._execute(lambda client: client.get_auth_info(), write=True))
    assert caught.value is error
