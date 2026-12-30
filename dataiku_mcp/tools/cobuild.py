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

"""Process-local Cobuild conversations with safe retained turns."""

from __future__ import annotations

import asyncio
import re
import threading
import uuid
from copy import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Annotated, Literal

import requests
from dataikuapi.dss.cobuild import (
    CobuildConversationMode,
    CobuildPlan,
    CobuildPlanMilestone,
)
from fastmcp import Context
from pydantic import Field

from ..instance_policy import PROJECT_EDIT_POLICY
from ..auth import get_dataiku_version, get_dss_client
from ..config import request
from ..executors import run_blocking, run_cobuild_blocking
from ..server import DSS_INDEPENDENT_TOOL_TAG, mcp
from .utils.cobuild_links import extract_object_links
from dataiku_mcp.utils.serialization import columnar, compact_json, omit_empty
from dataiku_mcp.utils.validation import (
    require_non_empty_string as _require_non_empty_string,
)
from dataiku_mcp.utils.validation import require_non_empty_strings

TURN_WAIT_TIMEOUT_SECONDS = 240

ProjectKey = Annotated[str, Field(description="Must match the conversation's project.")]
ClientApplication = Literal["dataiku-headless", "dataiku-migrate"]
ConversationMode = Literal["BUILD", "PLAN"]
IntelligenceLevel = Literal["LIGHT", "MEDIUM", "HIGH", "VERY_HIGH"]


@dataclass
class _Turn:
    id: str
    task: asyncio.Task[dict] = field(init=False)
    observed: bool = False
    started: threading.Event = field(default_factory=threading.Event)


@dataclass
class _Conversation:
    owner: tuple[str, ...]
    instance_name: str
    instance_url: str
    project_key: str
    sdk_conversation: object
    created_at: str
    client_application: ClientApplication = "dataiku-headless"
    turn: _Turn | None = None
    uncertain_turn: _Turn | None = None


_conversations: dict[str, _Conversation] = {}


def _require_plan_support(client) -> None:
    # Older Dataiku servers may ignore conversationMode instead of rejecting PLAN.
    version = get_dataiku_version(client)
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:[-+].+)?", version)
    requirement = (
        "Native Cobuild plans require Dataiku 14.7.5+ on the 14.7 line, "
        "15.0.2+ on the 15.0 line, or 15.1+."
    )
    if match is None:
        raise ValueError(
            "Cannot verify native Cobuild plan support because the Dataiku version "
            f"is unavailable or unrecognized. {requirement} "
            "No plan operation was sent. BUILD mode remains available."
        )
    major, minor, patch = map(int, match.groups())
    supported = (
        (major == 14 and (minor, patch) >= (7, 5))
        or (major == 15 and (minor, patch) >= (0, 2))
        or major > 15
    )
    if not supported:
        raise ValueError(
            f"Dataiku {version} does not support native Cobuild plans. {requirement} "
            "No plan operation was sent. BUILD mode remains available."
        )


def _project_url(entry: _Conversation) -> str:
    # Cobuild opens from the project Flow, not a conversation-specific URL.
    return f"{entry.instance_url.rstrip('/')}/projects/{entry.project_key}/flow/"


def _open_in_dss(entry: _Conversation) -> str:
    return (
        f"Open the project at {_project_url(entry)} and its Cobuild panel to view this "
        "conversation in the Dataiku UI."
    )


def _require_conversation_entry(
    conversation_id: str, project_key: str
) -> _Conversation:
    entry = _conversations.get(conversation_id)
    if entry is None:
        raise ValueError(
            f"Unknown Cobuild conversation_id '{conversation_id}'. Start a new conversation first."
        )
    if entry.owner != request.get_request_owner():
        raise ValueError(
            f"Cobuild conversation '{conversation_id}' belongs to another user."
        )
    if entry.project_key != project_key:
        raise ValueError(
            f"Cobuild conversation '{conversation_id}' belongs to project "
            f"'{entry.project_key}', not '{project_key}'."
        )
    active_instance = request.get_pinned_instance().name
    if entry.instance_name != active_instance:
        raise ValueError(
            f"Cobuild conversation '{conversation_id}' belongs to instance "
            f"'{entry.instance_name}', but the active instance is '{active_instance}'."
        )
    return entry


