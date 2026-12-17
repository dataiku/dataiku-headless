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

"""Govern SDK handlers for artifacts, blueprints, signoffs and administration."""

from __future__ import annotations

import hashlib
import os
import tempfile
from typing import Annotated, Any, Literal

from dataikuapi import GovernClient
from dataikuapi.govern.artifact_search import (
    GovernArtifactFilterArchivedStatus,
    GovernArtifactFilterArtifacts,
    GovernArtifactFilterBlueprints,
    GovernArtifactFilterBlueprintVersions,
    GovernArtifactFilterFieldValue,
    GovernArtifactSearchQuery,
    GovernArtifactSearchSortField,
    GovernArtifactSearchSortFieldDefinition,
    GovernArtifactSearchSortName,
    GovernArtifactSearchSortWorkflow,
)
from dataikuapi.utils import DataikuException
from requests.exceptions import (
    InvalidHeader,
    JSONDecodeError,
    RequestException,
    SSLError,
)
from pydantic import (
    AfterValidator,
    ConfigDict,
    Field,
    PositiveInt,
    model_validator,
)

from ...utils.dataiku_clients import get_govern_client
from ...executors import run_blocking
from ..models import OperationArguments
from dataiku_mcp.utils.licensing import summarize_licensing_status
from dataiku_mcp.utils.redaction import redact_sensitive_data
from dataiku_mcp.utils.validation import require_non_empty_string, require_path_segment

_CHUNK_SIZE = 1024 * 1024


class GovernNodeMismatch(ValueError):
    """The selected URL did not identify itself as a Govern node."""


def verified_govern_info(client: GovernClient) -> dict:
    info = client.get_instance_info().raw
    if info.get("nodeType") != "GOVERN":
        raise GovernNodeMismatch("The selected URL did not report a GOVERN node.")
    return info


# Match the complete validation message so
# additional diagnostics or submitted values never reach the agent.
_GOVERN_VALIDATION_REFUSALS = {
    "Artifact is locked",
    "The sign-off must be waiting for feedback",
    "The sign-off must be waiting for feedback to edit a feedback",
    "The sign-off must be waiting for feedback to delete a feedback",
    "The sign-off must be waiting for an approval to approve it",
    "The sign-off must be already approved or rejected or abandoned to delete the approval",
    "The sign-off must have an approval to delete it",
    "The sign-off must not be past waiting for feedback to delegate to a new user",
    "The sign-off must not be past waiting for approval to delegate to a new user",
}

# Fixed server texts with no object ID or submitted value.
_GOVERN_LICENSE_REFUSALS = {
    "Your license does not allow you to use Govern",
    "Your license does not allow you to use the Govern Blueprint Designer",
    "Your license does not allow you to use the Action Designer",
    "Your license does not allow you to use the sign-off recurrence",
}


def govern_error_text(exc: Exception) -> str:
    """Return fixed diagnostics; SDK and requests messages can contain secrets."""
    if isinstance(exc, DataikuException):
        error_type, _, message = str(exc).partition(": ")
        if error_type == "com.dataiku.dip.server.controllers.NotFoundException":
            return "Govern could not find the requested object. Check the object ID."
        if (
            error_type.endswith("LicenseLimitException")
            and message in _GOVERN_LICENSE_REFUSALS
        ):
            return message
        if (
            error_type
            == "com.dataiku.gh.core.services.validation.errors.ValidationException"
        ):
            if message in _GOVERN_VALIDATION_REFUSALS:
                return message
            # These server messages include object or step IDs. Keep only the reason.
            # Govern can answer a refused skip with its "finished" message.
            if message.startswith(
                (
                    'You cannot set steps as finished if the corresponding final approval is mandatory but its status is not "Approved". Unvalidated Step Ids : ',
                    'You cannot have newly skipped steps if the corresponding final approval is mandatory but its status is not "Approved". Unvalidated Step Ids : ',
                )
            ):
                return "A mandatory sign-off must be approved before its workflow step can be marked finished or skipped."
            if message.startswith(
                "View Component label is required in blueprint version: "
            ):
                return "A view component needs a non-empty label."
            if message.startswith(
                "Param label in ActionViewComponent is required in blueprint version "
            ):
                return "An action view component needs a non-empty actionButtonLabel."
            if message.startswith("A sign-off already exists for id "):
                return "A sign-off already exists. Read the existing sign-off for this step."
            if message.startswith(
                "This blueprint version has existing artifacts attached to it: "
            ):
                return "This blueprint version has attached artifacts. Saving it requires a decision about migrating them."
    if isinstance(exc, GovernNodeMismatch):
        return "The selected URL did not report a GOVERN node."
    if isinstance(exc, JSONDecodeError):
        return "Govern returned an empty or non-JSON response. The object may not exist; check the instance URL."
    if isinstance(exc, InvalidHeader):
        return "InvalidHeader: check the configured Govern credential format."
    if isinstance(exc, RequestException):
        return "Govern connection failed. Check the URL, credentials and network."
    return "Govern could not complete the request. Check the object, permissions and workflow state."


async def _execute(operation, *, write=False):
    def _run():
        try:
            client = get_govern_client()
            if write:
                verified_govern_info(client)
        except SSLError:
            raise
        except Exception as err:
            raise RuntimeError(govern_error_text(err)) from None
        try:
            return redact_sensitive_data(operation(client))
        except SSLError:
            raise
        except (DataikuException, RequestException, UnicodeError) as err:
            text = f"Govern request failed: {govern_error_text(err)}"
            if write:
                text += " Re-read the affected object before retrying; the write may have reached Govern."
            raise RuntimeError(text) from None

    return await run_blocking(_run)


NonEmpty = Annotated[str, Field(min_length=1)]
PathSegment = Annotated[
    str,
    Field(
        min_length=1,
        pattern=r"^[^/\\%\x00-\x1f\x7f]+$",
        description="One identifier segment; dot segments, slashes, backslashes and percent escapes are rejected.",
    ),
    AfterValidator(lambda value: require_path_segment(value, "identifier")),
]


class UserContainer(OperationArguments):
    type: Literal["user"]
    login: PathSegment


ArtifactId = Annotated[
    PathSegment, Field(description="Artifact ID, for example ar.42.")
]
StepId = Annotated[
    PathSegment,
    Field(
        description="Step ID from the blueprint version workflow or artifact workflow.steps."
    ),
]
BlueprintId = Annotated[
    PathSegment,
    Field(description="Blueprint ID, for example bp.system.govern_project."),
]
VersionId = Annotated[
    PathSegment,
    Field(description="Blueprint version ID, for example bv.system.default."),
]
RoleId = Annotated[PathSegment, Field(description="Role ID, for example ro.reviewer.")]
CustomPageId = Annotated[
    PathSegment, Field(description="Custom page ID, for example cp.1.")
]
TimeSeriesId = Annotated[
    PathSegment, Field(description="Time series ID, for example ts.7.")
]
UploadedFileId = Annotated[
    PathSegment, Field(description="Uploaded file ID, for example uf.3.")
]
Login = Annotated[PathSegment, Field(description="User login.")]
GroupName = Annotated[PathSegment, Field(description="Group name.")]
NewIdentifier = Annotated[
    PathSegment,
    Field(
        description="New identifier using letters, digits, underscores or hyphens. Govern adds the type prefix."
    ),
]
DelegateUser = Annotated[
    UserContainer,
    Field(
        description="Delegate: {type: user, login}. Delegation accepts a single user only."
    ),
]
Comment = Annotated[
    str | None, Field(description="Optional comment recorded with the decision.")
]


