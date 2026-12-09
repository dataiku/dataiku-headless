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

"""Code mode finds registered work and runs each nested call as the caller."""

import asyncio
import json
from pathlib import Path
import re
from types import SimpleNamespace

from dataikuapi.dss.projectdeployer import DSSProjectDeployer
from fastmcp import Client, Context, FastMCP
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import McpError
import pytest

from dataiku_mcp import code_mode, mcp, server
from dataiku_mcp.config import http, request, stdio
from dataiku_mcp.operations.handlers import deployer, govern
from tests.test_deployer import Backend
from tests.test_instance_policy import _instance
from tests.test_operations import _http_setup

pytestmark = pytest.mark.anyio
ROOT = Path(__file__).parents[1]
WRITE = {"access": "write"}
RERUN = 'Re-run this script with execute(..., access="write").'


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def registry(monkeypatch):
    monkeypatch.setattr(stdio, "_current_instance", _instance("design"))
    app = FastMCP("test", middleware=[server.RequestContextMiddleware()])
    code_mode.add_code_mode(app)
    for tool in await mcp.list_tools():
        app.add_tool(tool)
    async with Client(app) as client:
        yield client


async def _search(client, query, **arguments) -> str:
    result = await client.call_tool("search", {"query": query, **arguments})
    return result.content[0].text


async def _run(client, code, access="read", **arguments):
    arguments |= {"code": code, "access": access}
    return await client.call_tool("execute", arguments, raise_on_error=False)


async def _error(client, code, access="read", **arguments) -> str:
    result = await _run(client, code, access, **arguments)
    assert result.is_error
    return result.content[0].text


@pytest.fixture
async def synthetic():
    app = FastMCP("synthetic")
    code_mode.add_code_mode(app)
    state = SimpleNamespace(calls=[], started=asyncio.Event())

    @app.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
    def get_dataset_metrics(refresh: bool = True) -> str:
        state.calls.append(refresh)
        return '{"columns": ["label"], "rows": [["private-value"]]}'

    @app.tool(annotations={"readOnlyHint": False, "destructiveHint": True})
    def build_datasets(fail: bool = False) -> str:
        if fail:
            raise ToolError("Build request lost its connection.")
        return '{"status": "build_poll_failed", "hint": "Inspect recent jobs."}'

    @app.tool
    async def pending(ctx: Context) -> str:
        state.request_id = ctx.request_context.request_id
        state.started.set()
        await asyncio.Event().wait()

    async with Client(app) as client:
        state.client = client
        yield state


async def test_read_access_admits_reads_and_decodes_tables(synthetic):
    client = synthetic.client
    for refresh in ("", "{'refresh': 0}"):
        denied = await _error(
            client, f"await call_tool('get_dataset_metrics', {refresh})"
        )
        assert f"get_dataset_metrics writes. {RERUN}" in denied
    stored = "return await call_tool('get_dataset_metrics', {'refresh': False})"
    result = await _run(client, stored)
    assert json.loads(result.content[0].text) == [{"label": "private-value"}]
    assert synthetic.calls == [False]


@pytest.mark.parametrize(
    ("code", "text"),
    [("return []", "[]"), ("return ()", "[]"), ("return None", "null")],
)
async def test_empty_script_results_are_visible(synthetic, code, text):
    result = await _run(synthetic.client, code)
    assert [item.text for item in result.content] == [text]


async def test_errors_guide_recovery_without_leaking_values(synthetic, capfd):
    client = synthetic.client
    write = "await call_tool('get_dataset_metrics')"
    unknown = "await call_tool('get_dataset_metric')"
    for code, message in [
        (unknown, "Did you mean get_dataset_metrics?"),
        (
            "await call_tool('get_dataset_metrics', {'refresh': [1]})",
            "refresh: bool = True",
        ),
        (write + "\n" + unknown, "calls: get_dataset_metrics."),
        ("for i in range(201):\n    " + write, "limit of 200 tool"),
        ("await call_tool('switch_instance')", "cannot call switch_instance"),
        ("await call_tool('execute')", "cannot call execute"),
        ("await call_tool('search')", "Call Dataiku search directly"),
    ]:
        assert message in await _error(client, code, **WRITE)
    assert synthetic.calls.count(True) == 201

    code = "r = await call_tool('get_dataset_metrics', {'refresh': False})\nreturn r[0]['missing']"
    detail = await _error(client, code)
    assert "KeyError. Re-run only the affected read." in detail
    assert "row keys: ['label']" in detail
    assert "private-value" not in detail

    assert (await _run(client, "print('marker')")).content[0].text == "marker\n"
    assert "marker" not in capfd.readouterr().out
    bounded = await _run(client, "return 'x' * 20001")
    assert bounded.data["truncated"] is True
    assert bounded.data["size"] == 20001
    assert bounded.data["preview"] == "x" * 2000


