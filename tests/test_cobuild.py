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

"""Cobuild's small process-local conversation contract."""

import asyncio
import inspect
import json
import threading
from types import SimpleNamespace

import pytest
import requests
from dataikuapi.dss.cobuild import CobuildAssistantResponse, CobuildConversationMode
from dataikuapi.utils import DataikuException
from dataiku_mcp.config import request
from dataiku_mcp.tools import cobuild


class Context:
    async def info(self, _message):
        pass


class Response:
    def __init__(
        self,
        message="ok",
        is_confirmation_request=False,
        is_question_request=False,
        title=None,
        predefined_answers=None,
        allow_custom_answer=None,
        allow_multiple_answers=None,
        default_answer_set=None,
    ):
        self.message = message
        self.type = (
            "delete_confirmation_request"
            if is_confirmation_request
            else "ask_question_to_user_request"
            if is_question_request
            else "assistant_message"
        )
        self.is_error = False
        self.is_confirmation_request = is_confirmation_request
        self.is_question_request = is_question_request
        self.objects_to_delete = (
            [{"id": "dataset"}] if is_confirmation_request else None
        )
        self.deletion_impacts = None
        self.title = title
        self.predefined_answers = predefined_answers
        self.allow_custom_answer = allow_custom_answer
        self.allow_multiple_answers = allow_multiple_answers
        self.default_answer_set = default_answer_set


class Conversation:
    def __init__(self, conversation_id="conversation-1"):
        self.conversation_id = conversation_id
        self.pending_confirmation = False
        self.pending_question = False
        self.send_calls = []
        self.folder_grants = []
        self.message_options = []
        self.conversation_modes = []
        self.approve_calls = []
        self.detach_calls = 0
        self.answer_calls = []
        self.question_answer_calls = []
        self.next_send = Response()
        self.next_answer = Response("confirmed")
        self.next_question_answer = Response("question answered")
        self.started = threading.Event()
        self.release = None
        self.error = None

    def list_skills(self):
        return [
            {
                "name": "PROJECT.fixture",
                "displayName": "Fixture",
                "displayDescription": "Test skill",
            }
        ]

    def send_message(
        self,
        message,
        *,
        allow_edit_project=False,
        allow_edit_managed_folder_contents=None,
        skills=None,
        intelligence_level=None,
        conversation_mode=CobuildConversationMode.BUILD,
    ):
        self.folder_grants.append(allow_edit_managed_folder_contents)
        self.message_options.append((skills, intelligence_level))
        self.conversation_modes.append(conversation_mode)
        self.send_calls.append((message, allow_edit_project))
        self.started.set()
        if self.release:
            self.release.wait(timeout=5)
        if self.error:
            raise self.error
        self.pending_confirmation = self.next_send.is_confirmation_request
        self.pending_question = self.next_send.is_question_request
        return self.next_send

    def approve_plan(
        self,
        *,
        allow_edit_project,
        allow_edit_managed_folder_contents,
        intelligence_level,
    ):
        self.approve_calls.append(allow_edit_project)
        self.started.set()
        if self.release:
            self.release.wait(timeout=5)
        return plan_response("ACTIVE", "Build the revised fixture")

    def detach_plan(self):
        self.detach_calls += 1

    def answer_confirmation(self, choice):
        if not self.pending_confirmation:
            raise ValueError("No pending confirmation")
        self.pending_confirmation = self.next_answer.is_confirmation_request
        self.pending_question = self.next_answer.is_question_request
        self.answer_calls.append(choice)
        return self.next_answer

    def answer_question(self, answers, *, rejected=False, used_custom_answer=False):
        if not self.pending_question:
            raise ValueError("No pending question")
        self.pending_confirmation = self.next_question_answer.is_confirmation_request
        self.pending_question = self.next_question_answer.is_question_request
        self.question_answer_calls.append((answers, rejected, used_custom_answer))
        return self.next_question_answer


class Client:
    def __init__(self, conversation=None):
        self.conversation = conversation or Conversation()
        self.version = "15.3.0"
        self.version_calls = 0

    def get_instance_info(self):
        assert threading.current_thread() is not threading.main_thread()
        self.version_calls += 1
        return SimpleNamespace(raw={"dssVersion": self.version})

    def get_project(self, _project_key):
        return SimpleNamespace(new_cobuild_conversation=lambda: self.conversation)


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    cobuild._conversations.clear()
    active_instance = {"name": "instance-a", "url": "https://a.example.com"}
    client = Client()
    monkeypatch.setattr(cobuild, "get_dss_client", lambda *_, **__: client)
    monkeypatch.setattr(
        request,
        "get_pinned_instance",
        lambda: SimpleNamespace(
            name=active_instance["name"], url=active_instance["url"]
        ),
    )
    yield client, active_instance
    for entry in cobuild._conversations.values():
        if entry.sdk_conversation.release:
            entry.sdk_conversation.release.set()
    cobuild._conversations.clear()