def _replace_raw(definition, new_raw: dict[str, Any]):
    """Replace a mutable SDK definition in place so ``save()`` sends ``new_raw``."""
    raw = definition.get_raw()
    raw.clear()
    raw.update(new_raw)
    return definition


def _with_id(body: dict[str, Any], object_id: str) -> dict[str, Any]:
    """Add the ID the operation already names to a small metadata body.

    Govern refuses a blueprint, role or custom page body without its ID. Only
    these metadata bodies get it: for larger definitions the missing ID makes
    Govern refuse a wrong payload instead of saving it.
    """
    if "id" in body and body["id"] != object_id:
        raise ValueError("Definition ID must match the selected object")
    return {**body, "id": object_id}


def _version_state(version) -> dict[str, Any]:
    return {
        "definition": version.get_definition().get_raw(),
        "trace": version.get_trace().get_raw(),
    }


def _count_conditions(value: Any) -> tuple[int, int]:
    """Count non-empty visibility conditions, and the negated ones, anywhere in a definition."""
    total = negated = 0
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "visibilityCondition" and item:
                total += 1
                if isinstance(item, dict) and item.get("negateCondition"):
                    negated += 1
            sub_total, sub_negated = _count_conditions(item)
            total += sub_total
            negated += sub_negated
    elif isinstance(value, list):
        for item in value:
            sub_total, sub_negated = _count_conditions(item)
            total += sub_total
            negated += sub_negated
    return total, negated


def _definition_profile(definition: dict[str, Any]) -> dict[str, int]:
    conditions, negated = _count_conditions(definition)
    return {
        "visibility_conditions": conditions,
        "negated_conditions": negated,
        "fields": len(definition.get("fieldDefinitions") or {}),
        "hooks": len(definition.get("logicalHookList") or [])
        + len(definition.get("postLogicalHookList") or []),
        "actions": len(definition.get("actions") or {}),
    }


def _check_removals(
    before: dict[str, int], after: dict[str, int], allowed: set[str]
) -> None:
    """Refuse a save that silently drops conditions, fields, hooks or actions.

    The runtime read of a blueprint version has no visibility conditions, so
    saving it back through the designer deletes all of them without an error.
    """
    kind_of = {"negated_conditions": "visibility_conditions"}
    dropped = []
    kinds = []
    for key in before:
        kind = kind_of.get(key, key)
        if after[key] < before[key] and kind not in allowed:
            dropped.append(f"{key}: {before[key]} -> {after[key]}")
            if kind not in kinds:
                kinds.append(kind)
    if not dropped:
        return
    hint = ""
    if before["visibility_conditions"] and not after["visibility_conditions"]:
        hint = (
            " The definition has no visibility condition at all: it was probably read "
            "with for_edit=false (runtime view). Re-read with for_edit=true and apply the edit again."
        )
    raise ValueError(
        "Refused: this save would remove "
        + ", ".join(dropped)
        + ". If that removal is intended, pass allowed_removals with: "
        + ", ".join(kinds)
        + "."
        + hint
    )


def _signoff(client, artifact_id, step_id):
    return client.get_artifact(artifact_id).get_signoff(step_id)


def _admin_blueprint(client, blueprint_id):
    return client.get_blueprint_designer().get_blueprint(blueprint_id)


def _admin_version(client, blueprint_id, version_id):
    return _admin_blueprint(client, blueprint_id).get_version(version_id)


def _roles(client):
    return client.get_roles_permissions_handler()


def _pages(client):
    return client.get_custom_pages_handler()


# ---------------------------------------------------------------------------
# artifacts
# ---------------------------------------------------------------------------


_FIELD_FILTER_KEYS = {
    "condition_type",
    "condition",
    "field_id",
    "negate",
    "case_sensitive",
}
_SORT_KEYS = {"type", "direction", "fields"}
_SORT_FIELD_KEYS = {"blueprint_id", "field_id"}


def _require_known_keys(value: Any, allowed: set[str], label: str) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"Each {label} must be an object")
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ValueError(
            f"Unknown keys in {label}: {unknown}. Allowed: {sorted(allowed)}"
        )


async def search_artifacts(
    *,
    blueprint_ids: Annotated[
        list[Any] | None, Field(description="Blueprint IDs to keep.")
    ] = None,
    blueprint_version_ids: Annotated[
        list[Any] | None,
        Field(
            description="Blueprint version IDs to keep, each {blueprintId, versionId}."
        ),
    ] = None,
    artifact_ids: Annotated[
        list[Any] | None, Field(description="Artifact IDs to keep.")
    ] = None,
    field_filters: Annotated[
        list[Any] | None,
        Field(
            description="Field conditions, each {condition_type: EQUALS|CONTAINS|START_WITH|END_WITH, condition, field_id, negate, case_sensitive}; omit field_id for a global match across name and field values."
        ),
    ] = None,
    archived: Annotated[
        bool | None,
        Field(
            description="Filter by archived status: true for archived, false for unarchived. Omit to send no archived-status filter."
        ),
    ] = None,
    sort: Annotated[
        dict[str, Any] | None,
        Field(
            description="Sort: {type: name|workflow|field, direction: ASC|DESC, fields: [{blueprint_id, field_id}]}."
        ),
    ] = None,
    include_workflow: Annotated[
        bool | None,
        Field(
            description="Include step states, signoff statuses and the linked Dataiku URL when available."
        ),
    ] = None,
    page_size: Annotated[
        PositiveInt | None, Field(description="Batch size per request (default 20).")
    ] = None,
    max_results: Annotated[
        PositiveInt | None, Field(description="Maximum hits to return (default 100).")
    ] = None,
):
    """Search artifacts with optional blueprint, version, artifact, field and archived filters. Each hit holds id, name, blueprintVersionId and status; get_artifact returns fields and workflow."""

    def _run(client):
        # An empty ID list matches nothing; dropping the filter would match everything.
        if any(
            ids == [] for ids in (blueprint_ids, blueprint_version_ids, artifact_ids)
        ):
            return {"count": 0, "has_more": False, "hits": []}
        filters = []
        if blueprint_ids:
            filters.append(GovernArtifactFilterBlueprints(list(blueprint_ids)))
        if blueprint_version_ids:
            filters.append(
                GovernArtifactFilterBlueprintVersions(list(blueprint_version_ids))
            )
        if artifact_ids:
            filters.append(GovernArtifactFilterArtifacts(list(artifact_ids)))
        for field_filter in field_filters or []:
            if not isinstance(field_filter, dict) or not field_filter.get(
                "condition_type"
            ):
                raise ValueError("Each field_filters entry needs a condition_type")
            _require_known_keys(field_filter, _FIELD_FILTER_KEYS, "field_filters entry")
            filters.append(
                GovernArtifactFilterFieldValue(
                    field_filter["condition_type"],
                    condition=field_filter.get("condition"),
                    field_id=field_filter.get("field_id"),
                    negate_condition=field_filter.get("negate"),
                    case_sensitive=field_filter.get("case_sensitive"),
                )
            )
        if archived is not None:
            filters.append(GovernArtifactFilterArchivedStatus(bool(archived)))

        sdk_sort = None
        if sort:
            _require_known_keys(sort, _SORT_KEYS, "sort")
            sort_type = sort.get("type", "name")
            direction = sort.get("direction", "ASC")
            if sort_type == "name":
                sdk_sort = GovernArtifactSearchSortName(direction)
            elif sort_type == "workflow":
                sdk_sort = GovernArtifactSearchSortWorkflow(direction)
            elif sort_type == "field":
                for field in sort.get("fields") or []:
                    _require_known_keys(field, _SORT_FIELD_KEYS, "sort.fields entry")
                # The SDK puts these into the request body as given, so build them.
                fields = [
                    GovernArtifactSearchSortFieldDefinition(
                        field["blueprint_id"], field["field_id"]
                    ).build()
                    for field in sort.get("fields") or []
                ]
                if not fields:
                    raise ValueError("sort.fields is required when sort.type is field")
                sdk_sort = GovernArtifactSearchSortField(
                    fields=fields, direction=direction
                )
            else:
                raise ValueError("sort.type must be name, workflow or field")

        batch_size = int(page_size) if page_size is not None else 20
        limit = int(max_results) if max_results is not None else 100
        if batch_size <= 0 or limit <= 0:
            raise ValueError("page_size and max_results must be positive")

        request = client.new_artifact_search_request(
            GovernArtifactSearchQuery(
                artifact_filters=filters, artifact_search_sort=sdk_sort
            )
        )
        hits: list[dict[str, Any]] = []
        has_more = False
        while True:
            batch = request.fetch_next_batch(page_size=batch_size).get_response_hits()
            if not batch:
                break
            for hit in batch:
                if len(hits) >= limit:
                    has_more = True
                    break
                # A raw hit embeds the whole blueprint version (about 20 KB).
                raw = hit.get_raw()
                artifact = raw.get("artifact", {})
                summary = {
                    key: artifact[key]
                    for key in ("id", "name", "blueprintVersionId", "status")
                    if key in artifact
                }
                if include_workflow:
                    steps = (artifact.get("workflow") or {}).get("steps") or {}
                    summary["steps"] = {
                        key: step.get("status") for key, step in steps.items()
                    }
                    summary["signoffs"] = [
                        {
                            "step_id": signoff["signoffId"]["stepId"],
                            "status": signoff["status"],
                        }
                        for signoff in raw.get("signoffs") or []
                    ]
                    link = (raw.get("uiArtifactDetails") or {}).get("dataikuLink")
                    if link:
                        summary["dataiku_link"] = link
                hits.append(summary)
            if has_more or len(batch) < batch_size:
                break
        return {"count": len(hits), "has_more": has_more, "hits": hits}

    return await _execute(_run)


