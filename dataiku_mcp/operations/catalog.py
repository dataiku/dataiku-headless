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

"""Audited operation declarations for Deployer and Govern."""

from types import MappingProxyType
from typing import Callable

from .models import Operation, arguments_for
from .handlers import deployer, govern, agent_management


def _deployer(
    operation_id: str,
    handler: Callable,
    example: dict,
    *,
    effect="read",
    destructive=False,
    idempotent=False,
):
    return Operation(
        operation_id=operation_id,
        domain="deployer",
        description=handler.__doc__,
        effect=effect,
        allowed_instance_types=("deployer",),
        arguments=arguments_for(handler),
        handler=handler,
        requirements="Selected node must expose Project/API Deployer. The configured type does not verify feature availability or permissions.",
        response_contract="Responses contain operation results; settings are backend-defined and credential fields are redacted.",
        example=example,
        destructive=destructive,
        idempotent=idempotent,
    )


_DEPLOYER_OPERATIONS = [
    _deployer(
        "deployer.list_stages",
        deployer.list_deployer_stages,
        {"deployer_type": "project"},
    ),
    _deployer(
        "deployer.list_infrastructures",
        deployer.list_deployer_infrastructures,
        {"deployer_type": "project"},
    ),
    _deployer(
        "deployer.get_infrastructure",
        deployer.get_deployer_infrastructure,
        {"deployer_type": "project", "infra_id": "discovered-infra"},
    ),
    _deployer(
        "deployer.list_published_items",
        deployer.list_deployer_published_items,
        {"deployer_type": "api"},
    ),
    _deployer(
        "deployer.get_published_item",
        deployer.get_deployer_published_item,
        {"deployer_type": "api", "source_id": "discovered-service"},
    ),
    _deployer(
        "deployer.list_deployments",
        deployer.list_deployer_deployments,
        {"deployer_type": "project"},
    ),
    _deployer(
        "deployer.get_deployment",
        deployer.get_deployer_deployment,
        {"deployer_type": "project", "deployment_id": "discovered-deployment"},
    ),
    _deployer(
        "deployer.list_updates",
        deployer.list_deployer_updates,
        {"deployer_type": "project", "deployment_id": "discovered-deployment"},
    ),
    _deployer(
        "deployer.get_update",
        deployer.get_deployer_update,
        {"deployer_type": "project", "deployment_id": "discovered-deployment"},
    ),
    _deployer(
        "deployer.create_deployment",
        deployer.create_deployer_deployment,
        {
            "deployer_type": "project",
            "deployment_id": "requested-deployment",
            "infra_id": "discovered-infra",
            "source_id": "discovered-project",
            "version": "discovered-bundle",
        },
        effect="write",
    ),
    _deployer(
        "deployer.update_deployment",
        deployer.update_deployer_deployment,
        {
            "deployer_type": "api",
            "deployment_id": "discovered-deployment",
            "version": "discovered-version",
        },
        effect="write",
        destructive=True,
        idempotent=True,
    ),
    _deployer(
        "deployer.start_update",
        deployer.start_deployer_update,
        {"deployer_type": "project", "deployment_id": "discovered-deployment"},
        effect="write",
        destructive=True,
    ),
    _deployer(
        "deployer.delete_deployment",
        deployer.delete_deployer_deployment,
        {"deployer_type": "project", "deployment_id": "discovered-deployment"},
        effect="write",
        destructive=True,
    ),
    _deployer(
        "deployer.delete_published_version",
        deployer.delete_deployer_published_version,
        {
            "deployer_type": "project",
            "source_id": "discovered-project",
            "version": "discovered-bundle",
        },
        effect="write",
        destructive=True,
    ),
    _deployer(
        "deployer.delete_published_item",
        deployer.delete_deployer_published_item,
        {"deployer_type": "project", "source_id": "discovered-project"},
        effect="write",
        destructive=True,
    ),
    _deployer(
        "deployer.run_test_queries",
        deployer.run_deployer_test_queries,
        {
            "deployer_type": "api",
            "deployment_id": "discovered-deployment",
            "endpoint_id": "discovered-endpoint",
            "test_queries": [{"q": {"features": {"feature": 1}}}],
        },
        effect="write",
        destructive=True,
    ),
    _deployer(
        "deployer.get_future_status",
        deployer.get_deployer_future_status,
        {"future_id": "returned-future"},
    ),
]


