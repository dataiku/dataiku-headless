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

"""Shared Dataiku user and group directory listing."""

from typing import Annotated
from pydantic import Field
from .dataiku_clients import get_dss_client
from .permissions import require_admin
from ..executors import run_blocking
from .serialization import columnar
from .identity_sources import IdentitySourceType
from .validation import (
    require_non_empty_strings as _require_non_empty_strings,
    require_non_negative_int as _require_non_negative_int,
    require_positive_int as _require_positive_int,
)

Offset = Annotated[int, Field(description="Zero-based offset into the matches.")]

_BASIC_USER_FIELDS = {
    "login": "login",
    "display_name": "displayName",
    "groups": "groups",
    "enabled": "enabled",
}
_USER_FIELDS = {
    **_BASIC_USER_FIELDS,
    "email": "email",
    "source_type": "sourceType",
    "profile": "userProfile",
}
_ACTIVITY_FIELDS = {
    "last_successful_login": "lastSuccessfulLogin",
    "last_failed_login": "lastFailedLogin",
    "last_session_activity": "lastSessionActivity",
}


def _sanitize_user(raw_user: dict, fields: dict[str, str]) -> dict:
    return {field: raw_user.get(raw_field) for field, raw_field in fields.items()}


def _validate_group_names(groups: list[str] | None) -> list[str] | None:
    if groups is None:
        return None
    return _require_non_empty_strings(groups, "groups")


async def _require_existing_groups(groups: list[str]) -> None:
    """Check that every supplied group exists on the Dataiku instance.

    Uses the basic group-information listing available to non-administrators.
    """
    if not groups:
        return

    def _run():
        existing_groups = {
            group.get_raw()["name"] for group in get_dss_client().list_groups_info()
        }
        missing_groups = [group for group in groups if group not in existing_groups]
        if missing_groups:
            raise ValueError(
                f"The following groups do not exist: {', '.join(missing_groups)}"
            )

    await run_blocking(_run)


_BASIC_GROUP_FIELDS = {
    "name": "name",
}
_GROUP_FIELDS = {
    **_BASIC_GROUP_FIELDS,
    "description": "description",
    "source_type": "sourceType",
    "is_admin": "admin",
}
_MAPPING_FIELDS = {
    "ldap_group_names": "ldapGroupNames",
    "azure_ad_group_names": "azureADGroupNames",
    "sso_group_names": "ssoGroupNames",
    "custom_group_names": "customGroupNames",
}
_PERMISSION_FIELDS = {
    "may_manage_udm": "mayManageUDM",
    "may_create_projects": "mayCreateProjects",
    "may_create_projects_from_macros": "mayCreateProjectsFromMacros",
    "may_create_projects_from_templates": "mayCreateProjectsFromTemplates",
    "may_create_projects_from_dataiku_apps": "mayCreateProjectsFromDataikuApps",
    "may_write_unsafe_code": "mayWriteUnsafeCode",
    "may_write_safe_code": "mayWriteSafeCode",
    "may_create_authenticated_connections": "mayCreateAuthenticatedConnections",
    "may_create_code_envs": "mayCreateCodeEnvs",
    "may_create_clusters": "mayCreateClusters",
    "may_create_code_studio_templates": "mayCreateCodeStudioTemplates",
    "may_develop_plugins": "mayDevelopPlugins",
    "may_edit_lib_folders": "mayEditLibFolders",
    "may_manage_code_envs": "mayManageCodeEnvs",
    "may_manage_clusters": "mayManageClusters",
    "may_manage_code_studio_templates": "mayManageCodeStudioTemplates",
    "may_view_indexed_hive_connections": "mayViewIndexedHiveConnections",
    "may_create_published_api_services": "mayCreatePublishedAPIServices",
    "may_create_published_projects": "mayCreatePublishedProjects",
    "may_write_in_root_project_folder": "mayWriteInRootProjectFolder",
    "may_create_active_web_content": "mayCreateActiveWebContent",
    "may_create_workspaces": "mayCreateWorkspaces",
    "may_share_to_workspaces": "mayShareToWorkspaces",
    "may_create_data_collections": "mayCreateDataCollections",
    "may_publish_to_data_collections": "mayPublishToDataCollections",
    "may_manage_feature_store": "mayManageFeatureStore",
    "may_manage_enterprise_asset_library": "mayManageEnterpriseAssetLibrary",
    "may_create_enterprise_asset_collections": "mayCreateEnterpriseAssetCollections",
}
_DETAIL_FIELDS = {**_GROUP_FIELDS, **_MAPPING_FIELDS, **_PERMISSION_FIELDS}


def _sanitize_group(raw_group: dict, fields: dict[str, str]) -> dict:
    return {field: raw_group.get(raw_field) for field, raw_field in fields.items()}