async def get_artifact(*, artifact_id: ArtifactId):
    """Get an artifact definition: name, fields, workflow state and blueprint version."""
    return await _execute(
        lambda client: client.get_artifact(artifact_id).get_definition().get_raw()
    )


class CreateArtifactArguments(OperationArguments):
    """Supply a complete definition or identify the blueprint version and name."""

    model_config = ConfigDict(
        json_schema_extra={
            "anyOf": [
                {
                    "required": ["definition"],
                    "properties": {"definition": {"type": "object"}},
                },
                {
                    "required": ["blueprint_id", "version_id", "name"],
                    "properties": {
                        key: {"type": "string", "minLength": 1}
                        for key in ("blueprint_id", "version_id", "name")
                    },
                },
            ]
        }
    )
    blueprint_id: NonEmpty | None = None
    version_id: NonEmpty | None = None
    name: NonEmpty | None = None
    fields: dict[str, Any] | None = None
    definition: dict[str, Any] | None = Field(
        default=None,
        description="Complete definition; takes precedence over individual fields.",
    )

    @model_validator(mode="after")
    def require_artifact_source(self):
        if self.definition is None and not (
            self.blueprint_id and self.version_id and self.name
        ):
            raise ValueError("Provide definition or blueprint_id, version_id and name")
        return self


async def create_artifact(
    *,
    blueprint_id: NonEmpty | None = None,
    version_id: NonEmpty | None = None,
    name: NonEmpty | None = None,
    fields: dict[str, Any] | None = None,
    definition: dict[str, Any] | None = None,
):
    """Create an artifact on an ACTIVE blueprint version."""

    def _run(client):
        stored_definition = definition
        if stored_definition is None:
            stored_definition = {
                "blueprintVersionId": {
                    "blueprintId": blueprint_id,
                    "versionId": version_id,
                },
                "name": name,
                "fields": fields or {},
            }
        return client.create_artifact(stored_definition).get_definition().get_raw()

    return await _execute(_run, write=True)


async def update_artifact(
    *,
    artifact_id: ArtifactId,
    definition: Annotated[
        dict[str, Any],
        Field(
            description="Edit the complete result of get_artifact, retaining its fields and workflow. For a rename or field edit use update_artifact_fields."
        ),
    ],
):
    """Replace an artifact using a complete, unredacted definition. Use update_artifact_fields for field edits and renames."""

    def _run(client):
        artifact = client.get_artifact(artifact_id)
        _replace_raw(artifact.get_definition(), definition).save()
        return artifact.get_definition().get_raw()

    return await _execute(_run, write=True)


async def update_artifact_fields(
    *,
    artifact_id: ArtifactId,
    fields: Annotated[
        dict[str, Any],
        Field(
            description="Map of stored field IDs to values. Read the blueprint fieldDefinitions for types and listConfig. A list replaces that field's list. For a rename alone pass {}."
        ),
    ],
    name: Annotated[str | None, Field(description="New artifact name.")] = None,
):
    """Merge field values (and optionally the name) into an artifact, preserving the rest."""

    def _run(client):
        artifact = client.get_artifact(artifact_id)
        definition = artifact.get_definition()
        raw = definition.get_raw()
        raw.setdefault("fields", {}).update(fields)
        if name:
            raw["name"] = name
        definition.save()
        return artifact.get_definition().get_raw()

    return await _execute(_run, write=True)


async def set_artifact_step_status(
    *,
    artifact_id: ArtifactId,
    step_id: StepId,
    status: Annotated[
        Literal["NOT_STARTED", "ONGOING", "FINISHED", "SKIPPED"],
        Field(description="Target step state."),
    ],
):
    """Change the status of one existing workflow step and inspect its signoff."""

    def _run(client):
        artifact = client.get_artifact(artifact_id)
        definition = artifact.get_definition()
        steps = definition.get_raw().get("workflow", {}).get("steps", {})
        if step_id not in steps:
            raise ValueError("The workflow step does not exist on this artifact.")
        steps[step_id]["status"] = status
        definition.save()
        persisted = artifact.get_definition().get_raw()["workflow"]["steps"][step_id]
        signoffs = [item.get_raw() for item in artifact.list_signoffs()]
        return {
            "step_id": step_id,
            "step": persisted,
            "signoffs": [
                item for item in signoffs if item["signoffId"]["stepId"] == step_id
            ],
        }

    return await _execute(_run, write=True)


async def delete_artifact(*, artifact_id: ArtifactId):
    """Delete an artifact."""

    def _run(client):
        client.get_artifact(artifact_id).delete()
        return {"deleted": artifact_id}

    return await _execute(_run, write=True)


# ---------------------------------------------------------------------------
# signoffs
# ---------------------------------------------------------------------------


async def list_signoffs(*, artifact_id: ArtifactId):
    """List the signoffs of an artifact with their step and status."""

    def _run(client):
        return [
            item.get_raw() for item in client.get_artifact(artifact_id).list_signoffs()
        ]

    return await _execute(_run)


async def get_signoff(*, artifact_id: ArtifactId, step_id: StepId):
    """Get a signoff definition: status, feedback responses and approver response."""
    return await _execute(
        lambda client: _signoff(client, artifact_id, step_id).get_definition().get_raw()
    )


async def get_signoff_details(*, artifact_id: ArtifactId, step_id: StepId):
    """Get a signoff with reviewer and approver membership resolved to users."""
    return await _execute(
        lambda client: _signoff(client, artifact_id, step_id).get_details().get_raw()
    )