def _govern(
    operation_id: str,
    handler: Callable,
    example: dict,
    *,
    effect="read",
    destructive=False,
    result="Redacted Govern record or collection.",
    arguments=None,
):
    return Operation(
        operation_id=operation_id,
        domain="govern",
        description=handler.__doc__,
        effect=effect,
        destructive=destructive,
        allowed_instance_types=("govern",),
        arguments=arguments or arguments_for(handler),
        handler=handler,
        transports=("stdio",),
        requirements="Requires a Govern profile with stdio credentials and permission for this operation.",
        response_contract=result,
        example=example,
    )


_BLUEPRINT_EXAMPLE = {"name": "Review record", "icon": "assignment", "color": "#494eba"}

_GATE_EXAMPLE = {
    "title": "Release review",
    "mandatory": True,
    "feedbackUsersGroups": [
        {
            "id": "technical",
            "title": "Technical review",
            "users": [
                {"usersContainer": {"type": "user", "login": "discovered-login"}}
            ],
        }
    ],
    "approvers": [
        {"usersContainer": {"type": "role", "roleId": "discovered-approver-role-id"}}
    ],
}

_ASSIGNMENTS_EXAMPLE = {
    "blueprintId": "discovered-blueprint-id",
    "roleAssignmentsRules": {
        "discovered-role-id": [
            {
                "criteria": [],
                "fieldIds": [],
                "userContainers": [{"type": "group", "groupName": "discovered-group"}],
            }
        ]
    },
}

_PERMISSIONS_EXAMPLE = {
    "everyonePermissions": {
        "artifactPermissionsItem": {
            "read": False,
            "write": False,
            "create": False,
            "delete": False,
        },
        "fieldsDefaultRead": False,
        "fieldsDefaultWrite": False,
    },
    "rolePermissions": {
        "discovered-reader-role-id": {
            "artifactPermissionsItem": {"read": True},
            "fieldsDefaultRead": True,
        }
    },
}

_CUSTOM_PAGE_EXAMPLE = {
    "type": "custom-html",
    "name": "Review resources",
    "icon": "info",
    "visible": False,
    "htmlContent": "<p>Review resources</p>",
}