async def test_failed_scripts_guide_recovery_after_writes(synthetic):
    client = synthetic.client
    result = await _run(client, "return await call_tool('build_datasets')", **WRITE)
    assert json.loads(result.content[0].text) == {
        "status": "build_poll_failed",
        "hint": "Inspect recent jobs.",
    }

    completed = await _error(
        client,
        "job = await call_tool('build_datasets')\nreturn job['job_id']",
        **WRITE,
    )
    assert "KeyError" in completed
    assert "top-level keys: ['status', 'hint']" in completed
    assert "Completed write calls: build_datasets." in completed
    assert "Inspect state before retrying." in completed
    assert "Re-run only the affected read" not in completed

    unknown = await _error(
        client,
        """
rows = await call_tool("get_dataset_metrics", {"refresh": False})
try:
    await call_tool("build_datasets", {"fail": True})
except Exception:
    pass
return rows[0]["missing"]
""",
        **WRITE,
    )
    assert "KeyError" in unknown
    assert "Write outcomes unknown: build_datasets." in unknown
    assert "Inspect state before retrying." in unknown
    assert "Re-run only the affected read" not in unknown


@pytest.mark.parametrize("interrupt", ["cancel", "timeout"])
async def test_interrupted_script_stops_before_next_call(
    synthetic, monkeypatch, interrupt
):
    if interrupt == "timeout":
        monkeypatch.setattr(code_mode, "SCRIPT_TIMEOUT_SECONDS", 0.3)
    client = synthetic.client
    code = "await call_tool('pending')\nawait call_tool('get_dataset_metrics')"
    task = asyncio.create_task(_run(client, code, **WRITE))
    await asyncio.wait_for(synthetic.started.wait(), 2)
    if interrupt == "cancel":
        await client.cancel(synthetic.request_id)
        with pytest.raises(McpError, match="[Cc]ancel"):
            await task
    else:
        message = (await task).content[0].text
        assert "timed out" in message and "Write outcomes unknown: pending" in message
    assert synthetic.calls == []


async def test_search_labels_every_registered_effect(registry):
    # Reviewed against the handlers, including reads with side effects such as
    # metric recomputation and macro-result cleanup.
    writes = """
        create_api_service create_api_service_package create_code_env create_group
        create_managed_folder create_project create_project_folder create_upload_dataset
        create_user ensure_plugin_code_env get_dataset_metrics install_plugin
        move_project_to_folder start_cobuild_conversation switch_instance
    """.split()
    destructive = """
        abort_job abort_macro_run answer_cobuild_confirmation answer_cobuild_question
        build_datasets configure_instance create_project_bundle delete_code_env
        delete_group delete_instance delete_plugin delete_project_folder delete_user
        export_dataset get_macro_result publish_api_service_package publish_project_bundle
        run_macro run_recipe run_scenario run_write_operation send_cobuild_message
        set_container_exec_config set_project_variables update_api_service update_code_env
        update_group update_plugin update_project_settings update_user
        upload_file_to_managed_folder write_project_library_file
    """.split()
    expected = {tool.name: "read" for tool in await mcp.list_tools()}
    expected |= dict.fromkeys(writes, "write") | dict.fromkeys(
        destructive, "destructive"
    )
    text = await _search(registry, " ".join(expected), limit=len(expected))
    labels = dict(re.findall(r"^(\w+)\(.*  # (\w+)", text, re.M))
    assert labels == expected
    assert "(read with refresh=False)" in text
    assert "columns: [{name, type, meaning, comment}]" in text
    assert "metric_ids: str | None = None" in text
    guidance = re.search(r"^ +metric_ids: JSON array of ids.*$", text, re.M)
    assert "pass a JSON string" in guidance.group()


async def test_documented_call_tool_names_exist():
    names = {tool.name for tool in await mcp.list_tools()}
    calls = re.compile(r"""\bcall_tool\(\s*["']([^"']+)["']""")
    for doc in [
        ROOT / "README.md",
        *ROOT.glob("docs/**/*.md"),
        *ROOT.glob("skills/**/*.md"),
    ]:
        assert set(calls.findall(doc.read_text())) <= names, doc