async def create_signoff(*, artifact_id: ArtifactId, step_id: StepId):
    """Create the signoff of an ONGOING step whose blueprint version has a signoff configuration."""

    def _run(client):
        artifact = client.get_artifact(artifact_id)
        return artifact.create_signoff(step_id).get_definition().get_raw()

    return await _execute(_run, write=True)


async def update_signoff_status(
    *,
    artifact_id: ArtifactId,
    step_id: StepId,
    status: Annotated[
        Literal[
            "NOT_STARTED",
            "WAITING_FOR_FEEDBACK",
            "WAITING_FOR_APPROVAL",
            "APPROVED",
            "REJECTED",
            "ABANDONED",
        ],
        Field(description="Target signoff status."),
    ],
    users_to_notify: Annotated[
        list[Any] | None,
        Field(
            description="Feedback recipients: {userLogin, groupId}. Approval recipients: {userLogin}. Omitted or [] sends no notifications."
        ),
    ] = None,
    reload_conf_for_reset: Annotated[
        bool | None,
        Field(
            description="On NOT_STARTED, reload the configuration from the blueprint version and drop delegations."
        ),
    ] = None,
):
    """Move a signoff to NOT_STARTED, WAITING_FOR_FEEDBACK, WAITING_FOR_APPROVAL, APPROVED, REJECTED or ABANDONED."""

    def _run(client):
        signoff = _signoff(client, artifact_id, step_id)
        signoff.update_status(
            status,
            users_to_notify=users_to_notify or [],
            reload_conf_for_reset=bool(reload_conf_for_reset),
        )
        return signoff.get_definition().get_raw()

    return await _execute(_run, write=True)


async def list_signoff_feedbacks(*, artifact_id: ArtifactId, step_id: StepId):
    """List the feedback responses recorded on a signoff."""
    return await _execute(
        lambda client: [
            item.get_raw()
            for item in _signoff(client, artifact_id, step_id).list_feedbacks()
        ]
    )


FeedbackId = Annotated[PathSegment, Field(description="Feedback response ID.")]
FeedbackStatus = Annotated[
    Literal["APPROVED", "MINOR_ISSUE", "MAJOR_ISSUE"],
    Field(description="Feedback status: APPROVED, MINOR_ISSUE or MAJOR_ISSUE."),
]
ApprovalStatus = Annotated[
    Literal["APPROVED", "REJECTED", "ABANDONED"],
    Field(description="Approval status: APPROVED, REJECTED or ABANDONED."),
]


async def get_signoff_feedback(
    *, artifact_id: ArtifactId, step_id: StepId, feedback_id: FeedbackId
):
    """Get one feedback response of a signoff."""
    return await _execute(
        lambda client: (
            _signoff(client, artifact_id, step_id)
            .get_feedback(feedback_id)
            .get_definition()
            .get_raw()
        )
    )


async def add_signoff_feedback(
    *,
    artifact_id: ArtifactId,
    step_id: StepId,
    group_id: Annotated[
        NonEmpty, Field(description="Feedback group ID from the signoff configuration.")
    ],
    status: FeedbackStatus,
    comment: Comment = None,
):
    """Record a feedback response as the authenticated user, in a feedback group."""

    def _run(client):
        feedback = _signoff(client, artifact_id, step_id).add_feedback(
            group_id, status, comment=comment
        )
        return feedback.get_definition().get_raw()

    return await _execute(_run, write=True)


async def update_signoff_feedback(
    *,
    artifact_id: ArtifactId,
    step_id: StepId,
    feedback_id: FeedbackId,
    status: FeedbackStatus,
    comment: Comment = None,
):
    """Change the status or comment of an existing feedback response."""

    def _run(client):
        definition = (
            _signoff(client, artifact_id, step_id)
            .get_feedback(feedback_id)
            .get_definition()
        )
        raw = definition.get_raw()
        raw["status"] = status
        if comment is not None:
            raw["comment"] = comment
        definition.save()
        return definition.get_raw()

    return await _execute(_run, write=True)


async def delete_signoff_feedback(
    *, artifact_id: ArtifactId, step_id: StepId, feedback_id: FeedbackId
):
    """Delete a feedback response; the signoff must be WAITING_FOR_FEEDBACK."""

    def _run(client):
        _signoff(client, artifact_id, step_id).get_feedback(feedback_id).delete()
        return {"deleted": feedback_id}

    return await _execute(_run, write=True)


async def delegate_signoff_feedback(
    *,
    artifact_id: ArtifactId,
    step_id: StepId,
    group_id: Annotated[NonEmpty, Field(description="Feedback group ID.")],
    users_container: DelegateUser,
):
    """Add a delegated reviewer (one user) to a feedback group of a signoff."""

    def _run(client):
        signoff = _signoff(client, artifact_id, step_id)
        signoff.delegate_feedback(group_id, users_container.model_dump())
        return signoff.get_details().get_raw()

    return await _execute(_run, write=True)


async def get_signoff_approval(*, artifact_id: ArtifactId, step_id: StepId):
    """Get the approver response of a signoff."""
    return await _execute(
        lambda client: (
            _signoff(client, artifact_id, step_id)
            .get_approval()
            .get_definition()
            .get_raw()
        )
    )


async def add_signoff_approval(
    *,
    artifact_id: ArtifactId,
    step_id: StepId,
    status: ApprovalStatus,
    comment: Comment = None,
):
    """Record the final approval decision as the authenticated user."""

    def _run(client):
        signoff = _signoff(client, artifact_id, step_id)
        signoff.add_approval(status, comment=comment)
        return signoff.get_approval().get_definition().get_raw()

    return await _execute(_run, write=True)


async def update_signoff_approval(
    *,
    artifact_id: ArtifactId,
    step_id: StepId,
    status: ApprovalStatus,
    comment: Comment = None,
):
    """Change the status or comment of the recorded approval."""

    def _run(client):
        definition = (
            _signoff(client, artifact_id, step_id).get_approval().get_definition()
        )
        raw = definition.get_raw()
        raw["status"] = status
        if comment is not None:
            raw["comment"] = comment
        definition.save()
        return definition.get_raw()

    return await _execute(_run, write=True)


async def delete_signoff_approval(*, artifact_id: ArtifactId, step_id: StepId):
    """Delete the recorded approval; the signoff must be APPROVED, REJECTED or ABANDONED."""

    def _run(client):
        _signoff(client, artifact_id, step_id).get_approval().delete()
        return {
            "deleted": "approval",
            "artifact_id": artifact_id,
            "step_id": step_id,
        }

    return await _execute(_run, write=True)


async def delegate_signoff_approval(
    *, artifact_id: ArtifactId, step_id: StepId, users_container: DelegateUser
):
    """Add a delegated approver (one user) to a signoff."""

    def _run(client):
        signoff = _signoff(client, artifact_id, step_id)
        signoff.delegate_approval(users_container.model_dump())
        return signoff.get_details().get_raw()

    return await _execute(_run, write=True)


async def get_signoff_recurrence(*, artifact_id: ArtifactId, step_id: StepId):
    """Get the recurrence (scheduled reset) configuration of a signoff."""
    return await _execute(
        lambda client: (
            _signoff(client, artifact_id, step_id)
            .get_recurrence_configuration()
            .get_raw()
        )
    )


async def update_signoff_recurrence(
    *,
    artifact_id: ArtifactId,
    step_id: StepId,
    configuration: Annotated[
        dict[str, Any],
        Field(
            description="Edit the result of get_signoff_recurrence: activated, days, weeks, months, years, reloadConf. An active schedule needs a positive interval."
        ),
    ],
):
    """Replace the recurrence configuration of a signoff: {activated, days, weeks, months, years, reloadConf}."""

    def _run(client):
        recurrence = _signoff(
            client, artifact_id, step_id
        ).get_recurrence_configuration()
        _replace_raw(recurrence, configuration).save()
        return recurrence.get_raw()

    return await _execute(_run, write=True)


