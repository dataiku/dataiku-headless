---
name: agent-management-inventory
description: Find agents and their owners, inspect or connect platforms, edit inventory metadata, and change remote availability.
---

# Find and manage an agent

A platform's connection supplies provider access; its Data Storage project holds
monitoring datasets and Flows. Identify an agent by platform ID and agent ID,
using source and owner to disambiguate matching display names. Inventory edits
change the record, not the source agent's implementation.

## Find the right record

1. Use `list_platforms` when the provider or environment matters. Inspect a
   candidate with `get_platform` and, when permitted, `get_platform_settings`.
2. Use `search_agents` with text, platform, tag or owner filters. Values within a
   filter combine with OR; different filters combine with AND. Facet counts help
   refine the search within the accessible inventory.
3. Use `get_agent` to inspect the selected record's `agentOwner`, `source`, `tags`,
   `state`, `discoveryStatus`, `lastScanTimestamp` and `platformActivationState`.
   `foundInLastScan` indicates whether the source still returned it; missing
   agents retain their inventory records.
4. Read `get_agent_settings` for the stored configuration and permissions when
   a requested change or monitoring investigation needs them.

Search one platform for a requested tag with `agent-management.search_agents`:

```json
{
  "agent_filter": {
    "platform_ids": ["<platform ID from list_platforms>"],
    "tags": ["<tag requested by the user>"]
  }
}
```

## Interpret the agent's state

| Management state | Meaning |
| --- | --- |
| `DISCOVERED` | Found in inventory, but not brought under active management. |
| `MANAGED` | Included in oversight; collection depends on its settings and capabilities. |
| `IGNORED` | Excluded from normal management and future discovery processing. |
| `ARCHIVED` | Retained for history rather than active inventory. |

These states are independent of remote enablement. Read `platformActivationState`
for the last known source-platform state. Use
[monitoring setup](./monitoring.md#set-up-monitoring) to enable collection;
metadata edits do not do this. Lifecycle-state editing is not exposed.

## Connect or change a platform

Before creating a platform, check whether the intended provider environment is
already connected. Read the provider's prerequisites in the
[supported-platform documentation](https://doc.dataiku.com/agent-management/latest/supported-platforms/index.html).
Check the selected agent's capabilities; support varies within a provider.

For `create_platform`, establish the provider type, display name, existing
connection and backing project. Use the `platform_type` for `create_platform`
and the matching `connection_type` to filter `list_connections`. Verify that
the selected connection can access the provider. Use the UI for missing
connection or project setup.

| Provider | `platform_type` | `connection_type` |
| --- | --- | --- |
| AWS Bedrock | `Bedrock` | `BedrockAgents` |
| Dataiku | `Dataiku` | `RemoteDSSNode` |
| Databricks | `Databricks` | `DatabricksAgents` |
| Google Agent Platform | `Vertex` | `VertexAIModelDeployment` |
| Microsoft Copilot Studio | `MicrosoftCopilotStudio` | `MicrosoftCopilotStudio` |
| Microsoft Foundry | `AzureFoundry` | `MicrosoftFoundryAgents` |
| n8n | `N8N` | `N8N` |
| OpenTelemetry Receiver | `OpenTelemetryReceiver` | Omit the connection |
| Salesforce Agentforce | `Agentforce` | `Salesforce` |
| Snowflake Agents | `Snowflake` | `SnowflakeAgents` |

`list_connections` returns a `connections` object with columnar names, types and
categories. An unknown type with no matches also returns a `warning`. Unfiltered
discovery covers the known connection types; query other types explicitly. Use
`connection_category` on its own to explore a [connection family](../connections/connection-types.md).
OpenTelemetry Receivers accept pushed telemetry without a provider scan.

For existing settings, read `get_platform_settings`, retain `fetchedRevision`,
then pass it as `expected_revision` to `update_platform_settings`. Its `changes`
replace named top-level fields, including complete nested objects or lists.
Preserve unrelated settings and read back the result.

When discovery is requested, run `start_platform_scan` on the chosen platform,
[follow the returned task](./monitoring.md#follow-background-work), then search
again for the expected agents. Scan coverage depends on source permissions;
telemetry requires separate setup.

## Edit metadata without replacing configuration

Read `get_agent_settings` and retain its revision. `update_agent_settings` merges
`configuration_changes` into the existing configuration. To add a tag, append it
if absent and submit the full wanted list; omitted tags are removed.

To add `production` to inspected tags `["support"]`, use
`agent-management.update_agent_settings`:

```json
{
  "platform_id": "<discovered platform ID>",
  "agent_id": "<discovered agent ID>",
  "expected_revision": "<fetchedRevision from get_agent_settings>",
  "configuration_changes": {"tags": ["support", "production"]}
}
```

Read back the tags to verify the edit. For ownership or access changes, resolve
the user or group with `list_users` or `list_groups`. Both return columnar records,
counts and `next_offset`; use `search` to narrow results and `offset` to continue.
Users default to 20 results (maximum 100); groups default to 5 (maximum 10).
Administrators receive additional fields and can request user activity with
`include_activity` or group permissions with `include_permissions`. Non-admins
receive basic identities and cannot use admin-only options. Preserve unrelated rights when replacing the full explicit
`permissions` list.

If a platform or agent settings update fails, re-read the settings and compare the
requested fields and `fetchedRevision` with the inspected values. The error may
not distinguish a revision conflict from another failure, and the write may have
succeeded. If the requested values are present, verify the result without
resubmitting. Otherwise, reassess the edit against current settings and use the
new revision if retrying; do not automatically replay the old update.

## Disable or re-enable a remote agent

Remote activation changes source availability, not monitoring participation.
Inspect the target, activation state, capabilities and platform policy; provider
permissions also govern the action.

Use `start_disable_agent` or `start_enable_agent` for that one agent, follow the
returned task, and verify activation with `get_agent`. Report unknown state as
unresolved. Irreversible source deletion is refused; there is no override.
Inventory-record deletion is also unavailable.

[Platforms](https://doc.dataiku.com/agent-management/latest/platforms/index.html) ·
[Agent lifecycle](https://doc.dataiku.com/agent-management/latest/concepts/getting-started.html)