@pytest.mark.parametrize("transport", ["stdio", "http"])
async def test_execute_selects_instance_only_after_argument_validation(
    monkeypatch, registry, transport
):
    profiles = {kind: _instance(kind) for kind in ("design", "automation")}
    if transport == "http":
        _http_setup(monkeypatch)
        selections = {"issuer": {"alice": "design"}}
        monkeypatch.setattr(
            http, "get_instances_and_selections", lambda: (profiles, selections)
        )
        monkeypatch.setattr(
            http,
            "set_user_selection",
            lambda iss, sub, name: selections[iss].update({sub: name}),
        )
    else:
        monkeypatch.setattr(stdio, "get_instances", lambda: profiles)

    code = "return [row['name'] for row in await call_tool('list_instances') if row['active']]"
    for args, message in [
        ({"code": code, "instance": "automation"}, "access"),
        ({"code": code, "access": "bogus", "instance": "automation"}, "access"),
        ({"code": [], "access": "read", "instance": "automation"}, "code"),
        ({"code": code, "access": "read", "instance": ["automation"]}, "string"),
        (
            {"code": code, "access": "read", "instance": "missing"},
            "Unknown instance 'missing'",
        ),
    ]:
        result = await registry.call_tool("execute", args, raise_on_error=False)
        assert result.is_error and message in result.content[0].text
        current = await _run(registry, code)
        assert json.loads(current.content[0].text) == ["design"]

    switched = await _run(registry, code, instance="automation")
    assert json.loads(switched.content[0].text) == ["automation"]
    current = await _run(registry, code)
    assert json.loads(current.content[0].text) == ["automation"]


async def test_deployer_write_uses_the_callers_pinned_instance(monkeypatch, registry):
    exchanges = _http_setup(monkeypatch)
    profiles = {kind: _instance(kind) for kind in ("deployer", "design")}
    selections = {"issuer": {"alice": "design"}}
    monkeypatch.setattr(
        http, "get_instances_and_selections", lambda: (profiles, selections)
    )
    monkeypatch.setattr(
        http,
        "set_user_selection",
        lambda iss, sub, name: selections[iss].update({sub: name}),
    )
    backend = Backend("project")

    def get_client():
        assert request.get_request_owner() == ("oidc", "issuer", "alice")
        assert request.get_http_dss_token() == "backend-token"
        assert request.get_pinned_instance().name == "deployer"
        selections["issuer"]["alice"] = "design"
        return SimpleNamespace(get_projectdeployer=lambda: DSSProjectDeployer(backend))

    monkeypatch.setattr(deployer, "get_dss_client", get_client)
    write = """
args = {"deployer_type": "project", "deployment_id": "deployment"}
run = {"operation_id": "deployer.start_update", "arguments": args}
return (await call_tool("run_write_operation", run))["result"]["future_id"]
"""
    read = 'await call_tool("run_read_operation", {"operation_id": "deployer.list_deployments", "arguments": {"deployer_type": "project"}})'
    assert RERUN in await _error(registry, write, instance="deployer")
    assert exchanges == backend.calls == []
    result = await _run(registry, read + "\n" + write, instance="deployer", **WRITE)
    assert result.content[0].text == "future"
    assert len(backend.calls) == len(exchanges) == 2


async def test_group_discovery_and_govern_read(monkeypatch, registry):
    profiles = {kind: _instance(kind) for kind in ("design", "govern")}
    monkeypatch.setattr(stdio, "get_instances", lambda: profiles)
    user = SimpleNamespace(login="analyst", display_name="Analyst")
    monkeypatch.setattr(
        govern,
        "get_govern_client",
        lambda: SimpleNamespace(list_users_info=lambda: [user]),
    )
    group, direct = (await _search(registry, "Govern users", limit=2)).split("\n\n")
    assert "search_operations" in group and "stdio" in group
    assert direct.startswith("list_users(") and "Showing 2 of " in direct
    batch = await _search(registry, "list_datasets list_recipes", limit=1)
    assert "Showing 1 of 2" in batch and "list_recipes(" not in batch
    assert "search_operations" in await _search(registry, "project-deployer", limit=1)
    leaf = await _search(registry, "deployer.start_update")
    for required in ("describe_operation", "run_write_operation", 'access="write"'):
        assert required in leaf
    assert "govern.get_artifact" in await _search(registry, "govern.get_artefact")
    assert "run_read_operation" in await _error(
        registry, 'await call_tool("govern.list_users")'
    )
    hidden = await registry.call_tool("run_read_operation", {}, raise_on_error=False)
    assert hidden.is_error and "Unknown tool" in hidden.content[0].text
    code = """
found = await call_tool("search_operations", {"domain": "govern", "query": "govern.list_users"})
op = found["operations"][0]["operation_id"]
return (await call_tool("run_read_operation", {"operation_id": op, "arguments": {}}))["result"]
"""
    assert "instance=" in await _error(registry, code)
    result = await _run(registry, code, instance="govern")
    assert json.loads(result.content[0].text) == [
        {"login": "analyst", "displayName": "Analyst"}
    ]