# ---------------------------------------------------------------------------
# blueprints
# ---------------------------------------------------------------------------


async def list_blueprints():
    """List readable blueprints; each item nests the blueprint under 'blueprint'."""
    return await _execute(
        lambda client: [item.get_raw() for item in client.list_blueprints()]
    )


async def get_blueprint(*, blueprint_id: BlueprintId):
    """Get a blueprint: name, icon and colors."""
    return await _execute(
        lambda client: client.get_blueprint(blueprint_id).get_definition().get_raw()
    )


async def list_blueprint_versions(
    *,
    blueprint_id: BlueprintId,
    include_drafts: Annotated[
        bool | None,
        Field(
            description="Use the blueprint designer listing, which also returns DRAFT versions. Needs blueprint designer rights."
        ),
    ] = None,
):
    """List the versions of a blueprint with their status. Set include_drafts to also list DRAFT versions."""

    def _run(client):
        if include_drafts:
            blueprint = _admin_blueprint(client, blueprint_id)
        else:
            blueprint = client.get_blueprint(blueprint_id)
        return [item.get_raw() for item in blueprint.list_versions()]

    return await _execute(_run)


async def get_blueprint_version(
    *,
    blueprint_id: BlueprintId,
    version_id: VersionId,
    for_edit: Annotated[
        bool | None,
        Field(
            description=(
                "Default true: the complete designer definition, including drafts and "
                "visibility conditions. Needs blueprint designer rights. Set false only "
                "to read without those rights: that runtime view omits every visibility "
                "condition and must never be saved back."
            )
        ),
    ] = True,
):
    """Get a blueprint version definition (fields, workflow, views, hooks, visibility conditions) and its trace (status, origin)."""

    def _run(client):
        if for_edit is not False:
            return _version_state(_admin_version(client, blueprint_id, version_id))
        version = client.get_blueprint(blueprint_id).get_version(version_id)
        return {
            **_version_state(version),
            "read": "runtime",
            "warning": (
                "Runtime view: visibility conditions are omitted. Do not pass this "
                "definition to update_blueprint_version."
            ),
        }

    return await _execute(_run)


async def create_blueprint(
    *,
    new_identifier: NewIdentifier,
    blueprint: Annotated[
        dict[str, Any],
        Field(
            description="New metadata: name, icon, color and optional backgroundColor; omit id."
        ),
    ],
):
    """Create a blueprint (designer). The body holds name, icon, color and backgroundColor, no id."""

    def _run(client):
        designer = client.get_blueprint_designer()
        target_blueprint = designer.create_blueprint(new_identifier, blueprint)
        return target_blueprint.get_definition().get_raw()

    return await _execute(_run, write=True)


async def update_blueprint(
    *,
    blueprint_id: BlueprintId,
    blueprint: Annotated[
        dict[str, Any],
        Field(
            description="Edit the full metadata from get_blueprint, retaining the icon and colors when renaming."
        ),
    ],
):
    """Replace the blueprint metadata (name, icon, colors); versions are edited separately."""

    def _run(client):
        target_blueprint = _admin_blueprint(client, blueprint_id)
        _replace_raw(
            target_blueprint.get_definition(), _with_id(blueprint, blueprint_id)
        ).save()
        return target_blueprint.get_definition().get_raw()

    return await _execute(_run, write=True)


async def delete_blueprint(*, blueprint_id: BlueprintId):
    """Delete a blueprint; its versions must hold no artifacts."""

    def _run(client):
        _admin_blueprint(client, blueprint_id).delete()
        return {"deleted": blueprint_id}

    return await _execute(_run, write=True)


async def create_blueprint_version(
    *,
    blueprint_id: BlueprintId,
    new_identifier: NewIdentifier,
    name: Annotated[
        str | None, Field(description="Display name of the version.")
    ] = None,
    origin_version_id: Annotated[
        str | None,
        Field(description="Version to copy fields, workflow and views from."),
    ] = None,
):
    """Create a DRAFT blueprint version, optionally forked from an origin version."""

    def _run(client):
        version = _admin_blueprint(client, blueprint_id).create_version(
            new_identifier,
            name=name,
            origin_version_id=origin_version_id,
        )
        return _version_state(version)

    return await _execute(_run, write=True)


async def update_blueprint_version(
    *,
    blueprint_id: BlueprintId,
    version_id: VersionId,
    definition: Annotated[
        dict[str, Any],
        Field(
            description="Read get_blueprint_version with for_edit=true. Edit result.definition, retaining IDs and unrelated fields, workflow, UI, actions and hooks. Use the blueprint skill guide for nested layout examples."
        ),
    ],
    danger_zone_accepted: Annotated[
        bool | None,
        Field(
            description="Save although artifacts use this version; they are migrated and can lose field data."
        ),
    ] = None,
    allowed_removals: Annotated[
        list[Literal["visibility_conditions", "fields", "hooks", "actions"]] | None,
        Field(
            description=(
                "Kinds of element this edit is meant to remove. Without it, a save that "
                "lowers the number of visibility conditions, fields, hooks or actions is refused."
            )
        ),
    ] = None,
):
    """Replace a blueprint version definition; a version with artifacts needs danger_zone_accepted, which migrates them and can discard field data. Refuses to remove conditions, fields, hooks or actions unless allowed_removals names them."""

    def _run(client):
        if "definition" in definition and "trace" in definition:
            raise ValueError(
                "Pass the 'definition' object of get_blueprint_version, not the whole "
                "result: saving the result would erase the version's fields and workflow."
            )
        version = _admin_version(client, blueprint_id, version_id)
        current = version.get_definition()
        _check_removals(
            _definition_profile(current.get_raw()),
            _definition_profile(definition),
            set(allowed_removals or ()),
        )
        stored_definition = _replace_raw(current, definition)
        stored_definition.save(danger_zone_accepted=danger_zone_accepted)
        return _version_state(version)

    return await _execute(_run, write=True)


async def set_blueprint_version_status(
    *,
    blueprint_id: BlueprintId,
    version_id: VersionId,
    status: Annotated[
        Literal["DRAFT", "ACTIVE", "ARCHIVED"], Field(description="Target status.")
    ],
):
    """Set a blueprint version status: DRAFT, ACTIVE or ARCHIVED."""

    def _run(client):
        version = _admin_version(client, blueprint_id, version_id)
        version.get_trace().set_status(status)
        return version.get_trace().get_raw()

    return await _execute(_run, write=True)


async def delete_blueprint_version(*, blueprint_id: BlueprintId, version_id: VersionId):
    """Delete a blueprint version; it must hold no artifacts."""

    def _run(client):
        _admin_version(client, blueprint_id, version_id).delete()
        return {"deleted": version_id, "blueprint_id": blueprint_id}

    return await _execute(_run, write=True)


async def list_signoff_configurations(
    *, blueprint_id: BlueprintId, version_id: VersionId
):
    """List the signoff configurations (review gates) of a blueprint version."""

    def _run(client):
        return [
            item.get_raw()
            for item in _admin_version(
                client, blueprint_id, version_id
            ).list_signoff_configurations()
        ]

    return await _execute(_run)


async def get_signoff_configuration(
    *, blueprint_id: BlueprintId, version_id: VersionId, step_id: StepId
):
    """Get the signoff configuration of one workflow step."""

    def _run(client):
        configuration = _admin_version(
            client, blueprint_id, version_id
        ).get_signoff_configuration(step_id)
        return configuration.get_definition().get_raw()

    return await _execute(_run)


