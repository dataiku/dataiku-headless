---
name: govern-custom-pages
description: Build and verify Govern pages that summarize multiple items.
---

# Custom pages

A custom page gives an audience a view across governed items. A review team might
use one to see open signoffs alongside a chart of projects by workflow step. [Custom page design](https://doc.dataiku.com/dss/latest/governance/custom-pages.html)

To add a tab inside each item, edit the layout of its blueprint version.
[Blueprint design](./blueprints.md)

Use `get_custom_page` to inspect the reader's view and `get_custom_page_definition`
for the editable designer definition. Base a new page on a custom page of the
same type. For a first page, `describe_operation` for `govern.create_custom_page`
shows a hidden `custom-html` page with `htmlContent`. Other designer types include
`grid`, `artifact-table`, `artifact-matrix`, and `artifact-kanban-view`.
Read or export a matching page before editing its layout or data settings.
[Custom page SDK examples](https://developer.dataiku.com/latest/concepts-and-examples/govern/govern-advanced/govern-custom-pages-handler.html)

Built-in `standard-page` entries cannot be created as custom pages.

Check the server version with `get_instance_info`. Govern 15.1 added
`myTasks` for the viewer's signoff tasks and `page-shortcut` with a target
`pageId`. Inspect the target definition for tile `showTitle` and page
`description` settings. A grid's `actions` list can reference existing
instance actions. [Govern release notes](https://doc.dataiku.com/dss/latest/release_notes/15.html)

A UI export stores pages under `entities.customPages`. For a new page, take
the chosen definition and omit its ID. Keep the page hidden while validating
it. For embedded content, verify that the viewer's browser can reach and
authenticate to the external URL. To reorder pages, read `get_custom_pages_order`,
move the requested ID in that complete list, save with `update_custom_pages_order`,
and read it back. This order is shared across the instance.

For a grid page, `gridTabs` is an ordered list. A tab has an `id`, `name`,
`icon`, `rightPanel`, and a `grid`. Its `tiles` have their own IDs and grid
positions (`x`, `y`, `w`, `h`). Inspect the tile that matches the intent:
`html` uses `htmlContent`, `chart` uses chart settings, and `subgrid` contains
another grid. Keep tab IDs, tile IDs, and target page IDs distinct.

## Build and verify a grid chart

First define the item filters, field projections, breakdowns,
and measures. Then select the breakdown and measure in the chart. A table can
fetch its own columns even when the chart is missing a projection. By default,
only item IDs are projected. Subgrids inherit their parent's data settings
unless overridden. Standard charts use `type`, `breakdownId`, and `measureId`.
Bar, line, pie, and area charts join multiple dimensions into one label.
A matrix needs two dimensions. For grouped or stacked series, two measures,
or custom styling, use `type: custom` with `chartConfiguration`. Converting a
standard chart to custom JavaScript is irreversible. Test the saved chart, filters, and drill-down on the page with real data.
The designer can save a script that fails at runtime.

| Part | What to check |
| --- | --- |
| Data | Dimensions refer to projection IDs. For workflow steps, the projection’s `transformFunction` must return the step ID. A field filter uses `fieldId`, `conditionType`, and `condition`. |
| Measures | Use a built-in count, sum, average, min, max, median, or standard deviation when it fits. For `aggregation-custom`, the `customFunction` returns `initial`, `add`, and `remove`. |
| Rendering | Register the breakdowns with `registerBreakdowns` before calling `build(breakdownId, measureId, format)`. Use `tabular` for entries with `name`, `value`, and `drilldownValue`, or `multitabular` for rows of dimension values followed by the measure, then draw with `chartInstance`. |
| Selection | Retain each item's `drilldownValue` for `drilldown.toggle` and `drilldown.isSelected`. With shared data settings, selection highlights the same breakdown and filters other breakdowns. |
