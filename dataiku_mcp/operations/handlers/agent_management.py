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

"""Agent Management operations backed by the public SDK."""

from __future__ import annotations
from datetime import datetime, timezone
from typing import Annotated, Any, Literal
from pydantic import AfterValidator, Field, StringConstraints, model_validator
from dataikuapi.agentmanagement.agent import AgentFilter
from dataikuapi.utils import DataikuException
from requests import RequestException
from requests.exceptions import SSLError
from ...auth import get_agent_management_client
from ...executors import run_blocking
from ...utils import directory
from ...utils.directory import Offset
from ...utils.identity_sources import IdentitySourceType
from ..models import OperationArguments
from ...utils.connections import (
    ConnectionCategoryFilter,
    ConnectionTypeFilter,
    connection_types_to_query,
    discover_connections,
)
from ...utils.redaction import redact_sensitive_data
from ...utils.validation import require_non_empty_string, require_path_segment

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
PositiveLimit = Annotated[int, Field(ge=1, le=10000)]
Definition = dict[str, Any]
PathSegment = Annotated[
    NonEmpty, AfterValidator(lambda v: require_path_segment(v, "identifier"))
]


async def _execute(action):
    def run():
        try:
            return redact_sensitive_data(action(get_agent_management_client()))
        except SSLError:
            raise
        except (DataikuException, RequestException):
            raise RuntimeError(
                "Agent Management request failed. Check permissions, IDs and server support. Re-read state before retrying a write; its outcome may be uncertain."
            ) from None

    return await run_blocking(run)