def run(coroutine):
    return asyncio.run(coroutine)


async def start():
    return json.loads(await cobuild.start_cobuild_conversation("PROJECT", Context()))


def test_conversation_cannot_be_reused_by_another_http_user(environment):
    result = run(start())
    identity = request.bind_http_identity("https://idp.example", "other-user")
    try:
        with pytest.raises(ValueError, match="belongs to another user"):
            run(send(result["conversation_id"]))
    finally:
        request.reset_http_identity(identity)


async def send(conversation_id="conversation-1", **kwargs):
    return json.loads(
        await cobuild.send_cobuild_message(
            conversation_id, "PROJECT", "do work", Context(), **kwargs
        )
    )


async def answer(turn_id, choice="APPROVE"):
    return json.loads(
        await cobuild.answer_cobuild_confirmation(
            "conversation-1", "PROJECT", turn_id, choice, Context()
        )
    )


async def answer_question(turn_id, answers, **kwargs):
    return json.loads(
        await cobuild.answer_cobuild_question(
            "conversation-1", "PROJECT", turn_id, answers, Context(), **kwargs
        )
    )


async def poll(turn_id, conversation_id="conversation-1"):
    return json.loads(
        await cobuild.get_cobuild_turn_status(
            conversation_id, "PROJECT", turn_id, Context()
        )
    )


async def wait_for_terminal(turn_id, conversation_id="conversation-1"):
    for _ in range(100):
        result = await poll(turn_id, conversation_id)
        if result["status"] not in {"queued", "in_progress"}:
            return result
        await asyncio.sleep(0.01)
    raise AssertionError("turn did not finish")


def test_edits_are_opt_in_and_tool_schema_matches(environment):
    client, _ = environment
    assert (
        inspect.signature(cobuild.send_cobuild_message)
        .parameters["allow_edit_project"]
        .default
        is False
    )

    async def scenario():
        await start()
        assert (await send())["status"] == "completed"
        assert (await send(allow_edit_project=True))["status"] == "completed"
        tool = await cobuild.mcp.get_tool("send_cobuild_message")
        assert tool.parameters["properties"]["allow_edit_project"]["default"] is False
        assert "wait_seconds" not in tool.parameters["properties"]

    run(scenario())
    assert client.conversation.send_calls == [("do work", False), ("do work", True)]


def test_plan_version_requirements_are_advertised():
    requirement = "Dataiku 14.7.5+ on the 14.7 line, 15.0.2+ on the 15.0 line, or 15.1+"

    async def scenario():
        send_tool = await cobuild.mcp.get_tool("send_cobuild_message")
        mode = send_tool.parameters["properties"]["conversation_mode"]
        assert mode["default"] == "BUILD"
        assert f"PLAN requires {requirement}" in mode["description"]
        assert requirement not in send_tool.description

        for name in ("approve_cobuild_plan", "detach_cobuild_plan"):
            tool = await cobuild.mcp.get_tool(name)
            assert f"Requires {requirement}" in tool.description

    run(scenario())


def test_folder_edit_permissions_are_scoped_to_the_requested_turn(environment):
    client, _ = environment

    async def scenario():
        await start()
        await send(allow_edit_managed_folder_contents=["folder-1"])
        await send(allow_edit_project=True)

    run(scenario())
    assert client.conversation.folder_grants == [["folder-1"], []]
    assert client.conversation.send_calls == [("do work", False), ("do work", True)]


def test_selecting_a_discovered_skill_applies_only_to_that_message(environment):
    client, _ = environment

    async def scenario():
        started = await start()
        result = json.loads(
            await cobuild.list_cobuild_skills(started["conversation_id"], "PROJECT")
        )
        skill = result["skills"][0]["name"]
        await send(skills=[skill], intelligence_level="HIGH")
        await send()

    run(scenario())
    assert client.conversation.message_options == [
        (["PROJECT.fixture"], "HIGH"),
        ([], None),
    ]


def plan_response(status, title, *, milestone_status="NOT_STARTED"):
    return CobuildAssistantResponse(
        {
            "type": "assistant_message",
            "message": title,
            "updatedPlan": {
                "id": "plan-1",
                "status": status,
                "title": title,
                "milestones": [
                    {
                        "id": "milestone-1",
                        "status": milestone_status,
                        "title": "Create a wiki article",
                        "steps": "Write the fixture.",
                    }
                ],
            },
        }
    )


