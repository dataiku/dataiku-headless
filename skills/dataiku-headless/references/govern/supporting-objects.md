---
name: govern-supporting-objects
description: Manage Govern access, build custom pages, and attach files or time series to governed items.
---

# Govern access, custom pages, and evidence

## Users, roles, and permissions

Users and groups identify people. A role describes a responsibility, such as
reviewer, that a person can hold for one project and someone else can hold for
another. Assignment rules determine who holds the role in context. Permissions
determine what they may read or change. [Govern permissions](https://doc.dataiku.com/dss/latest/security/govern-permissions.html)

| Question | Where to look |
| --- | --- |
| Which user or group can I select? | `list_users` and `list_groups` return basic directory entries. Use `include_settings: true` for admin details. |
| Which rules assign roles across this blueprint? | `get_role_assignments` takes a **blueprint ID**. Inspect `roleAssignmentsRules[role_id]` for the rule's criteria, user containers, and field IDs. |
| Which permissions apply to this blueprint? | Check `get_blueprint_permissions` and `get_default_blueprint_permissions`. Removing blueprint-specific permissions restores the defaults. |
| Which assignment rules are specific to this one governed project? | Open the artifact's **Role assignments** page in Govern. The public Python SDK lacks artifact-level assignment methods and effective-role audits. |

To change one blueprint role binding, edit its entry in the complete assignment
definition and preserve the other entries.
If the definition contains `__DATAIKU_REDACTED__`, use a scoped operation for
the requested edit if one exists. Otherwise, stop and tell the user that
Headless can’t safely make this change from the redacted definition. Keep the
marker intact.

`delete_role_assignments` removes
every binding on that blueprint. For an unconditional rule, use empty
`criteria` and `fieldIds` lists and identify the principals in `userContainers`.
Check the saved rule. On Govern 15, the global architect permission is
`isGovernArchitect` (formerly `mayManageGovern`). Use Govern directory
operations for this node. Creating a LOCAL user requires a password. For account edits, `update_user` and
`update_group` merge the supplied top-level settings.

## Custom pages

A custom page gives an audience a view across governed items. A review team might
use one to see open signoffs alongside a chart of projects by workflow step.

Use `get_custom_page` to inspect the reader's view and `get_custom_page_definition`
for the editable designer definition. Base a new page on a custom page of the
same type. Built-in `standard-page` entries cannot be created as custom pages.

Check the server version with `get_instance_info`. Govern 15.1 added
`myTasks` for the viewer's signoff tasks and `page-shortcut` with a target
`pageId`. Inspect the target definition for tile `showTitle` and page
`description` settings. A grid's `actions` list can reference existing
instance actions. [Govern release notes](https://doc.dataiku.com/dss/latest/release_notes/15.html)

A UI export stores pages under `entities.customPages`. For a new page, take
the chosen definition and omit its ID. Keep the page hidden while validating
it. For embedded content, verify that the viewer's browser can reach and
authenticate to the external URL.

### Build and verify a grid chart

First define the item filters, field projections, breakdowns,
and measures. Then select the breakdown and measure in the chart. A table can
fetch its own columns even when the chart is missing a projection. By default,
only item IDs are projected. Subgrids inherit their parent's data settings
unless overridden. Standard charts use `type`, `breakdownId`, and `measureId`.
Bar, line, pie, and area charts join multiple dimensions into one label.
A matrix needs two dimensions. For grouped or stacked series, two measures,
or custom styling, use `type: custom` with `chartConfiguration`. Converting a
standard chart to custom JavaScript is irreversible. Test the saved chart, filters, and drill-down on the page with real data.
The designer can save a script that fails at runtime. [Custom page design](https://doc.dataiku.com/dss/latest/governance/custom-pages.html)

| Part | What to check |
| --- | --- |
| Data | Dimensions refer to projection IDs. For workflow steps, the projection’s `transformFunction` must return the step ID. A field filter uses `fieldId`, `conditionType`, and `condition`. |
| Measures | Use a built-in count, sum, average, min, max, median, or standard deviation when it fits. For `aggregation-custom`, the `customFunction` returns `initial`, `add`, and `remove`. |
| Rendering | Register the breakdowns with `registerBreakdowns` before calling `build(breakdownId, measureId, format)`. Use `tabular` for entries with `name`, `value`, and `drilldownValue`, or `multitabular` for rows of dimension values followed by the measure, then draw with `chartInstance`. |
| Selection | Retain each item's `drilldownValue` for `drilldown.toggle` and `drilldown.isSelected`. With shared data settings, selection highlights the same breakdown and filters other breakdowns. |

## Files and time series

Use a file when reviewers need a document, such as a validation report. Use a
time series when they need to see how a measurement changes, such as a model
metric across evaluations. [Govern field types](https://doc.dataiku.com/dss/latest/governance/blueprint-designer/blueprint-version-design.html)

- **Attach evidence.** Use `upload_file` with the local path. Put the returned
  file ID in the artifact's upload field with `update_artifact_fields`, then
  verify the reference. For a download, give `download_uploaded_file` an explicit
  destination. Set `overwrite: true` only to replace an existing file.
- **Record measurements.** `create_time_series` returns a `time_series_id`.
  Supply datapoints to `push_time_series_values` with timestamps in epoch
  milliseconds. Existing timestamps are preserved unless `upsert: true`.
- **Remove measurements.** Pass a timestamp range to `delete_time_series_values`,
  or explicitly set `delete_all: true` to clear the series. The series object
  remains. Read the affected interval before and after deletion and check the
  boundary timestamps on the target version. On Govern 15.0.1, both range endpoints were excluded from reads and deletions.