class AgentSelection(OperationArguments):
    text_filter: NonEmpty | None = None
    agent_ids: list[PathSegment] | None = None
    scope_ids: list[NonEmpty] | None = None
    platform_types: list[NonEmpty] | None = None
    platform_ids: list[PathSegment] | None = None
    discovery_statuses: list[NonEmpty] | None = None
    ownership: list[NonEmpty] | None = None
    risk_sign_offs: list[NonEmpty] | None = None
    tags: list[NonEmpty] | None = None
    states: list[NonEmpty] | None = None
    favorites: bool | None = None
    dynamic_fields: (
        Annotated[
            dict[NonEmpty, Annotated[list[NonEmpty], Field(min_length=1)]],
            Field(min_length=1),
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def nonempty_criteria(self):
        for name in self.model_fields_set:
            if getattr(self, name) == []:
                raise ValueError("Filter lists must not be empty")
        return self

    def to_sdk(self):
        selection = AgentFilter()
        for name, value in self.model_dump(exclude_none=True).items():
            if name == "dynamic_fields":
                for field, values in value.items():
                    selection.with_dynamic_field(field, *values)
                continue
            method = getattr(selection, "with_" + name)
            method(*value) if isinstance(value, list) else method(value)
        return selection

    def is_filtered(self):
        return bool(self.model_dump(exclude_none=True))


def _selection(value):
    return value.to_sdk() if value is not None else None


def _started(operation):
    return {
        "platform_id": operation.platform_id,
        "agent_id": operation.agent_id,
        "operation_id": operation.id,
    }


async def list_platforms():
    """List readable Agent Management platforms."""
    return await _execute(
        lambda client: [dict(item) for item in client.list_platforms()]
    )


async def get_platform(platform_id: PathSegment):
    """Read platform status."""
    return await _execute(
        lambda client: client.get_platform(platform_id).get_status().get_raw()
    )


async def get_platform_settings(platform_id: PathSegment):
    """Read platform settings and fetchedRevision."""
    return await _execute(
        lambda client: client.get_platform(platform_id).get_settings().raw
    )


async def create_platform(
    platform_id: PathSegment,
    platform_type: NonEmpty,
    display_name: NonEmpty,
    connection_name: NonEmpty | None = None,
    default_project_key: NonEmpty | None = None,
    permissions: list[Definition] | None = None,
    default_agent_permissions: list[Definition] | None = None,
):
    """Create an Agent Management platform with the public SDK."""

    def run(client):
        platform = client.create_platform(
            platform_id,
            platform_type,
            display_name,
            connection_name=connection_name,
            default_project_key=default_project_key,
            permissions=permissions,
            default_agent_permissions=default_agent_permissions,
        )
        return {"platform_id": platform.id}

    return await _execute(run)


async def update_platform_settings(
    platform_id: PathSegment, changes: Definition, expected_revision: NonEmpty
):
    """Replace named top-level platform settings fields, checking the inspected revision."""

    def run(client):
        if not changes or set(changes) & {
            "fetchedRevision",
            "id",
            "infraId",
            "name",
            "type",
        }:
            raise ValueError(
                "Supply mutable settings separately from identity and revision"
            )
        settings = client.get_platform(platform_id).get_settings()
        settings.raw.update(changes)
        settings.raw["fetchedRevision"] = expected_revision
        return settings.save().raw

    return await _execute(run)


async def search_agents(agent_filter: AgentSelection | None = None):
    """Search readable agents and contextual facet counts with typed SDK filters."""
    return await _execute(
        lambda client: client.search_agents(agent_filter=_selection(agent_filter))
    )


async def get_agent(platform_id: PathSegment, agent_id: PathSegment):
    """Read an agent summary using the public status accessor."""
    return await _execute(
        lambda client: client.get_agent(platform_id, agent_id).get_status().get_light()
    )


async def get_agent_settings(platform_id: PathSegment, agent_id: PathSegment):
    """Read agent settings and fetchedRevision."""
    return await _execute(
        lambda client: client.get_agent(platform_id, agent_id).get_settings().get_raw()
    )


async def get_uptime_results(
    platform_id: PathSegment,
    agent_id: PathSegment,
    from_time: int | None = None,
    to_time: int | None = None,
):
    """Read uptime results within optional epoch-millisecond bounds."""

    def run(client):

        def iso_utc(value):
            return (
                datetime.fromtimestamp(value / 1000, tz=timezone.utc)
                .isoformat()
                .replace("+00:00", "Z")
                if value is not None
                else None
            )

        return client.get_agent(platform_id, agent_id).get_uptime_results(
            from_time=iso_utc(from_time), to_time=iso_utc(to_time)
        )

    return await _execute(run)


async def get_available_metric_ids(agent_filter: AgentSelection | None = None):
    """Discover qualified metric IDs supported by readable agents."""
    return await _execute(
        lambda client: client.get_available_metric_ids(
            agent_filter=_selection(agent_filter)
        )
    )


async def get_metric_time_series(
    metrics: Annotated[list[NonEmpty], Field(min_length=1)],
    agent_filter: AgentSelection | None = None,
    from_time: int | None = None,
    to_time: int | None = None,
    latest_only: bool = False,
):
    """Read stored metric time series; discover qualified metric IDs first."""
    return await _execute(
        lambda client: client.get_metric_time_series(
            metrics,
            agent_filter=_selection(agent_filter),
            from_time=from_time,
            to_time=to_time,
            latest_only=latest_only,
        )
    )


async def get_metric_buckets(
    metrics: Annotated[list[NonEmpty], Field(min_length=1)],
    bucket: Literal["HOUR", "DAY", "WEEK", "MONTH"],
    from_time: int,
    agent_filter: AgentSelection | None = None,
    to_time: int | None = None,
):
    """Read bucketed metric values using qualified IDs and epoch-millisecond bounds."""

    def run(client):
        result = client.get_metric_buckets(
            metrics,
            bucket,
            agent_filter=_selection(agent_filter),
            from_time=from_time,
            to_time=to_time,
        )
        return [
            series
            for platform, agent in result.agents()
            for series in result.raw_agent_data(platform, agent)
        ]

    return await _execute(run)


async def start_platform_scan(platform_id: PathSegment):
    """Start platform discovery and return the operation identity for polling."""
    return await _execute(
        lambda client: _started(client.get_platform(platform_id).start_scan())
    )


async def start_fetch_logs(platform_id: PathSegment, agent_id: PathSegment):
    """Queue agent log ingestion and return the operation identity."""
    return await _execute(
        lambda client: _started(
            client.get_agent(platform_id, agent_id).start_fetch_logs()
        )
    )


async def start_fetch_platform_operational_metrics(
    platform_id: PathSegment, agent_id: PathSegment
):
    """Queue operational metric ingestion and return the operation identity."""
    return await _execute(
        lambda client: _started(
            client.get_agent(
                platform_id, agent_id
            ).start_fetch_platform_operational_metrics()
        )
    )


async def list_operations(
    agent_filter: AgentSelection | None = None,
    operation_types: list[NonEmpty] | None = None,
    statuses: list[NonEmpty] | None = None,
    triggers: list[NonEmpty] | None = None,
    from_timestamp: int | None = None,
    to_timestamp: int | None = None,
    limit: PositiveLimit | None = None,
    current_only: bool = False,
):
    """Search bounded operation history and report whether narrower filters are needed."""

    def run(client):
        result = client.list_operations(
            agent_filter=_selection(agent_filter),
            operation_types=operation_types,
            statuses=statuses,
            triggers=triggers,
            from_timestamp=from_timestamp,
            to_timestamp=to_timestamp,
            limit=limit,
            current_only=current_only,
        )
        return {
            "operations": [dict(item) for item in result.operations],
            "has_more": result.has_more,
        }

    return await _execute(run)


async def get_risk_exposure():
    """Read portfolio risk exposure, joining agents and riskExposures by agentKey."""

    def run(client):
        exposure = client.get_risk_exposure().raw
        return {
            **exposure,
            "agents": [
                {
                    "agentKey" if key == "key" else key: value
                    for key, value in agent.items()
                }
                for agent in exposure["agents"]
            ],
        }

    return await _execute(run)


async def get_risk_taxonomy():
    """Read risk taxonomy and fetchedRevision."""
    return await _execute(lambda client: client.get_risk_taxonomy().get_raw())


async def get_default_risk_taxonomy():
    """Read the default risk taxonomy."""
    return await _execute(lambda client: client.get_default_risk_taxonomy().get_raw())


async def get_risk_assessment(platform_id: PathSegment, agent_id: PathSegment):
    """Read agent risk assessment and fetchedRevision."""
    return await _execute(
        lambda client: (
            client.get_agent(platform_id, agent_id).get_risk_assessment().get_raw()
        )
    )


async def get_settings():
    """Read global settings, including business KPI definitions and fetchedRevision."""
    return await _execute(lambda client: client.get_settings().get_raw())


async def list_tags():
    """List visible tag names and colors."""
    return await _execute(
        lambda client: [
            {"name": item.name, "color": item.color} for item in client.list_tags()
        ]
    )


async def update_agent_settings(
    platform_id: PathSegment,
    agent_id: PathSegment,
    expected_revision: NonEmpty,
    configuration_changes: Definition | None = None,
    permissions: list[Definition] | None = None,
):
    """Update named agent configuration fields and optional permissions, preserving hidden fields."""

    def run(client):
        settings = client.get_agent(platform_id, agent_id).get_settings()
        raw = settings.get_raw()
        if configuration_changes:
            if set(configuration_changes) - {
                "displayName",
                "description",
                "tags",
                "agentOwner",
                "monitoringEnabled",
                "includeInCanaryScan",
            }:
                raise ValueError(
                    "Only metadata, ownership and monitoring flags may be updated"
                )
            raw["configuration"].update(configuration_changes)
        if permissions is not None:
            raw["permissions"] = permissions
        raw["fetchedRevision"] = expected_revision
        return settings.save().get_raw()

    return await _execute(run)


async def setup_monitoring(
    platform_id: PathSegment,
    agent_id: PathSegment,
    run_first_fetch: bool = False,
    include_in_uptime_tests: bool = False,
    project_key: NonEmpty | None = None,
    connection_name: NonEmpty | None = None,
    partitioning: Literal["NONE", "DAY"] | None = None,
):
    """Provision SDK-defined monitoring resources; fetching and uptime participation are opt-in."""
    options = {
        k: v
        for k, v in dict(
            project_key=project_key,
            connection_name=connection_name,
            partitioning=partitioning,
        ).items()
        if v is not None
    }
    return await _execute(
        lambda c: c.get_agent(platform_id, agent_id).setup_monitoring(
            run_first_fetch=run_first_fetch,
            include_in_uptime_tests=include_in_uptime_tests,
            **options,
        )
    )


async def start_uptime_test(platform_id: PathSegment, agent_id: PathSegment):
    """Start one agent uptime test and return its task identity."""
    return await _execute(
        lambda c: _started(c.get_agent(platform_id, agent_id).start_run_uptime_test())
    )


async def start_enable_agent(platform_id: PathSegment, agent_id: PathSegment):
    """Start remote activation of one agent."""
    return await _execute(
        lambda c: _started(c.get_agent(platform_id, agent_id).start_enable())
    )


async def start_disable_agent(platform_id: PathSegment, agent_id: PathSegment):
    """Start remote disable; irreversible remote operations are prohibited."""
    return await _execute(
        lambda c: _started(
            c.get_agent(platform_id, agent_id).start_disable(allow_destructive=False)
        )
    )


def _operation(client, platform_id, operation_id, agent_id):
    owner = (
        client.get_agent(platform_id, agent_id)
        if agent_id is not None
        else client.get_platform(platform_id)
    )
    return owner.get_operation(operation_id)


async def get_operation_status(
    platform_id: PathSegment,
    operation_id: PathSegment,
    agent_id: PathSegment | None = None,
):
    """Inspect an agent or platform task without waiting."""
    return await _execute(
        lambda c: (
            _operation(c, platform_id, operation_id, agent_id).get_status().get_raw()
        )
    )


async def get_operation_result(
    platform_id: PathSegment,
    operation_id: PathSegment,
    agent_id: PathSegment | None = None,
):
    """Read a task result; raw logs are redacted."""
    return await _execute(
        lambda c: _operation(c, platform_id, operation_id, agent_id).get_result()
    )


async def abort_operation(
    platform_id: PathSegment,
    operation_id: PathSegment,
    agent_id: PathSegment | None = None,
):
    """Request task cancellation; inspect final status separately."""

    def run(c):
        _operation(c, platform_id, operation_id, agent_id).abort()
        return {"abort_requested": operation_id}

    return await _execute(run)


async def evaluate_alerts(
    agent_filter: AgentSelection | None = None,
    scope: Literal["filtered", "all_writable_agents"] = "filtered",
    mode: Literal["DUE", "FORCE_LATEST", "FORCE_CATCH_UP"] = "DUE",
):
    """Queue alert evaluation; forced modes can replace historical alerts."""
    if (
        not (agent_filter and agent_filter.is_filtered())
        and scope != "all_writable_agents"
    ):
        raise ValueError("An empty filter requires scope=all_writable_agents")
    return await _execute(
        lambda c: {
            "queued_agent_count": c.evaluate_alerts(
                agent_filter=_selection(agent_filter), mode=mode
            )
        }
    )


class AlertScope(OperationArguments):
    level: Literal["global", "platform", "agent"]
    platform_id: PathSegment | None = None
    agent_id: PathSegment | None = None

    @model_validator(mode="after")
    def valid_scope(self):
        if (self.platform_id is not None) != (self.level != "global") or (
            self.agent_id is not None
        ) != (self.level == "agent"):
            raise ValueError(
                "Supply platform_id for platform/agent scope and agent_id only for agent scope"
            )
        return self

    def owner(self, client):
        if self.level == "global":
            return client
        if self.level == "platform":
            return client.get_platform(self.platform_id)
        return client.get_agent(self.platform_id, self.agent_id)


async def list_alert_configurations(scope: AlertScope):
    """List configurations owned at the specified level, excluding inheritance."""
    return await _execute(
        lambda c: [dict(x) for x in scope.owner(c).list_alert_configurations()]
    )


async def get_alert_configuration(scope: AlertScope, configuration_id: PathSegment):
    """Read configuration settings at their owning level."""
    return await _execute(
        lambda c: (
            scope.owner(c)
            .get_alert_configuration(configuration_id)
            .get_settings()
            .get_raw()
        )
    )


async def list_applicable_alert_configurations(
    platform_id: PathSegment, agent_id: PathSegment
):
    """Inspect applicable configurations including inherited scope and evaluation provenance."""
    return await _execute(
        lambda c: [
            dict(x)
            for x in c.get_agent(
                platform_id, agent_id
            ).list_applicable_alert_configurations()
        ]
    )


class AlertPolicy(OperationArguments):
    detection: Literal[
        "thresholds",
        "multi_bucket_aggregate_thresholds",
        "historical_change",
        "sustained_thresholds",
    ] = "thresholds"
    parameters: Definition
    auto_close: Definition | None = None


async def create_alert_configuration(
    scope: AlertScope,
    name: NonEmpty,
    type: Literal["metric", "agent_review"],
    policy: AlertPolicy | None = None,
    metric_id: NonEmpty | None = None,
    bucket: Literal["HOUR", "DAY", "WEEK", "MONTH"] = "DAY",
    project_key: PathSegment | None = None,
    agent_review_id: PathSegment | None = None,
    consecutive_failed_runs: Annotated[int, Field(ge=1)] = 1,
    enabled: bool = True,
    require_acknowledgement: bool = False,
):
    """Create a metric or linked-agent-review alert using the public SDK builder."""
    if type == "metric" and (metric_id is None or policy is None):
        raise ValueError("Metric alerts require metric_id and policy")
    if type == "agent_review" and (
        scope.level != "agent" or project_key is None or agent_review_id is None
    ):
        raise ValueError(
            "Review alerts require agent scope, project_key and agent_review_id"
        )

    def run(c):
        builder = scope.owner(c).new_alert_configuration(type=type, name=name)
        if type == "metric":
            builder.with_metric(metric_id).with_time_bucket(bucket)
            getattr(builder, "with_" + policy.detection)(**policy.parameters)
        else:
            builder.with_agent_review(
                project_key, agent_review_id
            ).with_consecutive_failed_runs(consecutive_failed_runs)
        if policy and policy.auto_close:
            builder.with_auto_close(**policy.auto_close)
        builder.with_enabled(enabled).with_required_acknowledgement(
            require_acknowledgement
        )
        return {"configuration_id": builder.create().id}

    return await _execute(run)


async def update_alert_configuration(
    scope: AlertScope, configuration_id: PathSegment, changes: Definition
):
    """Update named alert fields; identity and metric/review reference remain fixed."""
    if not changes or set(changes) & {"id", "subjectId"}:
        raise ValueError(
            "Supply mutable configuration fields; id and subjectId cannot change"
        )

    def run(c):
        settings = (
            scope.owner(c).get_alert_configuration(configuration_id).get_settings()
        )
        settings.get_raw().update(changes)
        return settings.save().get_raw()

    return await _execute(run)


async def delete_alert_configuration(scope: AlertScope, configuration_id: PathSegment):
    """Delete one alert configuration and reconcile its alerts."""

    def run(c):
        scope.owner(c).get_alert_configuration(configuration_id).delete()
        return {"deleted": configuration_id}

    return await _execute(run)


async def search_triggered_alerts(
    agent_filter: AgentSelection | None = None,
    states: list[NonEmpty] | None = None,
    severities: list[NonEmpty] | None = None,
    configuration_ids: list[PathSegment] | None = None,
    from_timestamp: int | None = None,
    to_timestamp: int | None = None,
    limit: PositiveLimit = 100,
):
    """Search stored triggered alerts with explicit bounds and completeness metadata."""

    def run(c):
        r = c.search_triggered_alerts(
            agent_filter=_selection(agent_filter),
            states=states,
            severities=severities,
            configuration_ids=configuration_ids,
            from_timestamp=from_timestamp,
            to_timestamp=to_timestamp,
            limit=limit,
            as_objects=False,
        )
        return {"alerts": r.alerts, "has_more": r.has_more}

    return await _execute(run)


async def get_triggered_alert(alert_id: PathSegment):
    """Read one triggered alert."""
    return await _execute(lambda c: c.get_triggered_alert(alert_id).get_details())


async def get_triggered_alert_history(
    alert_id: PathSegment, limit: PositiveLimit = 100
):
    """Read bounded triggered-alert history."""

    def run(c):
        result = c.get_triggered_alert(alert_id).get_history(limit=limit)
        return {"entries": result.entries, "has_more": result.has_more}

    return await _execute(run)


async def acknowledge_alert(alert_id: PathSegment):
    """Acknowledge a triggered alert."""
    return await _execute(lambda c: c.get_triggered_alert(alert_id).acknowledge())


async def close_alert(alert_id: PathSegment):
    """Close a triggered alert without changing its observed state."""
    return await _execute(lambda c: c.get_triggered_alert(alert_id).close())


async def update_risk_assessment(
    platform_id: PathSegment,
    agent_id: PathSegment,
    expected_revision: NonEmpty,
    associated_risks: list[Definition],
):
    """Update risk likelihood/impact while preserving evidence, controls and omitted risks."""

    def run(c):
        settings = c.get_agent(platform_id, agent_id).get_risk_assessment()
        old = settings.raw["assessment"].get("associatedRisks", [])
        existing = {x["riskId"]: x for x in old}
        for change in associated_risks:
            if not change.get("riskId") or set(change) - {
                "riskId",
                "likelihood",
                "impact",
            }:
                raise ValueError(
                    "Supply riskId and likelihood/impact only; evidence and controls are preserved"
                )
            item = existing.setdefault(change["riskId"], {"riskId": change["riskId"]})
            item.update(change)
        settings.raw["assessment"]["associatedRisks"] = list(existing.values())
        settings.raw["fetchedRevision"] = expected_revision
        return settings.save().get_raw()

    return await _execute(run)


async def set_risk_assessment_signed_off(
    platform_id: PathSegment, agent_id: PathSegment, signed_off: bool
):
    """Explicitly set risk signoff; signing requires an associated user identity."""
    return await _execute(
        lambda c: (
            c.get_agent(platform_id, agent_id)
            .set_risk_assessment_signed_off(signed_off)
            .get_raw()
        )
    )


async def get_instance_info():
    """Read instance version and node information."""
    return await _execute(lambda c: c.get_instance_info().raw)


async def get_auth_info():
    """Read the authenticated caller identity and groups."""
    return await _execute(
        lambda c: {
            k: v
            for k, v in c.get_auth_info().items()
            if k in ("authIdentifier", "groups")
        }
    )


async def list_connections(
    connection_type: ConnectionTypeFilter = "all",
    connection_category: ConnectionCategoryFilter = "all",
):
    """Discover which connections exist before choosing where a new asset should live."""
    connection_type = require_non_empty_string(connection_type, "connection_type")
    types_to_query = connection_types_to_query(connection_type, connection_category)
    return await _execute(
        lambda client: discover_connections(
            client.get_dssclient().list_connections_names, types_to_query
        )
    )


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
    return await directory.list_users(
        search=search,
        groups=groups,
        offset=offset,
        limit=limit,
        include_activity=include_activity,
    )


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
    return await directory.list_groups(
        search=search,
        source_type=source_type,
        is_admin=is_admin,
        include_permissions=include_permissions,
        offset=offset,
        limit=limit,
    )


async def list_executors():
    """Inspect executor queue and execution state."""
    return await _execute(lambda c: c.list_executors(as_objects=False))