@pytest.mark.parametrize(
    "version,supported",
    [
        ("14.7.2", False),
        ("14.7.4", False),
        ("14.7.5", True),
        ("14.7.8", True),
        ("15.0.0", False),
        ("15.0.1", False),
        ("15.0.2", True),
        ("15.1.0", True),
        ("15.3.0", True),
        ("15.3.0-beta7", True),
        ("16.0.0", True),
        ("", False),
        ("development", False),
    ],
)
def test_plan_support_uses_server_release_line_without_build_fallback(
    environment, version, supported
):
    client, _ = environment
    client.version = version
    client.conversation.next_send = plan_response("DRAFT", "Proposed flow")

    async def scenario():
        await start()
        result = await send(conversation_mode="PLAN")
        assert client.version_calls == 1
        if supported:
            assert result["plan"]["status"] == "DRAFT"
            assert client.conversation.conversation_modes == [
                CobuildConversationMode.PLAN
            ]
        else:
            assert result["status"] == "failed"
            assert "No plan operation was sent" in result["message"]
            assert await poll(result["turn_id"]) == result
            assert client.conversation.send_calls == []
            # A separately authorized ordinary BUILD call is still available.
            assert (await send(allow_edit_project=True))["status"] == "completed"
            assert client.version_calls == 1
            assert client.conversation.conversation_modes == [
                CobuildConversationMode.BUILD
            ]

    run(scenario())


def test_unreadable_version_blocks_plan_but_not_ordinary_build(
    environment, monkeypatch
):
    client, _ = environment

    def unavailable():
        raise PermissionError("sensitive backend details")

    monkeypatch.setattr(client, "get_instance_info", unavailable)

    async def scenario():
        await start()
        failed = await send(conversation_mode="PLAN")
        assert failed["status"] == "failed"
        assert "Cannot verify" in failed["message"]
        assert "sensitive" not in failed["message"]
        assert client.conversation.send_calls == []
        assert (await send(allow_edit_project=True))["status"] == "completed"

    run(scenario())


def test_plan_api_error_is_retained_without_retrying_in_build_mode(environment):
    client, _ = environment
    client.conversation.error = RuntimeError("Plan mode unavailable")

    async def scenario():
        await start()
        result = await send(conversation_mode="PLAN")
        assert result["status"] == "failed"
        assert await poll(result["turn_id"]) == result

    run(scenario())
    assert client.conversation.send_calls == [("do work", False)]
    assert client.conversation.conversation_modes == [CobuildConversationMode.PLAN]


@pytest.mark.parametrize("operation", ["approve", "detach"])
def test_plan_lifecycle_checks_server_support_before_sending(environment, operation):
    client, _ = environment
    client.conversation.next_send = plan_response("DRAFT", "Proposed flow")

    async def scenario():
        await start()
        draft = await send(conversation_mode="PLAN")
        client.version = "15.0.1"
        if operation == "approve":
            result = json.loads(
                await cobuild.approve_cobuild_plan(
                    "conversation-1",
                    "PROJECT",
                    draft["turn_id"],
                    allow_edit_project=True,
                )
            )
        else:
            result = json.loads(
                await cobuild.detach_cobuild_plan("conversation-1", "PROJECT")
            )
        assert result["status"] == "failed"
        assert "does not support" in result["message"]
        assert await poll(result["turn_id"]) == result

    run(scenario())
    assert client.conversation.approve_calls == []
    assert client.conversation.detach_calls == 0


@pytest.mark.parametrize(
    "grants",
    [
        {"allow_edit_project": True},
        {"allow_edit_managed_folder_contents": ["folder-1"]},
    ],
)
def test_plan_rejects_edit_grants_before_contacting_dss(environment, grants):
    client, _ = environment

    async def scenario():
        await start()
        with pytest.raises(ValueError, match="require BUILD mode"):
            await send(conversation_mode="PLAN", **grants)

    run(scenario())
    assert client.version_calls == 0
    assert client.conversation.send_calls == []


def test_review_latest_draft_and_recover_approval_before_detaching(
    environment, monkeypatch
):
    client, _ = environment

    async def scenario():
        started = await start()
        scope = {
            "conversation_id": started["conversation_id"],
            "project_key": "PROJECT",
        }
        client.conversation.next_send = plan_response("DRAFT", "First draft")
        first = await send(conversation_mode="PLAN")
        assert first["plan"]["milestones"][0]["steps"] == "Write the fixture."
        client.conversation.next_send = plan_response("DRAFT", "Revised draft")
        revised = await send(conversation_mode="PLAN")
        assert revised["plan"]["title"] == "Revised draft"
        with pytest.raises(ValueError, match="not the current turn_id"):
            await cobuild.approve_cobuild_plan(
                **scope, turn_id=first["turn_id"], allow_edit_project=True
            )

        client.conversation.release = threading.Event()
        monkeypatch.setattr(cobuild, "TURN_WAIT_TIMEOUT_SECONDS", 0)
        pending = json.loads(
            await cobuild.approve_cobuild_plan(
                **scope, turn_id=revised["turn_id"], allow_edit_project=True
            )
        )
        assert pending["status"] in {"queued", "in_progress"}
        with pytest.raises(ValueError, match="current turn"):
            await cobuild.detach_cobuild_plan(**scope)
        client.conversation.release.set()
        assert (await wait_for_terminal(pending["turn_id"]))["plan"][
            "status"
        ] == "ACTIVE"

        monkeypatch.setattr(cobuild, "TURN_WAIT_TIMEOUT_SECONDS", 1)
        detached = json.loads(await cobuild.detach_cobuild_plan(**scope))
        assert detached["response_type"] == "plan_detached"
        assert "plan" not in detached

    run(scenario())
    assert client.conversation.conversation_modes == [CobuildConversationMode.PLAN] * 2
    assert client.conversation.approve_calls == [True]
    assert client.conversation.detach_calls == 1