def _plan_status(item: CobuildPlan | CobuildPlanMilestone) -> str:
    try:
        return item.status.value
    except ValueError:
        # A newer Dataiku status must not discard the result of a completed turn.
        return "UNKNOWN"


def _plan_summary(plan: CobuildPlan) -> dict:
    return omit_empty(
        {
            "id": plan.id,
            "status": _plan_status(plan),
            "title": plan.title,
            "description": plan.description,
            "milestones": [
                omit_empty(
                    {
                        "id": milestone.id,
                        "status": _plan_status(milestone),
                        "title": milestone.title,
                        "steps": milestone.steps,
                        "completion_checklist": milestone.completion_checklist,
                        "output_description_summary": milestone.output_description_summary,
                    }
                )
                for milestone in plan.milestones
            ],
        }
    )


def _terminal_turn_result(
    conversation_id: str, entry: _Conversation, turn: _Turn, response
) -> dict:
    # The SDK returns no response body when detaching a plan.
    response_type = "plan_detached" if response is None else str(response.type)
    updated_plan = getattr(response, "updated_plan", None)
    confirmation_requested = bool(
        getattr(response, "is_confirmation_request", False)
        or response_type == "delete_confirmation_request"
    )
    question_requested = bool(
        getattr(response, "is_question_request", False)
        or response_type == "ask_question_to_user_request"
    )
    is_error = bool(getattr(response, "is_error", False))
    message = str(getattr(response, "message", ""))
    result = {
        "status": "failed" if is_error else "completed",
        "conversation_id": conversation_id,
        "turn_id": turn.id,
        "instance_name": entry.instance_name,
        "project_key": entry.project_key,
        "project_url": _project_url(entry),
        "message": message,
        "object_links": extract_object_links(
            message, entry.instance_url, entry.project_key
        ),
        "response_type": response_type,
        "is_error": is_error,
        "is_confirmation_request": confirmation_requested,
        "is_question_request": question_requested,
        "objects_to_delete": getattr(response, "objects_to_delete", None),
        "deletion_impacts": getattr(response, "deletion_impacts", None),
    }
    if question_requested:
        result["question"] = omit_empty(
            {
                "title": getattr(response, "title", None),
                "predefined_answers": getattr(response, "predefined_answers", None),
                "allow_custom_answer": getattr(response, "allow_custom_answer", None),
                "allow_multiple_answers": getattr(
                    response, "allow_multiple_answers", None
                ),
                "default_answer_set": getattr(response, "default_answer_set", None),
            }
        )
    if updated_plan is not None:
        result["plan"] = _plan_summary(updated_plan)
    if is_error:
        result["error_type"] = "cobuild_response"
    return omit_empty(result)


def _pending_turn_result(
    conversation_id: str, entry: _Conversation, turn: _Turn
) -> dict:
    status = "in_progress" if turn.started.is_set() else "queued"
    return {
        "status": status,
        "conversation_id": conversation_id,
        "turn_id": turn.id,
        "project_key": entry.project_key,
        "project_url": _project_url(entry),
        "next_action": (
            "The turn is queued for a Cobuild worker; poll after a short interval."
            if status == "queued"
            else "Poll get_cobuild_turn_status with this exact turn_id."
        ),
    }


def _turn_status_payload(
    conversation_id: str, entry: _Conversation, turn: _Turn
) -> str:
    return compact_json(
        {
            "conversation_id": conversation_id,
            "project_key": entry.project_key,
            "turn_id": turn.id,
        }
    )