async def create_signoff_configuration(
    *,
    blueprint_id: BlueprintId,
    version_id: VersionId,
    step_id: StepId,
    configuration: Annotated[
        dict[str, Any],
        Field(
            description="Gate for this step: title, description, mandatory, feedbackUsersGroups, approvers and optional recurrenceConfiguration. Omit id on create."
        ),
    ],
):
    """Create a review gate on a workflow step: {title, mandatory, feedbackUsersGroups, approvers, recurrenceConfiguration}, no id."""

    def _run(client):
        gate = _admin_version(
            client, blueprint_id, version_id
        ).create_signoff_configuration(step_id, configuration)
        return gate.get_definition().get_raw()

    return await _execute(_run, write=True)


async def update_signoff_configuration(
    *,
    blueprint_id: BlueprintId,
    version_id: VersionId,
    step_id: StepId,
    configuration: Annotated[
        dict[str, Any],
        Field(
            description="Edit the complete result of get_signoff_configuration for this version and step, preserving its ID, other participants and recurrence."
        ),
    ],
):
    """Replace the signoff configuration of a workflow step."""

    def _run(client):
        gate = _admin_version(
            client, blueprint_id, version_id
        ).get_signoff_configuration(step_id)
        _replace_raw(gate.get_definition(), configuration).save()
        return gate.get_definition().get_raw()

    return await _execute(_run, write=True)


async def delete_signoff_configuration(
    *, blueprint_id: BlueprintId, version_id: VersionId, step_id: StepId
):
    """Delete the signoff configuration of a workflow step."""

    def _run(client):
        _admin_version(client, blueprint_id, version_id).get_signoff_configuration(
            step_id
        ).delete()
        return {
            "deleted": step_id,
            "blueprint_id": blueprint_id,
            "version_id": version_id,
        }

    return await _execute(_run, write=True)


# ---------------------------------------------------------------------------
# roles
# ---------------------------------------------------------------------------


async def list_roles():
    """List roles."""
    return await _execute(
        lambda client: [item.get_raw() for item in _roles(client).list_roles()]
    )


async def get_role(*, role_id: RoleId):
    """Get a role definition."""
    return await _execute(
        lambda client: _roles(client).get_role(role_id).get_definition().get_raw()
    )


async def create_role(
    *,
    new_identifier: NewIdentifier,
    role: Annotated[
        dict[str, Any], Field(description="Role definition without an id.")
    ],
):
    """Create a role: {label, description}."""

    def _run(client):
        return (
            _roles(client).create_role(new_identifier, role).get_definition().get_raw()
        )

    return await _execute(_run, write=True)


async def update_role(
    *,
    role_id: RoleId,
    role: Annotated[
        dict[str, Any],
        Field(
            description="Edit the full result of get_role, including label and description."
        ),
    ],
):
    """Replace a role definition."""

    def _run(client):
        target_role = _roles(client).get_role(role_id)
        _replace_raw(target_role.get_definition(), _with_id(role, role_id)).save()
        return target_role.get_definition().get_raw()

    return await _execute(_run, write=True)


async def delete_role(*, role_id: RoleId):
    """Delete a role."""

    def _run(client):
        _roles(client).get_role(role_id).delete()
        return {"deleted": role_id}

    return await _execute(_run, write=True)


async def list_role_assignments():
    """List the role assignments of every blueprint."""
    return await _execute(
        lambda client: [
            item.get_raw() for item in _roles(client).list_role_assignments()
        ]
    )


async def get_role_assignments(*, blueprint_id: BlueprintId):
    """Get the role assignments of a blueprint: roleAssignmentsRules keyed by role ID."""

    def _run(client):
        return (
            _roles(client).get_role_assignments(blueprint_id).get_definition().get_raw()
        )

    return await _execute(_run)


async def create_role_assignments(
    *,
    role_assignments: Annotated[
        dict[str, Any], Field(description="Role assignments including blueprintId.")
    ],
):
    """Create the role assignments of a blueprint: {blueprintId, roleAssignmentsRules}."""

    def _run(client):
        assignments = _roles(client).create_role_assignments(role_assignments)
        return assignments.get_definition().get_raw()

    return await _execute(_run, write=True)


async def update_role_assignments(
    *,
    blueprint_id: BlueprintId,
    role_assignments: Annotated[
        dict[str, Any],
        Field(
            description="Edit the result of get_role_assignments. roleAssignmentsRules maps role IDs to lists of rules; retain unrelated entries and inheritance settings."
        ),
    ],
):
    """Replace the role assignments of a blueprint; preserve the other roles' rules."""

    def _run(client):
        assignments = _roles(client).get_role_assignments(blueprint_id)
        _replace_raw(assignments.get_definition(), role_assignments).save()
        return assignments.get_definition().get_raw()

    return await _execute(_run, write=True)


async def delete_role_assignments(*, blueprint_id: BlueprintId):
    """Delete every role assignment of a blueprint."""

    def _run(client):
        _roles(client).get_role_assignments(blueprint_id).delete()
        return {"deleted": "role_assignments", "blueprint_id": blueprint_id}

    return await _execute(_run, write=True)


async def get_default_blueprint_permissions():
    """Get the default permissions applied to blueprints without their own."""
    return await _execute(
        lambda client: _roles(client).get_default_permissions_definition().get_raw()
    )


async def update_default_blueprint_permissions(
    *,
    permissions: Annotated[
        dict[str, Any],
        Field(
            description="Edit the complete result of get_default_blueprint_permissions. These defaults apply across blueprints that inherit permissions."
        ),
    ],
):
    """Replace the default blueprint permissions."""

    def _run(client):
        definition = _roles(client).get_default_permissions_definition()
        _replace_raw(definition, permissions).save()
        return _roles(client).get_default_permissions_definition().get_raw()

    return await _execute(_run, write=True)


async def list_blueprint_permissions():
    """List the blueprints that carry their own permissions."""
    return await _execute(
        lambda client: [
            item.get_raw() for item in _roles(client).list_blueprint_permissions()
        ]
    )


async def get_blueprint_permissions(*, blueprint_id: BlueprintId):
    """Get the permissions of a blueprint."""

    def _run(client):
        return (
            _roles(client)
            .get_blueprint_permissions(blueprint_id)
            .get_definition()
            .get_raw()
        )

    return await _execute(_run)


async def create_blueprint_permissions(
    *,
    blueprint_permissions: Annotated[
        dict[str, Any],
        Field(
            description="Start from get_default_blueprint_permissions, apply the intended overrides and set blueprintId. everyonePermissions and rolePermissions are top-level keys."
        ),
    ],
):
    """Create the permissions of a blueprint: {blueprintId, everyonePermissions, rolePermissions}."""

    def _run(client):
        permissions = _roles(client).create_blueprint_permissions(blueprint_permissions)
        return permissions.get_definition().get_raw()

    return await _execute(_run, write=True)


async def update_blueprint_permissions(
    *,
    blueprint_id: BlueprintId,
    blueprint_permissions: Annotated[
        dict[str, Any],
        Field(
            description="Edit the full result of get_blueprint_permissions for this blueprint. Keep unrelated roles, field exceptions and permissions."
        ),
    ],
):
    """Replace the permissions of a blueprint."""

    def _run(client):
        permissions = _roles(client).get_blueprint_permissions(blueprint_id)
        _replace_raw(permissions.get_definition(), blueprint_permissions).save()
        return permissions.get_definition().get_raw()

    return await _execute(_run, write=True)