def test_newer_dss_plan_statuses_preserve_approval_result(environment, monkeypatch):
    client, _ = environment

    async def scenario():
        started = await start()
        scope = {
            "conversation_id": started["conversation_id"],
            "project_key": "PROJECT",
        }
        client.conversation.next_send = plan_response("DRAFT", "First draft")
        draft = await send(conversation_mode="PLAN")
        monkeypatch.setattr(
            client.conversation,
            "approve_plan",
            lambda **_: plan_response(
                "FUTURE_PLAN_STATE",
                "Approved",
                milestone_status="FUTURE_MILESTONE_STATE",
            ),
        )

        approved = json.loads(
            await cobuild.approve_cobuild_plan(
                **scope, turn_id=draft["turn_id"], allow_edit_project=True
            )
        )
        assert approved["status"] == "completed"
        assert approved["message"] == "Approved"
        assert approved["plan"]["status"] == "UNKNOWN"
        assert approved["plan"]["milestones"][0]["status"] == "UNKNOWN"
        assert await poll(approved["turn_id"]) == approved
        assert (
            json.loads(await cobuild.detach_cobuild_plan(**scope))["response_type"]
            == "plan_detached"
        )

    run(scenario())


def test_plan_approval_requires_a_snapshot_from_the_current_turn(environment):
    client, _ = environment

    async def scenario():
        started = await start()
        client.conversation.next_send = plan_response("DRAFT", "First draft")
        assert (await send(conversation_mode="PLAN"))["plan"]["status"] == "DRAFT"

        # The SDK also returns no updated plan when the server discards it.
        client.conversation.next_send = Response("No plan update")
        current = await send(conversation_mode="PLAN")
        assert "plan" not in current
        with pytest.raises(ValueError, match="draft Cobuild plan"):
            await cobuild.approve_cobuild_plan(
                started["conversation_id"],
                "PROJECT",
                current["turn_id"],
                allow_edit_project=True,
            )

    run(scenario())
    assert client.conversation.approve_calls == []


def test_confirmation_uses_the_exact_current_turn(environment):
    client, _ = environment
    client.conversation.next_send = Response("delete?", is_confirmation_request=True)
    client.conversation.next_answer = Response(
        "delete next?", is_confirmation_request=True
    )

    async def scenario():
        await start()
        proposal = await send(allow_edit_project=True)
        assert proposal["is_confirmation_request"]
        assert "confirmation_id" not in proposal
        tool = await cobuild.mcp.get_tool("answer_cobuild_confirmation")
        assert "turn_id" in tool.parameters["properties"]
        assert "confirmation_id" not in tool.parameters["properties"]
        with pytest.raises(ValueError, match="not the current turn_id") as wrong_turn:
            await answer("wrong")
        assert "get_cobuild_turn_status with" in str(wrong_turn.value)
        assert proposal["turn_id"] in str(wrong_turn.value)
        with pytest.raises(ValueError, match="does not request a question answer"):
            await answer_question(proposal["turn_id"], [])
        successor = await answer(proposal["turn_id"])
        assert successor["is_confirmation_request"]
        with pytest.raises(ValueError, match="not the current turn_id"):
            await answer(proposal["turn_id"])
        await answer(successor["turn_id"], "CANCEL")

    run(scenario())
    assert client.conversation.answer_calls == ["APPROVE", "CANCEL"]


def test_pending_confirmation_blocks_new_messages(environment):
    client, _ = environment
    client.conversation.next_send = Response("delete?", is_confirmation_request=True)

    async def scenario():
        await start()
        confirmation = await send(allow_edit_project=True)
        with pytest.raises(ValueError, match="pending confirmation") as blocked:
            await send()
        assert "get_cobuild_turn_status with" in str(blocked.value)
        assert confirmation["turn_id"] in str(blocked.value)

    run(scenario())
    assert len(client.conversation.send_calls) == 1


