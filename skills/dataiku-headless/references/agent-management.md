---
name: agent-management
description: Inspect and manage agent inventory, monitoring, alerts and risk through public SDK operations.
---

# Agent Management

Select an `agent-management` profile, inspect `get_current_instance`, then use the
[shared operation interface](./operations.md) with domain `agent-management`.
Discover identifiers before executing. Agents are identified by platform ID and
agent ID together. A profile type is policy, not proof of server features.
Agent Management can report nodeType DESIGN; connection testing probes its product
API instead. Execution supports stdio keys/tickets and HTTP delegated JWTs.

## Inventory and configuration

Search agents with typed filters. Values within a criterion combine with OR;
criteria combine with AND. Search results preserve contextual facets. Inspect
platform and agent capabilities before invoking provider-specific functionality.
Supporting connection, user and group discovery returns only metadata.

Retain fetchedRevision and submit it as expected_revision for settings and risk
updates. Platform changes replace named top-level fields of freshly fetched
settings; nested values are complete replacements. Agent configuration_changes
update only metadata, ownership and monitoring flags, preserving other fields.
Use displayName inside configuration_changes to rename an agent. Never submit
redaction placeholders. A conflict requires re-reading and reassessing the change.
Project tools remain unavailable on this profile. General Flow construction still
belongs to Cobuild on Design; Agent Management Cobuild is outside this catalog.

## Monitoring and tasks

setup_monitoring provisions SDK-defined monitoring resources as a narrow direct
exception. run_first_fetch and include_in_uptime_tests both default to false.
No general project-building permissions follow from this exception.

Scans, ingestion, uptime tests and remote enable/disable are writes. Uptime tests
actively invoke remote agents. Disable always prohibits irreversible provider
operations; there is no override. Inventory deletion and bulk activation are not
exposed.

Retain instance, platform_id, optional agent_id and operation_id from task starts.
Poll get_operation_status, inspect get_operation_result and warnings, and re-read
the target after completion. abort_operation requests cancellation, not completion.
Queued tasks may have no running future. Never resubmit an uncertain start
without inspecting task history. Raw logs and diagnostics are redacted.

## Metrics and alerts

Discover qualified metric IDs first. Time-series requests require from_time unless
latest_only=true; latest-only requests forbid time bounds. Bucketed requests
require from_time. Input time bounds are epoch milliseconds; uptime bounds are
converted to the SDK's UTC ISO format. Returned date/time values serialize in UTC.
Preserve zeroes, nulls and separate metric timelines. has_more means filters or
time ranges must be narrowed; it does not mean the response is complete.

Alert configurations belong to global, platform or agent scope. Agent inspection
can also return inherited scope configurations and their evaluation provenance.
Edit configurations at their owning level. Scope-level authoring and AI-alert
configuration remain UI-only. Metrics and linked agent-review references cannot
be changed on an existing configuration; create a new configuration instead.
AlertPolicy selects a public SDK detection builder; parameters and auto_close
use that builder's documented keyword arguments. Reviews must already be linked.

Triggered-alert search defaults to active unacknowledged alerts when states are
omitted; request OPEN explicitly to include acknowledged open alerts. Inspect
details/history before acknowledging or closing. evaluate_alerts defaults to DUE.
An ineffective/absent filter requires scope=all_writable_agents. Forced evaluation
can replace historical alerts and does not carry acknowledgements to replacements.
queued_agent_count counts selected agents, not completed evaluations or new alerts.

## Risk

Inspect taxonomy and assessment first. update_risk_assessment updates likelihood
and impact by riskId, retaining omitted risks, controls and evidence. Evidence
files, controls editing and taxonomy replacement are outside this catalog.
Signoff is a separate explicit operation and requires an associated user identity
(e.g. a personal key or delegated user), not merely administrator privileges.
get_risk_exposure normalizes agent keys to agentKey so risk joins survive redaction.

## Limits

No global settings writes, broad administration writes, API-key management,
executor pause/resume, diagnostic archives, file transfers or Agent Management
Cobuild conversations are exposed. Report coverage gaps without raw REST fallbacks.

Official references: [SDK](https://developer.dataiku.com/latest/api-reference/python/agent-management.html),
[task lifecycle](https://developer.dataiku.com/latest/concepts-and-examples/agent-management/operations.html),
[alerts](https://developer.dataiku.com/latest/concepts-and-examples/agent-management/alerts/configurations.html).