async def delete_blueprint_permissions(*, blueprint_id: BlueprintId):
    """Delete the permissions of a blueprint so the defaults apply again."""

    def _run(client):
        _roles(client).get_blueprint_permissions(blueprint_id).delete()
        return {"deleted": "blueprint_permissions", "blueprint_id": blueprint_id}

    return await _execute(_run, write=True)


# ---------------------------------------------------------------------------
# custom pages
# ---------------------------------------------------------------------------


async def list_custom_pages():
    """List the custom pages visible to the authenticated user."""
    return await _execute(
        lambda client: [item.get_raw() for item in client.list_custom_pages()]
    )


async def get_custom_page(*, custom_page_id: CustomPageId):
    """Get a custom page as the authenticated user sees it."""
    return await _execute(
        lambda client: client.get_custom_page(custom_page_id).get_definition().get_raw()
    )


async def get_custom_page_definition(*, custom_page_id: CustomPageId):
    """Get the editable definition of a custom page (designer)."""

    def _run(client):
        return _pages(client).get_custom_page(custom_page_id).get_definition().get_raw()

    return await _execute(_run)


async def create_custom_page(
    *,
    new_identifier: NewIdentifier,
    custom_page: Annotated[
        dict[str, Any],
        Field(
            description="Read get_custom_page_definition for a page of the same type. Omit id, set the requested name and visibility, and edit its type-specific settings."
        ),
    ],
):
    """Create a custom page; copy the definition shape from an existing page of the same type."""

    def _run(client):
        page = _pages(client).create_custom_page(new_identifier, custom_page)
        return page.get_definition().get_raw()

    return await _execute(_run, write=True)


async def update_custom_page(
    *,
    custom_page_id: CustomPageId,
    custom_page: Annotated[
        dict[str, Any],
        Field(
            description="Edit the complete designer result from get_custom_page_definition. Preserve the type, visibility and unrelated settings."
        ),
    ],
):
    """Replace a custom page definition."""

    def _run(client):
        page = _pages(client).get_custom_page(custom_page_id)
        _replace_raw(
            page.get_definition(), _with_id(custom_page, custom_page_id)
        ).save()
        return page.get_definition().get_raw()

    return await _execute(_run, write=True)


async def delete_custom_page(*, custom_page_id: CustomPageId):
    """Delete a custom page."""

    def _run(client):
        _pages(client).get_custom_page(custom_page_id).delete()
        return {"deleted": custom_page_id}

    return await _execute(_run, write=True)


async def get_custom_pages_order():
    """Get the display order of the custom pages as a list of IDs."""
    return await _execute(lambda client: _pages(client).get_custom_pages_order())


async def update_custom_pages_order(
    *,
    order: Annotated[list[Any], Field(description="Custom page IDs in display order.")],
):
    """Set the display order of the custom pages; the list must contain every page ID."""
    return await _execute(
        lambda client: _pages(client).save_custom_pages_order(list(order)), write=True
    )


# ---------------------------------------------------------------------------
# time series
# ---------------------------------------------------------------------------

Datapoints = Annotated[
    list[Any] | None,
    Field(
        description="Datapoints, each {timestamp: epoch milliseconds, value: JSON value}."
    ),
]
MinTimestamp = Annotated[
    int | None, Field(description="Lower bound, epoch milliseconds.")
]
MaxTimestamp = Annotated[
    int | None, Field(description="Upper bound, epoch milliseconds.")
]


async def create_time_series(*, datapoints: Datapoints = None):
    """Create a time series, optionally with initial datapoints; returns its ID."""

    def _run(client):
        points = list(datapoints or [])
        time_series = client.create_time_series(datapoints=points)
        return {"time_series_id": time_series.time_series_id, "datapoints": len(points)}

    return await _execute(_run, write=True)


async def get_time_series_values(
    *,
    time_series_id: TimeSeriesId,
    min_timestamp: MinTimestamp = None,
    max_timestamp: MaxTimestamp = None,
):
    """Get the datapoints of a time series, optionally within a timestamp window."""

    def _run(client):
        return client.get_time_series(time_series_id).get_values(
            min_timestamp=min_timestamp, max_timestamp=max_timestamp
        )

    return await _execute(_run)


async def push_time_series_values(
    *,
    time_series_id: TimeSeriesId,
    datapoints: Annotated[
        list[Any],
        Field(
            description="Datapoints, each {timestamp: epoch milliseconds, value: JSON value}."
        ),
    ],
    upsert: Annotated[
        bool | None, Field(description="Overwrite existing timestamps (default false).")
    ] = None,
):
    """Push datapoints into a time series; upsert overwrites existing timestamps."""

    def _run(client):
        points = list(datapoints)
        client.get_time_series(time_series_id).push_values(
            points, upsert=upsert is True
        )
        return {"time_series_id": time_series_id, "pushed": len(points)}

    return await _execute(_run, write=True)


class DeleteTimeSeriesArguments(OperationArguments):
    time_series_id: TimeSeriesId
    min_timestamp: MinTimestamp = None
    max_timestamp: MaxTimestamp = None
    delete_all: bool = Field(
        default=False,
        description="Supply at least one timestamp bound, or set delete_all=true with no bounds to clear all datapoints.",
    )

    @model_validator(mode="after")
    def explicit_range(self):
        unbounded = self.min_timestamp is None and self.max_timestamp is None
        if unbounded != self.delete_all:
            raise ValueError("Use a timestamp range or delete_all=true, not both")
        if (
            self.min_timestamp is not None
            and self.max_timestamp is not None
            and self.min_timestamp > self.max_timestamp
        ):
            raise ValueError("min_timestamp must not exceed max_timestamp")
        return self


async def delete_time_series_values(
    *,
    time_series_id: PathSegment,
    min_timestamp: int | None = None,
    max_timestamp: int | None = None,
    delete_all: bool = False,
):
    """Delete datapoints of a time series within a window, or all of them without bounds."""

    def _run(client):
        client.get_time_series(time_series_id).delete(
            min_timestamp=min_timestamp, max_timestamp=max_timestamp
        )
        return {
            "time_series_id": time_series_id,
            "deleted": True,
            "min_timestamp": min_timestamp,
            "max_timestamp": max_timestamp,
        }

    return await _execute(_run, write=True)


# ---------------------------------------------------------------------------
# files
# ---------------------------------------------------------------------------


async def upload_file(
    *,
    file_path: Annotated[
        NonEmpty, Field(description="Local path of the file to upload.")
    ],
    file_name: Annotated[
        str | None,
        Field(description="Name stored in Govern (default: the local file name)."),
    ] = None,
):
    """Upload a local file; attach the returned ID to an UPLOADED_FILE field afterwards."""

    def _run(client):
        path = os.path.realpath(
            os.path.expanduser(require_non_empty_string(file_path, "file_path"))
        )
        if not os.path.isfile(path):
            raise FileNotFoundError(f"File not found: {path}")
        upload_name = file_name or os.path.basename(path)
        with open(path, "rb") as handle:
            uploaded = client.upload_file(upload_name, handle)
        return uploaded.get_description()

    return await _execute(_run, write=True)


async def get_uploaded_file(*, uploaded_file_id: UploadedFileId):
    """Get the stored file metadata, including its ID, name and type."""
    return await _execute(
        lambda client: client.get_uploaded_file(uploaded_file_id).get_description()
    )