_GOVERN_OPERATIONS = [
    _govern(
        "govern.search_artifacts",
        govern.search_artifacts,
        {
            "field_filters": [{"condition_type": "CONTAINS", "condition": "review"}],
            "include_workflow": True,
        },
        result="Count, has_more and a list of compact hits.",
    ),
    _govern(
        "govern.get_artifact",
        govern.get_artifact,
        {"artifact_id": "discovered-artifact-id"},
    ),
    _govern(
        "govern.create_artifact",
        govern.create_artifact,
        {
            "blueprint_id": "discovered-blueprint-id",
            "version_id": "discovered-version-id",
            "name": "Review record",
        },
        effect="write",
        arguments=govern.CreateArtifactArguments,
    ),
    _govern(
        "govern.update_artifact",
        govern.update_artifact,
        {
            "artifact_id": "discovered-artifact-id",
            "definition": {
                "id": "discovered-artifact-id",
                "blueprintVersionId": {
                    "blueprintId": "discovered-blueprint-id",
                    "versionId": "discovered-version-id",
                },
                "name": "Updated review record",
                "fields": {},
            },
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.update_artifact_fields",
        govern.update_artifact_fields,
        {
            "artifact_id": "discovered-artifact-id",
            "fields": {"discovered-field": "updated value"},
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.set_artifact_step_status",
        govern.set_artifact_step_status,
        {
            "artifact_id": "discovered-artifact",
            "step_id": "discovered-step",
            "status": "ONGOING",
        },
        effect="write",
        destructive=True,
        result="Persisted step state and matching runtime signoffs.",
    ),
    _govern(
        "govern.delete_artifact",
        govern.delete_artifact,
        {"artifact_id": "discovered-artifact-id"},
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern(
        "govern.list_signoffs",
        govern.list_signoffs,
        {"artifact_id": "discovered-artifact-id"},
    ),
    _govern(
        "govern.get_signoff",
        govern.get_signoff,
        {"artifact_id": "discovered-artifact-id", "step_id": "discovered-step-id"},
    ),
    _govern(
        "govern.get_signoff_details",
        govern.get_signoff_details,
        {"artifact_id": "discovered-artifact-id", "step_id": "discovered-step-id"},
    ),
    _govern(
        "govern.create_signoff",
        govern.create_signoff,
        {"artifact_id": "discovered-artifact-id", "step_id": "discovered-step-id"},
        effect="write",
    ),
    _govern(
        "govern.update_signoff_status",
        govern.update_signoff_status,
        {
            "artifact_id": "discovered-artifact-id",
            "step_id": "discovered-step-id",
            "status": "WAITING_FOR_FEEDBACK",
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.list_signoff_feedbacks",
        govern.list_signoff_feedbacks,
        {"artifact_id": "discovered-artifact-id", "step_id": "discovered-step-id"},
    ),
    _govern(
        "govern.get_signoff_feedback",
        govern.get_signoff_feedback,
        {
            "artifact_id": "discovered-artifact-id",
            "step_id": "discovered-step-id",
            "feedback_id": "discovered-feedback-id",
        },
    ),
    _govern(
        "govern.add_signoff_feedback",
        govern.add_signoff_feedback,
        {
            "artifact_id": "discovered-artifact-id",
            "step_id": "discovered-step-id",
            "group_id": "discovered-group-id",
            "status": "APPROVED",
        },
        effect="write",
    ),
    _govern(
        "govern.update_signoff_feedback",
        govern.update_signoff_feedback,
        {
            "artifact_id": "discovered-artifact-id",
            "step_id": "discovered-step-id",
            "feedback_id": "discovered-feedback-id",
            "status": "APPROVED",
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.delete_signoff_feedback",
        govern.delete_signoff_feedback,
        {
            "artifact_id": "discovered-artifact-id",
            "step_id": "discovered-step-id",
            "feedback_id": "discovered-feedback-id",
        },
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern(
        "govern.delegate_signoff_feedback",
        govern.delegate_signoff_feedback,
        {
            "artifact_id": "discovered-artifact-id",
            "step_id": "discovered-step-id",
            "group_id": "discovered-group-id",
            "users_container": {"type": "user", "login": "discovered-user"},
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.get_signoff_approval",
        govern.get_signoff_approval,
        {"artifact_id": "discovered-artifact-id", "step_id": "discovered-step-id"},
    ),
    _govern(
        "govern.add_signoff_approval",
        govern.add_signoff_approval,
        {
            "artifact_id": "discovered-artifact-id",
            "step_id": "discovered-step-id",
            "status": "APPROVED",
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.update_signoff_approval",
        govern.update_signoff_approval,
        {
            "artifact_id": "discovered-artifact-id",
            "step_id": "discovered-step-id",
            "status": "APPROVED",
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.delete_signoff_approval",
        govern.delete_signoff_approval,
        {"artifact_id": "discovered-artifact-id", "step_id": "discovered-step-id"},
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern(
        "govern.delegate_signoff_approval",
        govern.delegate_signoff_approval,
        {
            "artifact_id": "discovered-artifact-id",
            "step_id": "discovered-step-id",
            "users_container": {"type": "user", "login": "discovered-user"},
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.get_signoff_recurrence",
        govern.get_signoff_recurrence,
        {"artifact_id": "discovered-artifact-id", "step_id": "discovered-step-id"},
    ),
    _govern(
        "govern.update_signoff_recurrence",
        govern.update_signoff_recurrence,
        {
            "artifact_id": "discovered-artifact-id",
            "step_id": "discovered-step-id",
            "configuration": {"activated": True, "months": 3, "reloadConf": False},
        },
        effect="write",
        destructive=True,
    ),
    _govern("govern.list_blueprints", govern.list_blueprints, {}),
    _govern(
        "govern.get_blueprint",
        govern.get_blueprint,
        {"blueprint_id": "discovered-blueprint-id"},
    ),
    _govern(
        "govern.list_blueprint_versions",
        govern.list_blueprint_versions,
        {"blueprint_id": "discovered-blueprint-id"},
    ),
    _govern(
        "govern.get_blueprint_version",
        govern.get_blueprint_version,
        {
            "blueprint_id": "discovered-blueprint-id",
            "version_id": "discovered-version-id",
        },
        result="Blueprint version definition and trace.",
    ),
    _govern(
        "govern.create_blueprint",
        govern.create_blueprint,
        {
            "new_identifier": "review_record",
            "blueprint": _BLUEPRINT_EXAMPLE,
        },
        effect="write",
    ),
    _govern(
        "govern.update_blueprint",
        govern.update_blueprint,
        {
            "blueprint_id": "discovered-blueprint-id",
            "blueprint": _BLUEPRINT_EXAMPLE,
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.delete_blueprint",
        govern.delete_blueprint,
        {"blueprint_id": "discovered-blueprint-id"},
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern(
        "govern.create_blueprint_version",
        govern.create_blueprint_version,
        {
            "blueprint_id": "discovered-blueprint-id",
            "new_identifier": "discovered-new-identifier",
        },
        effect="write",
    ),
    _govern(
        "govern.update_blueprint_version",
        govern.update_blueprint_version,
        {
            "blueprint_id": "discovered-blueprint-id",
            "version_id": "discovered-version-id",
            "definition": {
                "id": {
                    "blueprintId": "discovered-blueprint-id",
                    "versionId": "discovered-version-id",
                },
                "name": "Review template",
                "instructions": "Record the review outcome.",
                "fieldDefinitions": {
                    "notes": {
                        "label": "Notes",
                        "sourceType": "STORE",
                        "fieldType": "TEXT",
                    }
                },
                "workflowDefinition": {"stepDefinitions": []},
                "uiDefinition": {"views": {}, "uiStepDefinitions": {}},
            },
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.set_blueprint_version_status",
        govern.set_blueprint_version_status,
        {
            "blueprint_id": "discovered-blueprint-id",
            "version_id": "discovered-version-id",
            "status": "ACTIVE",
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.delete_blueprint_version",
        govern.delete_blueprint_version,
        {
            "blueprint_id": "discovered-blueprint-id",
            "version_id": "discovered-version-id",
        },
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern(
        "govern.list_signoff_configurations",
        govern.list_signoff_configurations,
        {
            "blueprint_id": "discovered-blueprint-id",
            "version_id": "discovered-version-id",
        },
    ),
    _govern(
        "govern.get_signoff_configuration",
        govern.get_signoff_configuration,
        {
            "blueprint_id": "discovered-blueprint-id",
            "version_id": "discovered-version-id",
            "step_id": "discovered-step-id",
        },
    ),
    _govern(
        "govern.create_signoff_configuration",
        govern.create_signoff_configuration,
        {
            "blueprint_id": "discovered-blueprint-id",
            "version_id": "discovered-version-id",
            "step_id": "discovered-step-id",
            "configuration": _GATE_EXAMPLE,
        },
        effect="write",
    ),
    _govern(
        "govern.update_signoff_configuration",
        govern.update_signoff_configuration,
        {
            "blueprint_id": "discovered-blueprint-id",
            "version_id": "discovered-version-id",
            "step_id": "discovered-step-id",
            "configuration": {
                **_GATE_EXAMPLE,
                "id": {
                    "blueprintVersionId": {
                        "blueprintId": "discovered-blueprint-id",
                        "versionId": "discovered-version-id",
                    },
                    "stepId": "discovered-step-id",
                },
            },
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.delete_signoff_configuration",
        govern.delete_signoff_configuration,
        {
            "blueprint_id": "discovered-blueprint-id",
            "version_id": "discovered-version-id",
            "step_id": "discovered-step-id",
        },
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern("govern.list_roles", govern.list_roles, {}),
    _govern("govern.get_role", govern.get_role, {"role_id": "discovered-role-id"}),
    _govern(
        "govern.create_role",
        govern.create_role,
        {
            "new_identifier": "discovered-new-identifier",
            "role": {
                "label": "Review coordinator",
                "description": "Coordinates reviews",
            },
        },
        effect="write",
    ),
    _govern(
        "govern.update_role",
        govern.update_role,
        {
            "role_id": "discovered-role-id",
            "role": {
                "label": "Review coordinator",
                "description": "Coordinates reviews",
            },
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.delete_role",
        govern.delete_role,
        {"role_id": "discovered-role-id"},
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern("govern.list_role_assignments", govern.list_role_assignments, {}),
    _govern(
        "govern.get_role_assignments",
        govern.get_role_assignments,
        {"blueprint_id": "discovered-blueprint-id"},
    ),
    _govern(
        "govern.create_role_assignments",
        govern.create_role_assignments,
        {"role_assignments": _ASSIGNMENTS_EXAMPLE},
        effect="write",
    ),
    _govern(
        "govern.update_role_assignments",
        govern.update_role_assignments,
        {
            "blueprint_id": "discovered-blueprint-id",
            "role_assignments": _ASSIGNMENTS_EXAMPLE,
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.delete_role_assignments",
        govern.delete_role_assignments,
        {"blueprint_id": "discovered-blueprint-id"},
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern(
        "govern.get_default_blueprint_permissions",
        govern.get_default_blueprint_permissions,
        {},
    ),
    _govern(
        "govern.update_default_blueprint_permissions",
        govern.update_default_blueprint_permissions,
        {"permissions": _PERMISSIONS_EXAMPLE},
        effect="write",
        destructive=True,
    ),
    _govern("govern.list_blueprint_permissions", govern.list_blueprint_permissions, {}),
    _govern(
        "govern.get_blueprint_permissions",
        govern.get_blueprint_permissions,
        {"blueprint_id": "discovered-blueprint-id"},
    ),
    _govern(
        "govern.create_blueprint_permissions",
        govern.create_blueprint_permissions,
        {
            "blueprint_permissions": {
                **_PERMISSIONS_EXAMPLE,
                "blueprintId": "discovered-blueprint-id",
            }
        },
        effect="write",
    ),
    _govern(
        "govern.update_blueprint_permissions",
        govern.update_blueprint_permissions,
        {
            "blueprint_id": "discovered-blueprint-id",
            "blueprint_permissions": {
                **_PERMISSIONS_EXAMPLE,
                "blueprintId": "discovered-blueprint-id",
            },
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.delete_blueprint_permissions",
        govern.delete_blueprint_permissions,
        {"blueprint_id": "discovered-blueprint-id"},
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern("govern.list_custom_pages", govern.list_custom_pages, {}),
    _govern(
        "govern.get_custom_page",
        govern.get_custom_page,
        {"custom_page_id": "discovered-custom-page-id"},
    ),
    _govern(
        "govern.get_custom_page_definition",
        govern.get_custom_page_definition,
        {"custom_page_id": "discovered-custom-page-id"},
    ),
    _govern(
        "govern.create_custom_page",
        govern.create_custom_page,
        {
            "new_identifier": "review_resources",
            "custom_page": _CUSTOM_PAGE_EXAMPLE,
        },
        effect="write",
    ),
    _govern(
        "govern.update_custom_page",
        govern.update_custom_page,
        {
            "custom_page_id": "discovered-page-id",
            "custom_page": _CUSTOM_PAGE_EXAMPLE,
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.delete_custom_page",
        govern.delete_custom_page,
        {"custom_page_id": "discovered-custom-page-id"},
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern("govern.get_custom_pages_order", govern.get_custom_pages_order, {}),
    _govern(
        "govern.update_custom_pages_order",
        govern.update_custom_pages_order,
        {"order": ["discovered-first-page", "discovered-second-page"]},
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.create_time_series",
        govern.create_time_series,
        {},
        effect="write",
        result="Created time_series_id and datapoint count.",
    ),
    _govern(
        "govern.get_time_series_values",
        govern.get_time_series_values,
        {"time_series_id": "discovered-time-series-id"},
    ),
    _govern(
        "govern.push_time_series_values",
        govern.push_time_series_values,
        {
            "time_series_id": "discovered-time-series-id",
            "datapoints": [{"timestamp": 1000, "value": 1}],
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.delete_time_series_values",
        govern.delete_time_series_values,
        {
            "time_series_id": "discovered-time-series-id",
            "min_timestamp": 1000,
            "max_timestamp": 2000,
        },
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
        arguments=govern.DeleteTimeSeriesArguments,
    ),
    _govern(
        "govern.upload_file",
        govern.upload_file,
        {"file_path": "discovered-file-path"},
        effect="write",
        result="Uploaded file description including its ID.",
    ),
    _govern(
        "govern.get_uploaded_file",
        govern.get_uploaded_file,
        {"uploaded_file_id": "discovered-uploaded-file-id"},
    ),
    _govern(
        "govern.download_uploaded_file",
        govern.download_uploaded_file,
        {
            "uploaded_file_id": "discovered-uploaded-file-id",
            "output_path": "discovered-output-path",
        },
        effect="write",
        destructive=True,
        result="Local output path, size_bytes, sha256, uploaded_file_id and file description.",
    ),
    _govern(
        "govern.delete_uploaded_file",
        govern.delete_uploaded_file,
        {"uploaded_file_id": "discovered-uploaded-file-id"},
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern(
        "govern.get_licensing_status",
        govern.get_licensing_status,
        {},
        result="License validity, expiration and profiles with profile IDs and capacity.",
    ),
    _govern("govern.list_users", govern.list_users, {}),
    _govern("govern.get_user", govern.get_user, {"login": "discovered-login"}),
    _govern(
        "govern.create_user",
        govern.create_user,
        {
            "login": "requested-login",
            "source_type": "LDAP",
            "profile": "GOVERNANCE_MANAGER",
            "groups": [],
        },
        effect="write",
    ),
    _govern(
        "govern.update_user",
        govern.update_user,
        {
            "login": "discovered-login",
            "settings": {"displayName": "Updated display name"},
        },
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.delete_user",
        govern.delete_user,
        {"login": "discovered-login"},
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern("govern.get_own_user", govern.get_own_user, {}),
    _govern("govern.list_groups", govern.list_groups, {}),
    _govern("govern.get_group", govern.get_group, {"name": "discovered-name"}),
    _govern(
        "govern.create_group",
        govern.create_group,
        {"name": "discovered-name"},
        effect="write",
    ),
    _govern(
        "govern.update_group",
        govern.update_group,
        {"name": "discovered-group", "definition": {"description": "Review team"}},
        effect="write",
        destructive=True,
    ),
    _govern(
        "govern.delete_group",
        govern.delete_group,
        {"name": "discovered-name"},
        effect="write",
        destructive=True,
        result="Deletion acknowledgement identifying the affected record or range.",
    ),
    _govern("govern.get_instance_info", govern.get_instance_info, {}),
    _govern("govern.get_auth_info", govern.get_auth_info, {}),
]


def _agent_management(name, example, *, write=False, destructive=False):
    handler = getattr(agent_management, name)
    if name in {"list_users", "list_groups"}:
        response_contract = "Paginated columnar directory records with total, matched and returned counts and next_offset. Fields and admin-only options depend on caller permissions."
    elif name == "list_connections":
        response_contract = "Connections as columnar name, type and category records; optional warning for an unknown type without matches."
    else:
        response_contract = "Redacted SDK records. Retain task scope and revision for recovery; never retry uncertain writes automatically."
    return Operation(
        operation_id="agent-management." + name,
        domain="agent-management",
        description=handler.__doc__,
        effect="write" if write else "read",
        allowed_instance_types=("agent-management",),
        arguments=arguments_for(handler),
        handler=handler,
        requirements="Requires SDK 15.3+ and compatible Agent Management permissions; supports stdio and ID-token-authenticated HTTP.",
        response_contract=response_contract,
        example=example,
        destructive=destructive,
    )


_AGENT_MANAGEMENT_OPERATIONS = [
    _agent_management("get_instance_info", {}),
    _agent_management("get_auth_info", {}),
    _agent_management("list_connections", {}),
    _agent_management("list_users", {}),
    _agent_management("list_groups", {}),
    _agent_management("list_executors", {}),
    _agent_management("list_platforms", {}),
    _agent_management(
        "get_platform",
        {"platform_id": "discovered-platform"},
    ),
    _agent_management(
        "get_platform_settings",
        {"platform_id": "discovered-platform"},
    ),
    _agent_management(
        "create_platform",
        {
            "platform_id": "requested-platform",
            "platform_type": "type-from-product",
            "display_name": "Requested platform",
        },
        write=True,
        destructive=False,
    ),
    _agent_management(
        "update_platform_settings",
        {
            "platform_id": "discovered-platform",
            "changes": {"displayName": "Requested name"},
            "expected_revision": "revision-from-read",
        },
        write=True,
        destructive=True,
    ),
    _agent_management("search_agents", {}),
    _agent_management(
        "get_agent",
        {"platform_id": "discovered-platform", "agent_id": "discovered-agent"},
    ),
    _agent_management(
        "get_agent_settings",
        {"platform_id": "discovered-platform", "agent_id": "discovered-agent"},
    ),
    _agent_management(
        "get_uptime_results",
        {"platform_id": "discovered-platform", "agent_id": "discovered-agent"},
    ),
    _agent_management("get_available_metric_ids", {}),
    _agent_management(
        "get_metric_time_series",
        {"metrics": ["qualified-metric-from-read"], "latest_only": True},
    ),
    _agent_management(
        "get_metric_buckets",
        {
            "metrics": ["qualified-metric-from-read"],
            "bucket": "DAY",
            "from_time": 0,
            "to_time": 86400000,
        },
    ),
    _agent_management(
        "start_platform_scan",
        {"platform_id": "discovered-platform"},
        write=True,
        destructive=True,
    ),
    _agent_management(
        "start_fetch_logs",
        {"platform_id": "discovered-platform", "agent_id": "discovered-agent"},
        write=True,
        destructive=True,
    ),
    _agent_management(
        "start_fetch_platform_operational_metrics",
        {"platform_id": "discovered-platform", "agent_id": "discovered-agent"},
        write=True,
        destructive=True,
    ),
    _agent_management("list_operations", {}),
    _agent_management("get_risk_exposure", {}),
    _agent_management("get_risk_taxonomy", {}),
    _agent_management("get_default_risk_taxonomy", {}),
    _agent_management(
        "get_risk_assessment",
        {"platform_id": "discovered-platform", "agent_id": "discovered-agent"},
    ),
    _agent_management("get_settings", {}),
    _agent_management("list_tags", {}),
    _agent_management(
        "update_agent_settings",
        {
            "platform_id": "discovered-platform",
            "agent_id": "discovered-agent",
            "expected_revision": "revision-from-read",
        },
        write=True,
        destructive=True,
    ),
    _agent_management(
        "setup_monitoring",
        {"platform_id": "discovered-platform", "agent_id": "discovered-agent"},
        write=True,
        destructive=True,
    ),
    _agent_management(
        "start_uptime_test",
        {"platform_id": "discovered-platform", "agent_id": "discovered-agent"},
        write=True,
        destructive=True,
    ),
    _agent_management(
        "start_enable_agent",
        {"platform_id": "discovered-platform", "agent_id": "discovered-agent"},
        write=True,
        destructive=True,
    ),
    _agent_management(
        "start_disable_agent",
        {"platform_id": "discovered-platform", "agent_id": "discovered-agent"},
        write=True,
        destructive=True,
    ),
    _agent_management(
        "get_operation_status",
        {"platform_id": "discovered-platform", "operation_id": "returned-operation"},
    ),
    _agent_management(
        "get_operation_result",
        {"platform_id": "discovered-platform", "operation_id": "returned-operation"},
    ),
    _agent_management(
        "abort_operation",
        {"platform_id": "discovered-platform", "operation_id": "returned-operation"},
        write=True,
        destructive=True,
    ),
    _agent_management(
        "evaluate_alerts",
        {"scope": "all_writable_agents"},
        write=True,
        destructive=True,
    ),
    _agent_management(
        "list_alert_configurations",
        {"scope": {"level": "global"}},
    ),
    _agent_management(
        "get_alert_configuration",
        {"scope": {"level": "global"}, "configuration_id": "discovered-configuration"},
    ),
    _agent_management(
        "list_applicable_alert_configurations",
        {"platform_id": "discovered-platform", "agent_id": "discovered-agent"},
    ),
    _agent_management(
        "create_alert_configuration",
        {
            "scope": {"level": "global"},
            "name": "Requested alert",
            "type": "metric",
            "metric_id": "discovered-metric",
            "policy": {"parameters": {"warning": 10}},
        },
        write=True,
        destructive=False,
    ),
    _agent_management(
        "update_alert_configuration",
        {
            "scope": {"level": "global"},
            "configuration_id": "discovered-configuration",
            "changes": {"name": "Requested name"},
        },
        write=True,
        destructive=True,
    ),
    _agent_management(
        "delete_alert_configuration",
        {"scope": {"level": "global"}, "configuration_id": "discovered-configuration"},
        write=True,
        destructive=True,
    ),
    _agent_management("search_triggered_alerts", {}),
    _agent_management(
        "get_triggered_alert",
        {"alert_id": "discovered-alert"},
    ),
    _agent_management(
        "get_triggered_alert_history",
        {"alert_id": "discovered-alert"},
    ),
    _agent_management(
        "acknowledge_alert",
        {"alert_id": "discovered-alert"},
        write=True,
        destructive=True,
    ),
    _agent_management(
        "close_alert", {"alert_id": "discovered-alert"}, write=True, destructive=True
    ),
    _agent_management(
        "update_risk_assessment",
        {
            "platform_id": "discovered-platform",
            "agent_id": "discovered-agent",
            "expected_revision": "revision-from-read",
            "associated_risks": [],
        },
        write=True,
        destructive=True,
    ),
    _agent_management(
        "set_risk_assessment_signed_off",
        {
            "platform_id": "discovered-platform",
            "agent_id": "discovered-agent",
            "signed_off": False,
        },
        write=True,
        destructive=True,
    ),
]

OPERATIONS = {
    op.operation_id: op
    for op in _DEPLOYER_OPERATIONS + _GOVERN_OPERATIONS + _AGENT_MANAGEMENT_OPERATIONS
}
OPERATIONS = MappingProxyType(OPERATIONS)


def get_operation(operation_id: str) -> Operation:
    try:
        return OPERATIONS[operation_id]
    except KeyError:
        raise ValueError("Unknown operation_id. Use search_operations.") from None