def test_question_uses_the_exact_current_turn(environment):
    client, _ = environment
    client.conversation.next_send = Response(
        "Which date column?",
        is_question_request=True,
        title="Choose a date column",
        predefined_answers=["order_date", "ship_date"],
        allow_custom_answer=True,
        allow_multiple_answers=False,
        default_answer_set=True,
    )
    client.conversation.next_question_answer = Response(
        "Need another choice?", is_question_request=True
    )

    async def scenario():
        await start()
        question = await send()
        assert question["is_question_request"]
        assert question["question"] == {
            "title": "Choose a date column",
            "predefined_answers": ["order_date", "ship_date"],
            "allow_custom_answer": True,
            "allow_multiple_answers": False,
            "default_answer_set": True,
        }
        tool = await cobuild.mcp.get_tool("answer_cobuild_question")
        assert "turn_id" in tool.parameters["properties"]
        assert "answers" in tool.parameters["required"]
        with pytest.raises(ValueError, match="not the current turn_id"):
            await answer_question("wrong", ["order_date"])
        with pytest.raises(
            ValueError, match="does not request a confirmation"
        ) as wrong_type:
            await answer(question["turn_id"])
        assert "get_cobuild_turn_status with" in str(wrong_type.value)
        successor = await answer_question(
            question["turn_id"], ["custom_date"], used_custom_answer=True
        )
        assert successor["is_question_request"]
        with pytest.raises(ValueError, match="not the current turn_id"):
            await answer_question(question["turn_id"], [])
        await answer_question(successor["turn_id"], [], rejected=True)

    run(scenario())
    assert client.conversation.question_answer_calls == [
        (["custom_date"], False, True),
        ([], True, False),
    ]


def test_pending_question_blocks_new_messages(environment):
    client, _ = environment
    client.conversation.next_send = Response("Which one?", is_question_request=True)

    async def scenario():
        await start()
        question = await send()
        with pytest.raises(ValueError, match="pending question") as blocked:
            await send()
        assert "get_cobuild_turn_status with" in str(blocked.value)
        assert question["turn_id"] in str(blocked.value)
        await answer_question(question["turn_id"], [])

    run(scenario())
    assert len(client.conversation.send_calls) == 1


def test_question_answer_validates_rejected_and_answers(environment):
    _client, _ = environment

    async def scenario():
        await start()
        with pytest.raises(ValueError, match="must be empty when rejected is true"):
            await answer_question("turn-1", ["order_date"], rejected=True)

    run(scenario())


def test_confirmation_request_does_not_depend_on_an_sdk_confirmation_id(environment):
    client, _ = environment
    response = Response("delete?")
    response.type = "delete_confirmation_request"
    response.is_confirmation_request = True
    response.objects_to_delete = [{"id": "dataset"}]
    client.conversation.next_send = response

    async def scenario():
        await start()
        result = await send(allow_edit_project=True)
        assert result["status"] == "completed"
        assert result["is_confirmation_request"]
        await answer(result["turn_id"], "CANCEL")

    run(scenario())


def test_timeout_retains_one_turn_until_its_result_is_polled(environment, monkeypatch):
    client, _ = environment
    client.conversation.release = threading.Event()
    monkeypatch.setattr(cobuild, "TURN_WAIT_TIMEOUT_SECONDS", 0)

    async def scenario():
        await start()
        first = await send()
        assert first["status"] in {"queued", "in_progress"}
        with pytest.raises(ValueError, match=first["turn_id"]) as running:
            await send()
        assert "get_cobuild_turn_status with" in str(running.value)
        assert '"project_key":"PROJECT"' in str(running.value)
        client.conversation.release.set()
        for _ in range(100):
            if cobuild._conversations["conversation-1"].turn.task.done():
                break
            await asyncio.sleep(0.01)
        with pytest.raises(ValueError, match="terminal result") as unobserved:
            await send()
        assert first["turn_id"] in str(unobserved.value)
        assert (await poll(first["turn_id"]))["status"] == "completed"
        replacement = await send()
        assert replacement["status"] in {"queued", "in_progress"}
        assert (await wait_for_terminal(replacement["turn_id"]))[
            "status"
        ] == "completed"
        with pytest.raises(ValueError, match="not the current turn_id"):
            await poll(first["turn_id"])

    run(scenario())
    assert [message for message, _edits in client.conversation.send_calls] == [
        "do work",
        "do work",
    ]


def test_backend_rejection_does_not_wedge_the_conversation(environment):
    client, _ = environment
    client.conversation.error = DataikuException("request rejected")

    async def scenario():
        await start()
        failed = await send()
        assert failed["status"] == "failed"
        assert not failed["is_confirmation_request"]
        assert not failed["is_question_request"]
        assert await poll(failed["turn_id"]) == failed

        client.conversation.error = None
        assert (await send())["status"] == "completed"

    run(scenario())
    assert len(client.conversation.send_calls) == 2