async def download_uploaded_file(
    *,
    uploaded_file_id: UploadedFileId,
    output_path: Annotated[NonEmpty, Field(description="Local destination path.")],
    overwrite: Annotated[
        bool | None, Field(description="Replace an existing destination file.")
    ] = None,
):
    """Download an uploaded file to a local path; never overwrites unless overwrite is true."""

    def _run(client):
        destination = require_non_empty_string(output_path, "output_path")
        replace_existing = bool(overwrite)
        absolute_path = os.path.realpath(os.path.expanduser(destination))
        parent = os.path.dirname(absolute_path)
        if not os.path.isdir(parent):
            raise FileNotFoundError(f"Destination directory does not exist: {parent}")
        if os.path.lexists(absolute_path) and not replace_existing:
            raise FileExistsError(
                f"Destination already exists: {absolute_path}. Set overwrite=true to replace it."
            )
        uploaded = client.get_uploaded_file(uploaded_file_id)
        description = uploaded.get_description()
        stream = uploaded.download()
        temporary_path = None
        digest = hashlib.sha256()
        size = 0
        try:
            with tempfile.NamedTemporaryFile(
                prefix=".govern-file-", suffix=".tmp", dir=parent, delete=False
            ) as handle:
                temporary_path = handle.name
                while True:
                    # The raw stream keeps any gzip encoding unless asked to decode.
                    chunk = stream.read(_CHUNK_SIZE, decode_content=True)
                    if not chunk:
                        break
                    handle.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
            if os.path.lexists(absolute_path) and not replace_existing:
                raise FileExistsError(
                    f"Destination already exists: {absolute_path}. Set overwrite=true to replace it."
                )
            if replace_existing:
                os.replace(temporary_path, absolute_path)
            else:
                os.link(temporary_path, absolute_path)
                os.unlink(temporary_path)
            temporary_path = None
        finally:
            close = getattr(stream, "close", None)
            if close is not None:
                close()
            if temporary_path is not None:
                try:
                    os.unlink(temporary_path)
                except FileNotFoundError:
                    pass
        return {
            "uploaded_file_id": uploaded_file_id,
            "output_path": absolute_path,
            "size_bytes": size,
            "sha256": digest.hexdigest(),
            "description": description,
        }

    return await _execute(_run, write=True)


async def delete_uploaded_file(*, uploaded_file_id: UploadedFileId):
    """Delete an uploaded file."""

    def _run(client):
        client.get_uploaded_file(uploaded_file_id).delete()
        return {"deleted": uploaded_file_id}

    return await _execute(_run, write=True)


# ---------------------------------------------------------------------------
# users and groups
# ---------------------------------------------------------------------------


async def get_licensing_status(
    *,
    include_profile_capabilities: Annotated[
        bool, Field(description="Include capability flags for each licensed profile.")
    ] = False,
):
    """Check Govern license validity and profile capacity before assigning a profile (admin)."""
    return await _execute(
        lambda client: summarize_licensing_status(
            client.get_licensing_status(), include_profile_capabilities
        )
    )


async def list_users(
    *,
    include_settings: Annotated[
        bool | None, Field(description="Include full settings per user.")
    ] = None,
):
    """List basic directory entries; include_settings requires admin access."""

    def _run(client):
        if include_settings:
            return client.list_users(as_objects=False, include_settings=True)
        return [
            {"login": user.login, "displayName": user.display_name}
            for user in client.list_users_info()
        ]

    return await _execute(_run)


async def get_user(*, login: Login):
    """Get a user's settings (admin)."""
    return await _execute(
        lambda client: client.get_user(login).get_settings().get_raw()
    )


async def create_user(
    *,
    login: Login,
    password: Annotated[
        str | None, Field(description="Password; required for LOCAL users.")
    ] = None,
    display_name: Annotated[str | None, Field(description="Display name.")] = None,
    source_type: Annotated[
        str | None,
        Field(
            description="User source, e.g. LOCAL (default), LOCAL_NO_AUTH or LDAP; select a source configured on this instance."
        ),
    ] = None,
    groups: Annotated[list[Any] | None, Field(description="Group names.")] = None,
    profile: Annotated[
        str | None,
        Field(
            description="Always pass an explicit profile from govern.get_licensing_status, e.g. GOVERNANCE_MANAGER for a reviewer. Omitting it sends the legacy SDK default DATA_SCIENTIST."
        ),
    ] = None,
    email: Annotated[str | None, Field(description="Email address.")] = None,
):
    """Create a Govern user (admin)."""

    def _run(client):
        options = {
            "display_name": display_name,
            "source_type": source_type,
            "groups": groups,
            "profile": profile,
            "email": email,
        }
        kwargs = {key: value for key, value in options.items() if value is not None}
        user = client.create_user(login, password, **kwargs)
        return user.get_settings().get_raw()

    return await _execute(_run, write=True)


async def update_user(
    *,
    login: Login,
    settings: Annotated[
        dict[str, Any],
        Field(
            description="Top-level keys from get_user, e.g. displayName, email, groups, enabled, userProfile. Supplying groups replaces the full membership list."
        ),
    ],
):
    """Merge top-level keys (displayName, email, groups, enabled, userProfile, ...) into a user's settings."""

    def _run(client):
        user = client.get_user(login)
        user_settings = user.get_settings()
        user_settings.get_raw().update(settings)
        user_settings.save()
        return user.get_settings().get_raw()

    return await _execute(_run, write=True)


async def delete_user(
    *,
    login: Login,
    allow_self_deletion: Annotated[
        bool | None, Field(description="Allow deleting the authenticated user.")
    ] = None,
):
    """Delete a Govern user (admin)."""

    def _run(client):
        client.get_user(login).delete(allow_self_deletion=bool(allow_self_deletion))
        return {"deleted": login}

    return await _execute(_run, write=True)


async def get_own_user():
    """Get settings for the authenticated Govern user. To identify a global API key acting as itself, use get_auth_info."""
    return await _execute(lambda client: client.get_own_user().get_settings().get_raw())


async def list_groups(
    *,
    include_settings: Annotated[
        bool | None, Field(description="Include admin group definitions.")
    ] = None,
):
    """List basic group directory entries; include_settings requires admin access."""

    def _run(client):
        if include_settings:
            return client.list_groups()
        return [{"name": group.name} for group in client.list_groups_info()]

    return await _execute(_run)


async def get_group(*, name: GroupName):
    """Get a group definition (admin)."""
    return await _execute(lambda client: client.get_group(name).get_definition())


async def create_group(
    *,
    name: GroupName,
    description: Annotated[str | None, Field(description="Group description.")] = None,
    source_type: Annotated[
        str | None, Field(description="LOCAL (default) or LDAP.")
    ] = None,
):
    """Create a Govern group (admin)."""

    def _run(client):
        options = {"description": description, "source_type": source_type}
        kwargs = {key: value for key, value in options.items() if value is not None}
        return client.create_group(name, **kwargs).get_definition()

    return await _execute(_run, write=True)


async def update_group(
    *,
    name: GroupName,
    definition: Annotated[
        dict[str, Any],
        Field(
            description="Top-level keys from get_group, e.g. description, admin or isGovernArchitect. Supply only the settings to change."
        ),
    ],
):
    """Merge top-level keys (description, isGovernArchitect, ...) into a group definition."""

    def _run(client):
        group = client.get_group(name)
        stored_definition = group.get_definition()
        stored_definition.update(definition)
        group.set_definition(stored_definition)
        return group.get_definition()

    return await _execute(_run, write=True)


async def delete_group(*, name: GroupName):
    """Delete a Govern group (admin)."""

    def _run(client):
        client.get_group(name).delete()
        return {"deleted": name}

    return await _execute(_run, write=True)


# ---------------------------------------------------------------------------
# instance
# ---------------------------------------------------------------------------


async def get_instance_info():
    """Get the Govern node identity and version; confirms the URL targets a GOVERN node."""
    return await _execute(verified_govern_info)


async def get_auth_info():
    """Get the identity behind the configured API key."""
    return await _execute(lambda client: client.get_auth_info())