async def list_users(
    search: Annotated[
        str,
        Field(description="Substring matched against login, display name, and email."),
    ] = "",
    groups: Annotated[
        list[str] | None,
        Field(description="Keeps users in at least one of these groups."),
    ] = None,
    offset: Offset = 0,
    limit: Annotated[int, Field(description="Capped at 100.")] = 20,
    include_activity: Annotated[
        bool, Field(description="Include login and session timestamps; requires admin.")
    ] = False,
) -> dict:
    """Find users and exact logins, with optional activity timestamps for admins."""
    search = search.strip()
    groups = _validate_group_names(groups)
    offset = _require_non_negative_int(offset, "offset")
    limit = min(_require_positive_int(limit, "limit"), 100)
    if groups:
        await _require_existing_groups(groups)

    try:
        await require_admin()
    except PermissionError:
        if include_activity:
            raise PermissionError(
                "Dataiku administrator access is required to include user activity."
            ) from None
        fields = _BASIC_USER_FIELDS
        raw_users = await run_blocking(
            lambda: [user.get_raw() for user in get_dss_client().list_users_info()]
        )
    else:
        fields = _USER_FIELDS
        client = await run_blocking(get_dss_client)
        raw_users = await run_blocking(client.list_users)

    users = [_sanitize_user(raw_user, fields) for raw_user in raw_users]
    total_users = len(users)

    if search:
        query = search.casefold()
        users = [
            user
            for user in users
            if any(
                query in str(user.get(field) or "").casefold()
                for field in ("login", "display_name", "email")
            )
        ]

    if groups:
        requested_groups = set(groups)
        users = [
            user
            for user in users
            if requested_groups.intersection(user.get("groups") or [])
        ]

    users.sort(
        key=lambda user: (
            str(user["login"]).casefold(),
            str(user["login"]),
        )
    )
    matched_users = len(users)
    page = users[offset : offset + limit]
    if include_activity:
        fields = {**fields, **_ACTIVITY_FIELDS}
        if page:
            raw_activity = await run_blocking(
                lambda: [
                    activity.get_raw() for activity in client.list_users_activity()
                ]
            )
            activity_by_login = {
                activity["login"]: activity for activity in raw_activity
            }
            for user in page:
                user.update(
                    _sanitize_user(
                        activity_by_login.get(user["login"], {}), _ACTIVITY_FIELDS
                    )
                )
    returned_users = len(page)
    next_offset = (
        offset + returned_users if offset + returned_users < matched_users else None
    )

    return {
        "total_users": total_users,
        "matched_users": matched_users,
        "returned_users": returned_users,
        "next_offset": next_offset,
        "users": columnar(page, list(fields)),
    }


async def list_groups(
    search: Annotated[
        str, Field(description="Substring matched against group names.")
    ] = "",
    source_type: IdentitySourceType | None = None,
    is_admin: Annotated[
        bool | None, Field(description="Keeps only admin, or only non-admin, groups.")
    ] = None,
    include_permissions: Annotated[
        bool, Field(description="Adds each group's global permissions. Admin only.")
    ] = False,
    offset: Annotated[
        int, Field(description="Zero-based offset into the matches.")
    ] = 0,
    limit: Annotated[int, Field(description="Capped at 10.")] = 5,
) -> dict:
    """Find group names to assign; admins also see permissions and mappings."""
    search = search.strip()
    offset = _require_non_negative_int(offset, "offset")
    limit = min(_require_positive_int(limit, "limit"), 10)

    try:
        await require_admin()
    except PermissionError:
        if (source_type is not None) or (is_admin is not None) or include_permissions:
            raise PermissionError(
                "The `source_type`, `is_admin` and `include_permissions` options require "
                "global administrator."
            )
        fields = _BASIC_GROUP_FIELDS
        raw_groups = await run_blocking(
            lambda: [group.get_raw() for group in get_dss_client().list_groups_info()]
        )
    else:
        fields = _DETAIL_FIELDS if include_permissions else _GROUP_FIELDS
        raw_groups = await run_blocking(lambda: get_dss_client().list_groups())

    total_groups = len(raw_groups)
    groups = [_sanitize_group(group, fields) for group in raw_groups]

    if search:
        query = search.casefold()
        groups = [
            group
            for group in groups
            if query in str(group.get("name") or "").casefold()
        ]
    if source_type is not None:
        groups = [group for group in groups if group.get("source_type") == source_type]
    if is_admin is not None:
        groups = [group for group in groups if group.get("is_admin") == is_admin]

    groups.sort(
        key=lambda group: (
            str(group["name"]).casefold(),
            str(group["name"]),
        )
    )
    matched_groups = len(groups)
    page = groups[offset : offset + limit]
    returned_groups = len(page)
    next_offset = (
        offset + returned_groups if offset + returned_groups < matched_groups else None
    )

    return {
        "total_groups": total_groups,
        "matched_groups": matched_groups,
        "returned_groups": returned_groups,
        "next_offset": next_offset,
        "groups": columnar(page, list(fields)),
    }
