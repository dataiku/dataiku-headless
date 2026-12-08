---
name: govern-artifacts
description: Find a governed item, inspect its blueprint-defined fields, and update evidence or reviewers.
---

# Find and edit a governed item

An artifact is the record people review in Govern. A project record can describe
the business purpose and owners, while a model version can carry evidence and a
review decision specific to that version. Choose the record at the level where
the decision applies. [Items in Dataiku Govern](https://doc.dataiku.com/dss/latest/governance/types-govern-items.html)

## Find the right record

Search for an existing artifact before creating one for a Dataiku asset. A Govern
project can exist before it is linked to a Dataiku project. When governing a hierarchy, start
with the parent. Hiding a parent also hides its children. Their records still exist.

1. Use `search_artifacts` with a name or field filter. Set `include_workflow` to
   `true` for step states, signoff statuses, and the linked Dataiku URL when
   available. The default limit is 100 hits. If `has_more` is true, narrow the
   search or raise `max_results` before reporting a complete inventory.
2. Read the matching record with `get_artifact`. Use its `blueprintVersionId`
   with `get_blueprint_version` to inspect field definitions and workflow order.
   If you lack designer access, pass `for_edit: false` for a runtime view.
   It omits visibility conditions. Before editing the blueprint, read the designer
   definition with `for_edit: true`.
   On Govern 15, `creationRevision` and `lastModificationRevision` identify the
   actor and timestamp for the first and latest changes. Use the UI timeline for intervening events.

For example, these are arguments to `govern.search_artifacts` for a text search. Check the returned names when identifying one item.

```json
{
  "field_filters": [{"condition_type": "CONTAINS", "condition": "churn"}],
  "include_workflow": true
}
```

Use `describe_operation` for search filters and sort options. Within
`field_filters`, omit `field_id` to match names and field values, or supply it to search one field; set `negate` or
`case_sensitive` when needed. For field sorting, pass
`{"type":"field","direction":"ASC","fields":[{"blueprint_id":"…","field_id":"…"}]}`
using discovered IDs. [Artifact search examples](https://developer.dataiku.com/latest/concepts-and-examples/govern/govern-artifacts/govern-artifact-search.html)

## Govern a synced item

Read the source item with `get_artifact`. Match the project and, when applicable,
the specific model, agent, or bundle version. If `fields.governed_by` contains an
artifact ID, use that ID for the [workflow and sign-offs](./signoffs.md).

If the link is empty, ask the operator to select the source item and choose
**Govern**. Find projects in **Governable items**, models in **Model registry**,
agents in **Agent registry**, and bundles in **Bundle registry**.
[Govern navigation](https://doc.dataiku.com/dss/latest/governance/navigation.html)

The public Govern REST API and Python SDK currently lack this enrollment
action. Creating a standalone artifact with `create_artifact` leaves the source
unlinked. After enrollment, re-read the source and follow `fields.governed_by`
to the governed record.

## Edit a field

Use `update_artifact_fields` to change named fields or rename the item. For a
rename alone, supply `artifact_id`, `name`, and `fields: {}`. The operation merges
the supplied field keys. Each supplied list replaces the previous list for that
field. Compare the saved value with the request. Govern can silently drop a scalar supplied for a list field.

**Example — add an IT & Operations reviewer.** On a governed project's Overview
page, the reviewer and final approver pickers are stored fields. Find the field ID
in the project's blueprint version (the standard IT picker uses
`signoff_reviewers_it`). Resolve the person or group's **Govern artifact ID**,
append it to the current list if absent, and save that field. Read it back to
verify the new and existing reviewers. The standard picker accepts user and group
artifacts. To select a group that includes an automation key, use the **group’s
artifact ID** here. To name the key directly on a blueprint version’s review
gate, see [Configure a gate](./signoffs.md#configure-a-gate).

| Field definition | Value to supply |
| --- | --- |
| `sourceType: STORE` | Use the field ID as the key. Preserve computed fields. |
| `listConfig` present, even if empty | An array, including for a single selection. |
| `REFERENCE` | An artifact ID from one of the field's `allowedBlueprints`. |
| `TEXT`, `NUMBER`, `BOOLEAN`, or `JSON` | A string, number, boolean, or JSON value respectively. Check the field’s constraints and existing values. |
| `CATEGORY` or `DATE` | An exact category value, or an ISO 8601 datetime with timezone, respectively. |
| Uploaded file or time series | The ID returned when creating the [uploaded file](./uploaded-files.md) or [time series](./time-series.md). |

## Create or replace a record

For `create_artifact`, use an active blueprint version. Supply `blueprint_id`,
`version_id`, `name`, and any required fields, or supply a complete `definition`.
Required fields apply across all views and steps. Retain the returned artifact ID.

Use `update_artifact` only when you intend to replace the whole record and have
a complete definition. If the read contains `__DATAIKU_REDACTED__`, use
`update_artifact_fields` for field edits or renames. For a step transition or
approval, follow [Workflow and signoffs](./signoffs.md). To archive a record,
set `status.archived` in its complete definition, save, and read the flag back.
To delete the record, use `delete_artifact` with its discovered ID.