@pytest.mark.parametrize(
    "error",
    [
        requests.ReadTimeout("sensitive timeout URL and credentials"),
        requests.ConnectionError("sensitive connection details"),
        requests.exceptions.ChunkedEncodingError("sensitive truncated response"),
        requests.exceptions.JSONDecodeError("sensitive response", "", 0),
    ],
)
def test_uncertain_outcome_requires_read_only_recovery(environment, error):
    client, _ = environment
    client.conversation.error = error

    async def scenario():
        await start()
        unknown = await send(allow_edit_project=True)
        assert unknown["status"] == "outcome_unknown"
        assert unknown["error_type"] == type(error).__name__
        assert unknown["project_url"] == PROJECT_URL
        assert "sensitive" not in json.dumps(unknown)
        assert "Do not resend" in unknown["message"]
        assert "jobs and saved assets" in unknown["message"]
        assert "ALL requested deliverables are complete" in unknown["message"]
        assert "If anything is incomplete or uncertain" in unknown["message"]
        assert await poll(unknown["turn_id"]) == unknown

        listing = json.loads(
            await cobuild.list_cobuild_conversations("PROJECT", Context())
        )
        rows = listing["conversations"]
        row = dict(zip(rows["columns"], rows["rows"][0]))
        assert row["current_turn_status"] == "outcome_unknown"
        assert row["current_turn_id"] == unknown["turn_id"]

        operations = [
            lambda: send(allow_edit_project=True),
            lambda: send(allow_edit_managed_folder_contents=["folder-1"]),
            lambda: send(conversation_mode="PLAN"),
            lambda: cobuild.approve_cobuild_plan(
                "conversation-1", "PROJECT", unknown["turn_id"]
            ),
            lambda: cobuild.detach_cobuild_plan("conversation-1", "PROJECT"),
            lambda: answer(unknown["turn_id"]),
            lambda: answer_question(unknown["turn_id"], ["answer"]),
        ]
        for operation in operations:
            with pytest.raises(ValueError, match="unknown outcome") as blocked:
                await operation()
            assert unknown["turn_id"] in str(blocked.value)
        assert client.conversation.send_calls == [("do work", True)]
        assert not client.conversation.approve_calls
        assert not client.conversation.detach_calls
        assert not client.conversation.answer_calls
        assert not client.conversation.question_answer_calls

        # Direct read-only discovery remains usable and does not clear the barrier.
        assert json.loads(
            await cobuild.list_cobuild_skills("conversation-1", "PROJECT")
        )["skills"]
        assert await poll(unknown["turn_id"]) == unknown

        # The caller has independently verified all requested deliverables are
        # complete; only then may a read-only follow-up recover the conversation.
        client.conversation.error = None
        client.conversation.next_send = Response("Previous work completed")
        recovered = json.loads(
            await cobuild.send_cobuild_message(
                "conversation-1",
                "PROJECT",
                "Summarize your previous outcome",
                Context(),
            )
        )
        assert recovered["status"] == "completed"
        assert recovered["message"] == "Previous work completed"
        assert client.conversation.send_calls[-1] == (
            "Summarize your previous outcome",
            False,
        )
        assert client.conversation.folder_grants[-1] == []

    run(scenario())


def test_every_retained_operation_uses_the_bounded_client(environment, monkeypatch):
    client, _ = environment
    calls = []

    def bounded(application="dataiku-headless", *, timeout=None):
        if timeout is not None:
            calls.append((application, timeout))
        return client

    monkeypatch.setattr(cobuild, "get_dss_client", bounded)
    client.conversation.next_send = Response("question", is_question_request=True)
    client.conversation.next_question_answer = Response(
        "delete", is_confirmation_request=True
    )

    async def scenario():
        await start()
        question = await send()
        await poll(question["turn_id"])
        confirmation = await answer_question(question["turn_id"], ["answer"])
        await poll(confirmation["turn_id"])
        await answer(confirmation["turn_id"], "CANCEL")
        client.conversation.next_send = plan_response("DRAFT", "Fixture")
        draft = await send(conversation_mode="PLAN")
        await cobuild.approve_cobuild_plan(
            "conversation-1", "PROJECT", draft["turn_id"], allow_edit_project=True
        )
        await cobuild.detach_cobuild_plan("conversation-1", "PROJECT")

    run(scenario())
    assert calls == [("dataiku-headless", (10, 480))] * 6


def test_turn_status_waits_for_and_returns_the_terminal_result(
    environment, monkeypatch
):
    client, _ = environment
    client.conversation.release = threading.Event()
    monkeypatch.setattr(cobuild, "TURN_WAIT_TIMEOUT_SECONDS", 0)

    async def scenario():
        await start()
        pending = await send()
        monkeypatch.setattr(cobuild, "TURN_WAIT_TIMEOUT_SECONDS", 1)
        waiter = asyncio.create_task(poll(pending["turn_id"]))
        await asyncio.sleep(0.01)
        assert not waiter.done()
        client.conversation.release.set()
        assert (await waiter)["status"] == "completed"
        assert cobuild._conversations["conversation-1"].turn.observed

    run(scenario())