def _require_turn_available(
    conversation_id: str, entry: _Conversation, *, read_only_message: bool = False
) -> None:
    turn = entry.turn
    if turn is None:
        return

    poll_payload = _turn_status_payload(conversation_id, entry, turn)
    if not turn.task.done():
        status = "in progress" if turn.started.is_set() else "queued"
        raise ValueError(
            f"Cannot start a new Cobuild turn: current turn '{turn.id}' is {status}. "
            f"First call get_cobuild_turn_status with {poll_payload}. "
            f"{_open_in_dss(entry)}"
        )
    if entry.uncertain_turn is not None and not read_only_message:
        raise ValueError(
            f"Cobuild turn '{entry.uncertain_turn.id}' has an unknown outcome because its response "
            "was not received. Do not resend the instruction. Inspect jobs and saved "
            "assets, then use a read-only BUILD message to request the previous "
            f"outcome. {_open_in_dss(entry)}"
        )
    if not turn.observed:
        raise ValueError(
            f"Cannot start a new Cobuild turn: current turn '{turn.id}' has a "
            "terminal result that has not been observed. First call "
            f"get_cobuild_turn_status with {poll_payload}. {_open_in_dss(entry)}"
        )


def _require_current_turn(
    conversation_id: str, entry: _Conversation, turn_id: str
) -> _Turn:
    if entry.uncertain_turn is not None and entry.uncertain_turn.id == turn_id:
        return entry.uncertain_turn
    current_turn = entry.turn
    if current_turn is None:
        raise ValueError(
            f"Cobuild conversation '{conversation_id}' has no current retained turn. "
            "Send a Cobuild message first."
        )
    if current_turn.id != turn_id:
        status_payload = _turn_status_payload(conversation_id, entry, current_turn)
        raise ValueError(
            f"turn_id '{turn_id}' is not the current turn_id for Cobuild conversation "
            f"'{conversation_id}'. First call get_cobuild_turn_status with "
            f"{status_payload} and inspect the result before answering."
        )
    return current_turn


def _require_no_pending_input(conversation_id: str, entry: _Conversation) -> None:
    current_turn = entry.turn
    if current_turn and current_turn.task.result()["is_confirmation_request"]:
        status_payload = _turn_status_payload(conversation_id, entry, current_turn)
        raise ValueError(
            f"Cobuild conversation '{conversation_id}' has a pending confirmation "
            f"request with turn_id '{current_turn.id}'. First call "
            f"get_cobuild_turn_status with {status_payload} and inspect the result, "
            "then call answer_cobuild_confirmation."
        )
    if current_turn and current_turn.task.result()["is_question_request"]:
        status_payload = _turn_status_payload(conversation_id, entry, current_turn)
        raise ValueError(
            f"Cobuild conversation '{conversation_id}' has a pending question "
            f"request with turn_id '{current_turn.id}'. Call answer_cobuild_question "
            f"only after retrieving and inspecting get_cobuild_turn_status with "
            f"{status_payload}."
        )


def _start_turn(
    conversation_id: str,
    entry: _Conversation,
    check,
    call,
    *,
    read_only_message: bool = False,
) -> _Turn:
    _require_turn_available(conversation_id, entry, read_only_message=read_only_message)

    check()
    turn = _Turn(uuid.uuid4().hex)

    def run_turn() -> dict:
        turn.started.set()
        try:
            response = call()
        except Exception as exc:
            uncertain = isinstance(exc, requests.RequestException)
            if uncertain and entry.uncertain_turn is None:
                entry.uncertain_turn = turn
            return {
                "status": "outcome_unknown" if uncertain else "failed",
                "conversation_id": conversation_id,
                "turn_id": turn.id,
                "project_key": entry.project_key,
                "project_url": _project_url(entry),
                "error_type": type(exc).__name__,
                "message": (
                    "Cobuild's response was not received; work may still be running. "
                    "Do not resend the instruction. Follow Timeout Recovery in the "
                    "Cobuild guide: inspect project activity, jobs and saved assets "
                    "before requesting the previous response with a read-only BUILD message."
                    if uncertain
                    else str(exc) or type(exc).__name__
                ),
                "is_confirmation_request": False,
                "is_question_request": False,
            }
        result = _terminal_turn_result(conversation_id, entry, turn, response)
        if result["status"] == "completed":
            entry.uncertain_turn = None
        return result

    turn.task = asyncio.create_task(run_cobuild_blocking(run_turn))
    entry.turn = turn
    return turn