@pytest.mark.parametrize("client_application", ["dataiku-headless", "dataiku-migrate"])
def test_cancellation_keeps_the_turn_recoverable_from_listing(
    environment, client_application
):
    client, _ = environment
    client.conversation.release = threading.Event()

    async def scenario():
        await cobuild.start_cobuild_conversation(
            "PROJECT", Context(), client_application=client_application
        )
        waiter = asyncio.create_task(send())
        while not client.conversation.started.is_set():
            await asyncio.sleep(0.01)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter

        listing = json.loads(
            await cobuild.list_cobuild_conversations("PROJECT", Context())
        )
        columns = listing["conversations"]["columns"]
        row = dict(zip(columns, listing["conversations"]["rows"][0]))
        assert row["client_application"] == client_application
        assert row["current_turn_status"] == "in_progress"
        client.conversation.release.set()
        assert (await wait_for_terminal(row["current_turn_id"]))[
            "status"
        ] == "completed"

    run(scenario())


def test_queued_cobuild_turns_are_accepted_with_pollable_ids(environment, monkeypatch):
    first = Conversation("conversation-1")
    second = Conversation("conversation-2")
    clients = [Client(first), Client(second)]
    monkeypatch.setattr(
        cobuild,
        "get_dss_client",
        lambda *_, **__: (
            clients[0] if "conversation-1" not in cobuild._conversations else clients[1]
        ),
    )
    monkeypatch.setattr(cobuild, "TURN_WAIT_TIMEOUT_SECONDS", 0)

    async def scenario():
        release_queue = asyncio.Event()

        async def delayed_cobuild_call(func, *args, **kwargs):
            await release_queue.wait()
            return func(*args, **kwargs)

        monkeypatch.setattr(cobuild, "run_cobuild_blocking", delayed_cobuild_call)
        await start()
        await start()
        first_turn = await send("conversation-1")
        second_turn = await send("conversation-2")
        assert first_turn["status"] == "queued"
        assert second_turn["status"] == "queued"
        release_queue.set()
        assert (await wait_for_terminal(first_turn["turn_id"], "conversation-1"))[
            "status"
        ] == "completed"
        assert (await wait_for_terminal(second_turn["turn_id"], "conversation-2"))[
            "status"
        ] == "completed"

    run(scenario())


@pytest.mark.parametrize("client_application", [None, "dataiku-migrate"])
def test_conversation_calls_keep_the_client_application(
    environment, monkeypatch, client_application
):
    client, _ = environment
    applications = []
    expected_application = client_application or "dataiku-headless"

    def get_client(application="dataiku-headless", **kwargs):
        applications.append(application)
        return client

    monkeypatch.setattr(cobuild, "get_dss_client", get_client)
    client.conversation.next_send = Response("Which column?", is_question_request=True)
    client.conversation.next_question_answer = Response(
        "Delete?", is_confirmation_request=True
    )

    async def scenario():
        arguments = (
            {}
            if client_application is None
            else {"client_application": client_application}
        )
        created = json.loads(
            await cobuild.start_cobuild_conversation("PROJECT", Context(), **arguments)
        )
        assert created["client_application"] == expected_application
        question = await send()
        assert (await poll(question["turn_id"]))["is_question_request"]
        confirmation = await answer_question(question["turn_id"], ["order_date"])
        assert (await poll(confirmation["turn_id"]))["is_confirmation_request"]
        assert (await answer(confirmation["turn_id"], "CANCEL"))[
            "status"
        ] == "completed"
        assert (await send())["status"] == "completed"

    run(scenario())
    assert applications == [expected_application] * 5
    assert client.conversation.question_answer_calls == [(["order_date"], False, False)]
    assert client.conversation.answer_calls == ["CANCEL"]


def test_conversations_keep_separate_client_applications(environment, monkeypatch):
    clients = {
        "dataiku-headless": Client(Conversation("headless-conversation")),
        "dataiku-migrate": Client(Conversation("migrate-conversation")),
    }
    monkeypatch.setattr(
        cobuild,
        "get_dss_client",
        lambda application="dataiku-headless", **kwargs: clients[application],
    )

    async def scenario():
        await cobuild.start_cobuild_conversation(
            "PROJECT", Context(), client_application="dataiku-migrate"
        )
        await start()
        results = await asyncio.gather(
            send("migrate-conversation"), send("headless-conversation")
        )
        assert all(result["status"] == "completed" for result in results)
        listing = json.loads(
            await cobuild.list_cobuild_conversations("PROJECT", Context())
        )["conversations"]
        rows = [dict(zip(listing["columns"], row)) for row in listing["rows"]]
        assert {row["conversation_id"]: row["client_application"] for row in rows} == {
            "headless-conversation": "dataiku-headless",
            "migrate-conversation": "dataiku-migrate",
        }

    run(scenario())
    for client in clients.values():
        assert client.conversation.send_calls == [("do work", False)]
        assert client.conversation.client is client