async def _wait_for_turn(
    conversation_id: str, entry: _Conversation, turn: _Turn
) -> dict:
    try:
        result = await asyncio.wait_for(
            asyncio.shield(turn.task), timeout=TURN_WAIT_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError:
        return _pending_turn_result(conversation_id, entry, turn)
    turn.observed = True
    return result


@mcp.tool(
    meta=PROJECT_EDIT_POLICY,
    title="Start Cobuild Conversation",
    annotations={
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
async def start_cobuild_conversation(
    project_key: str,
    ctx: Context,
    client_application: Annotated[
        ClientApplication,
        Field(description="Application that Dataiku records for this conversation."),
    ] = "dataiku-headless",
) -> str:
    """Open a Cobuild conversation on a project, if no retained one applies."""
    project_key = _require_non_empty_string(project_key, "project_key")
    await ctx.info(f"Starting Cobuild conversation for project {project_key}...")

    instance = request.get_pinned_instance()
    client = get_dss_client(client_application)
    conversation = await run_blocking(
        lambda: client.get_project(project_key).new_cobuild_conversation()
    )
    entry = _Conversation(
        request.get_request_owner(),
        instance.name,
        instance.url,
        project_key,
        conversation,
        created_at=datetime.now(timezone.utc).isoformat(),
        client_application=client_application,
    )
    _conversations[conversation.conversation_id] = entry
    return compact_json(
        {
            "conversation_id": conversation.conversation_id,
            "instance_name": entry.instance_name,
            "project_key": entry.project_key,
            "project_url": _project_url(entry),
            "created_at": entry.created_at,
            "client_application": entry.client_application,
        }
    )


@mcp.tool(
    meta=PROJECT_EDIT_POLICY,
    title="List Cobuild Skills",
    annotations={
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def list_cobuild_skills(conversation_id: str, project_key: ProjectKey) -> str:
    """Discover the skills a Cobuild conversation can use in its project.

    Requires Dataiku 15.3+; discovery may fail on older instances.
    """
    conversation_id = _require_non_empty_string(conversation_id, "conversation_id")
    project_key = _require_non_empty_string(project_key, "project_key")
    entry = _require_conversation_entry(conversation_id, project_key)

    def call():
        # Use this request's credentials without replacing an in-flight turn's client.
        conversation = copy(entry.sdk_conversation)
        conversation.client = get_dss_client(entry.client_application)
        return conversation.list_skills()

    return compact_json({"skills": await run_blocking(call)})


@mcp.tool(
    meta=PROJECT_EDIT_POLICY,
    title="Send Cobuild Message",
    annotations={
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
async def send_cobuild_message(
    conversation_id: str,
    project_key: ProjectKey,
    message: str,
    ctx: Context,
    allow_edit_project: Annotated[
        bool,
        Field(description="Permits changes to project assets for this turn."),
    ] = False,
    allow_edit_managed_folder_contents: Annotated[
        list[str] | None,
        Field(
            description="Managed folder IDs whose files Cobuild may modify this turn."
        ),
    ] = None,
    skills: Annotated[
        list[str] | None, Field(description="Skill names from list_cobuild_skills.")
    ] = None,
    intelligence_level: IntelligenceLevel | None = None,
    conversation_mode: Annotated[
        ConversationMode,
        Field(
            description=(
                "BUILD is the default. PLAN drafts without editing assets. "
                "PLAN requires Dataiku 14.7.5+ on the 14.7 line, "
                "15.0.2+ on the 15.0 line, or 15.1+."
            )
        ),
    ] = "BUILD",
) -> str:
    """Ask Cobuild to inspect or build, or draft a plan for complex work."""
    conversation_id = _require_non_empty_string(conversation_id, "conversation_id")
    project_key = _require_non_empty_string(project_key, "project_key")
    message = _require_non_empty_string(message, "message")
    folder_ids = require_non_empty_strings(
        allow_edit_managed_folder_contents or [], "allow_edit_managed_folder_contents"
    )
    if conversation_mode == "PLAN" and (allow_edit_project or folder_ids):
        raise ValueError("Project and folder edit grants require BUILD mode.")
    skill_names = require_non_empty_strings(skills or [], "skills")
    await ctx.info(f"Sending Cobuild message to conversation {conversation_id}...")
    entry = _require_conversation_entry(conversation_id, project_key)

    def check():
        _require_no_pending_input(conversation_id, entry)

    def call():
        entry.sdk_conversation.client = get_dss_client(
            entry.client_application, timeout=(10, 1200)
        )
        if conversation_mode == "PLAN":
            _require_plan_support(entry.sdk_conversation.client)
        return entry.sdk_conversation.send_message(
            message,
            allow_edit_project=allow_edit_project,
            allow_edit_managed_folder_contents=folder_ids,
            skills=skill_names,
            intelligence_level=intelligence_level,
            conversation_mode=CobuildConversationMode(conversation_mode),
        )

    turn = _start_turn(
        conversation_id,
        entry,
        check,
        call,
        read_only_message=(
            conversation_mode == "BUILD" and not allow_edit_project and not folder_ids
        ),
    )
    return compact_json(await _wait_for_turn(conversation_id, entry, turn))


@mcp.tool(
    meta=PROJECT_EDIT_POLICY,
    title="Approve Cobuild Plan",
    annotations={
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
async def approve_cobuild_plan(
    conversation_id: str,
    project_key: ProjectKey,
    turn_id: Annotated[
        str, Field(description="Current turn holding the reviewed draft.")
    ],
    allow_edit_project: bool = False,
    allow_edit_managed_folder_contents: Annotated[
        list[str] | None,
        Field(
            description="Managed folder IDs whose files Cobuild may modify this turn."
        ),
    ] = None,
    intelligence_level: IntelligenceLevel | None = None,
) -> str:
    """Approve a reviewed draft and start executing it in Cobuild.

    Requires Dataiku 14.7.5+ on the 14.7 line, 15.0.2+ on the 15.0 line, or 15.1+.
    """
    conversation_id = _require_non_empty_string(conversation_id, "conversation_id")
    project_key = _require_non_empty_string(project_key, "project_key")
    turn_id = _require_non_empty_string(turn_id, "turn_id")
    entry = _require_conversation_entry(conversation_id, project_key)
    folder_ids = require_non_empty_strings(
        allow_edit_managed_folder_contents or [], "allow_edit_managed_folder_contents"
    )

    def check():
        current_turn = _require_current_turn(conversation_id, entry, turn_id)
        _require_no_pending_input(conversation_id, entry)
        result = current_turn.task.result()
        if (
            result["status"] != "completed"
            or result.get("plan", {}).get("status") != "DRAFT"
        ):
            raise ValueError(
                "The current turn does not hold a draft Cobuild plan to approve. "
                "Ask Cobuild in PLAN mode to update the draft, then review it."
            )

    def call():
        entry.sdk_conversation.client = get_dss_client(
            entry.client_application, timeout=(10, 1200)
        )
        _require_plan_support(entry.sdk_conversation.client)
        return entry.sdk_conversation.approve_plan(
            allow_edit_project=allow_edit_project,
            allow_edit_managed_folder_contents=folder_ids,
            intelligence_level=intelligence_level,
        )

    turn = _start_turn(conversation_id, entry, check, call)
    return compact_json(await _wait_for_turn(conversation_id, entry, turn))


@mcp.tool(
    meta=PROJECT_EDIT_POLICY,
    title="Detach Cobuild Plan",
    annotations={
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
async def detach_cobuild_plan(conversation_id: str, project_key: ProjectKey) -> str:
    """Discard the attached plan and return to Cobuild Build mode.

    Requires Dataiku 14.7.5+ on the 14.7 line, 15.0.2+ on the 15.0 line, or 15.1+.
    """
    conversation_id = _require_non_empty_string(conversation_id, "conversation_id")
    project_key = _require_non_empty_string(project_key, "project_key")
    entry = _require_conversation_entry(conversation_id, project_key)

    def check():
        _require_no_pending_input(conversation_id, entry)

    def call():
        entry.sdk_conversation.client = get_dss_client(
            entry.client_application, timeout=(10, 1200)
        )
        _require_plan_support(entry.sdk_conversation.client)
        entry.sdk_conversation.detach_plan()

    turn = _start_turn(conversation_id, entry, check, call)
    return compact_json(await _wait_for_turn(conversation_id, entry, turn))


@mcp.tool(
    meta=PROJECT_EDIT_POLICY,
    title="Answer Cobuild Deletion Confirmation",
    annotations={
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
async def answer_cobuild_confirmation(
    conversation_id: str,
    project_key: ProjectKey,
    turn_id: str,
    choice: Literal["APPROVE", "CANCEL"],
    ctx: Context,
) -> str:
    """Approve or cancel a deletion Cobuild proposed in the current turn."""
    conversation_id = _require_non_empty_string(conversation_id, "conversation_id")
    project_key = _require_non_empty_string(project_key, "project_key")
    turn_id = _require_non_empty_string(turn_id, "turn_id")
    choice = _require_non_empty_string(choice, "choice")
    if choice not in {"APPROVE", "CANCEL"}:
        raise ValueError("choice must be 'APPROVE' or 'CANCEL'")
    await ctx.info(
        f"Answering Cobuild confirmation for conversation {conversation_id} with {choice}..."
    )
    entry = _require_conversation_entry(conversation_id, project_key)

    def check():
        current_turn = _require_current_turn(conversation_id, entry, turn_id)
        if not current_turn.task.result()["is_confirmation_request"]:
            status_payload = _turn_status_payload(conversation_id, entry, current_turn)
            raise ValueError(
                f"Cobuild conversation '{conversation_id}' turn_id '{turn_id}' does not "
                f"request a confirmation. First call get_cobuild_turn_status with "
                f"{status_payload} and inspect the result before answering."
            )

    def call():
        entry.sdk_conversation.client = get_dss_client(
            entry.client_application, timeout=(10, 1200)
        )
        return entry.sdk_conversation.answer_confirmation(choice)

    turn = _start_turn(conversation_id, entry, check, call)
    return compact_json(await _wait_for_turn(conversation_id, entry, turn))


@mcp.tool(
    meta=PROJECT_EDIT_POLICY,
    title="Answer Cobuild Question",
    annotations={
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
async def answer_cobuild_question(
    conversation_id: str,
    project_key: ProjectKey,
    turn_id: str,
    answers: Annotated[
        list[str], Field(description="Must be empty when rejected is true.")
    ],
    ctx: Context,
    rejected: Annotated[
        bool, Field(description="Decline to answer and let Cobuild proceed.")
    ] = False,
    used_custom_answer: Annotated[
        bool, Field(description="Answers are free text, not predefined choices.")
    ] = False,
) -> str:
    """Answer the question Cobuild asked in the current turn, resuming its work."""
    conversation_id = _require_non_empty_string(conversation_id, "conversation_id")
    project_key = _require_non_empty_string(project_key, "project_key")
    turn_id = _require_non_empty_string(turn_id, "turn_id")
    if rejected and answers:
        raise ValueError("'answers' must be empty when rejected is true")
    await ctx.info(f"Answering Cobuild question for conversation {conversation_id}...")
    entry = _require_conversation_entry(conversation_id, project_key)

    def check():
        current_turn = _require_current_turn(conversation_id, entry, turn_id)
        if not current_turn.task.result()["is_question_request"]:
            status_payload = _turn_status_payload(conversation_id, entry, current_turn)
            raise ValueError(
                f"Cobuild conversation '{conversation_id}' turn_id '{turn_id}' does not "
                f"request a question answer. First call get_cobuild_turn_status with "
                f"{status_payload} and inspect the result before answering."
            )

    def call():
        entry.sdk_conversation.client = get_dss_client(
            entry.client_application, timeout=(10, 1200)
        )
        return entry.sdk_conversation.answer_question(
            answers,
            rejected=rejected,
            used_custom_answer=used_custom_answer,
        )

    turn = _start_turn(
        conversation_id,
        entry,
        check,
        call,
    )
    return compact_json(await _wait_for_turn(conversation_id, entry, turn))


@mcp.tool(
    meta=PROJECT_EDIT_POLICY,
    title="Get Cobuild Turn Status",
    tags={DSS_INDEPENDENT_TOOL_TAG},
    annotations={
        "readOnlyHint": True,
        "destructiveHint": False,
        "openWorldHint": False,
    },
)
async def get_cobuild_turn_status(
    conversation_id: str,
    project_key: ProjectKey,
    turn_id: str,
    ctx: Context,
) -> str:
    """Wait for a retained turn's result, including uncertain transport outcomes."""
    conversation_id = _require_non_empty_string(conversation_id, "conversation_id")
    project_key = _require_non_empty_string(project_key, "project_key")
    turn_id = _require_non_empty_string(turn_id, "turn_id")
    entry = _require_conversation_entry(conversation_id, project_key)
    turn = _require_current_turn(conversation_id, entry, turn_id)
    return compact_json(await _wait_for_turn(conversation_id, entry, turn))


@mcp.tool(
    meta=PROJECT_EDIT_POLICY,
    title="List Cobuild Conversations",
    tags={DSS_INDEPENDENT_TOOL_TAG},
    annotations={
        "readOnlyHint": True,
        "destructiveHint": False,
        "openWorldHint": False,
    },
)
async def list_cobuild_conversations(project_key: str, ctx: Context) -> str:
    """Find retained conversations for a project and their current turn IDs."""
    project_key = _require_non_empty_string(project_key, "project_key")
    active_instance = request.get_pinned_instance().name
    owner = request.get_request_owner()
    rows = []
    for conversation_id, entry in _conversations.items():
        if (
            entry.owner != owner
            or entry.instance_name != active_instance
            or entry.project_key != project_key
        ):
            continue

        turn = entry.turn
        rows.append(
            {
                "conversation_id": conversation_id,
                "instance_name": entry.instance_name,
                "project_key": entry.project_key,
                "project_url": _project_url(entry),
                "created_at": entry.created_at,
                "current_turn_id": turn.id if turn else None,
                "client_application": entry.client_application,
                "current_turn_status": (
                    turn.task.result()["status"]
                    if turn and turn.task.done()
                    else "in_progress"
                    if turn and turn.started.is_set()
                    else "queued"
                    if turn
                    else None
                ),
            }
        )
    return compact_json(
        {
            "conversations": columnar(
                rows,
                [
                    "conversation_id",
                    "instance_name",
                    "project_key",
                    "project_url",
                    "created_at",
                    "current_turn_id",
                    "current_turn_status",
                    "client_application",
                ],
            )
        }
    )