def test_client_application_tool_schema():
    async def scenario():
        tool = await cobuild.mcp.get_tool("start_cobuild_conversation")
        parameter = tool.parameters["properties"]["client_application"]
        assert parameter["enum"] == ["dataiku-headless", "dataiku-migrate"]
        assert parameter["default"] == "dataiku-headless"
        assert "client_application" not in tool.parameters["required"]

    run(scenario())


def test_ownership_and_sdk_contract(environment):
    _client, active_instance = environment

    async def scenario():
        await start()
        with pytest.raises(ValueError, match="belongs to project"):
            await cobuild.send_cobuild_message(
                "conversation-1", "OTHER", "work", Context()
            )
        active_instance["name"] = "instance-b"
        with pytest.raises(ValueError, match="belongs to instance"):
            await send()

    run(scenario())


PROJECT_URL = "https://a.example.com/projects/PROJECT/flow/"


def test_every_payload_carries_the_project_url(environment, monkeypatch):
    client, _ = environment
    client.conversation.next_send = Response(
        "Which date column?", is_question_request=True
    )

    async def scenario():
        assert (await start())["project_url"] == PROJECT_URL

        question = await send()
        assert question["is_question_request"]
        assert question["project_url"] == PROJECT_URL

        listing = json.loads(
            await cobuild.list_cobuild_conversations("PROJECT", Context())
        )
        columns = listing["conversations"]["columns"]
        row = dict(zip(columns, listing["conversations"]["rows"][0]))
        assert row["project_url"] == PROJECT_URL

        client.conversation.next_question_answer = Response("done")
        assert (await answer_question(question["turn_id"], ["order_date"]))[
            "project_url"
        ] == PROJECT_URL

        client.conversation.release = threading.Event()
        monkeypatch.setattr(cobuild, "TURN_WAIT_TIMEOUT_SECONDS", 0)
        pending = await send()
        assert pending["status"] in {"queued", "in_progress"}
        assert pending["project_url"] == PROJECT_URL
        with pytest.raises(ValueError, match=PROJECT_URL):
            await send()
        client.conversation.release.set()
        assert (await wait_for_terminal(pending["turn_id"]))[
            "project_url"
        ] == PROJECT_URL

    run(scenario())


def test_failed_turn_payload_carries_the_project_url(environment):
    client, _ = environment
    client.conversation.error = DataikuException("request rejected")

    async def scenario():
        await start()
        failed = await send()
        assert failed["status"] == "failed"
        assert failed["project_url"] == PROJECT_URL

    run(scenario())


def test_project_url_uses_the_conversation_pinned_instance(environment):
    _client, active_instance = environment

    async def scenario():
        started = await start()
        assert started["project_url"] == PROJECT_URL
        entry = cobuild._conversations["conversation-1"]
        # A later switch of the active instance must not retarget an existing
        # conversation's URL.
        active_instance["url"] = "https://b.example.com"
        active_instance["name"] = "instance-b"
        assert cobuild._project_url(entry) == PROJECT_URL

    run(scenario())


def test_project_url_tolerates_a_trailing_slash_in_the_instance_url(environment):
    _client, active_instance = environment
    active_instance["url"] = "https://a.example.com/"

    async def scenario():
        assert (await start())["project_url"] == PROJECT_URL

    run(scenario())


def test_terminal_object_links_preserve_message_and_pinned_instance(environment):
    client, active_instance = environment
    message = "Created [sales](WEB_APP:PROJECT.app) and [clean](RECIPE:clean)."
    client.conversation.next_send = Response(message)

    async def scenario():
        await start()
        # The instance URL may change while the retained conversation still
        # belongs to the same instance name; use its captured URL for links.
        active_instance["url"] = "https://b.example.com"
        result = await send(allow_edit_project=True)
        assert result["message"] == message
        assert result["object_links"] == [
            {
                "reference": "WEB_APP:PROJECT.app",
                "url": "https://a.example.com/projects/PROJECT/webapps/app_/view",
            },
            {
                "reference": "RECIPE:clean",
                "url": "https://a.example.com/projects/PROJECT/recipes/clean/",
            },
        ]
        assert (await poll(result["turn_id"]))["object_links"] == result["object_links"]

    run(scenario())


def test_terminal_response_without_object_links_omits_the_field(environment):
    async def scenario():
        await start()
        assert "object_links" not in await send()

    run(scenario())
