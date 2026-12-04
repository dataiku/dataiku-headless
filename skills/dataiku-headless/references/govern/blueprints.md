---
name: govern-blueprints
description: Choose and edit the template that defines how a category of items is governed.
---

# Design a blueprint version

A **blueprint** defines a category of governed items, such as projects or models,
and each **blueprint version** provides a template to use when items need the
same fields and review workflow.

Start with Dataiku’s [Blueprint Designer guide](https://doc.dataiku.com/dss/latest/governance/blueprint-designer/blueprint-version-design.html)
when designing an artifact page or workflow. It explains custom and system tabs,
workflow steps, fields, actions, views, and hooks, with examples from the editor.
For example, to add a **Review notes** tab, define a text field, place it in a
view, and point the custom tab at that view. [See the field, view, and tab entries](#design-a-view-on-an-empty-draft).

Use `update_blueprint` for category metadata such as the name, icon, or colors.
To create a blueprint, pass that metadata and a `new_identifier`. Govern derives
the blueprint ID. List its versions before choosing one to fork.

## Edit a draft

1. Find the blueprint with `list_blueprints`. Use `list_blueprint_versions` with
   `include_drafts: true` to include versions visible to designers.
2. When changing a structure already in use, fork a suitable version with
   `create_blueprint_version`. Supply its ID as `origin_version_id` to carry the
   existing fields, workflow, and views into the draft.
3. Read `get_blueprint_version` (the default, `for_edit: true`, is the complete
   designer definition). Never edit a `for_edit: false` read: that runtime view has
   no visibility conditions, and saving it would delete them all. The `trace` gives
   status and lineage. Edit the `definition`, keep its blueprint and version IDs,
   and save the complete definition with `update_blueprint_version`.
   If the definition contains `__DATAIKU_REDACTED__`, use a scoped operation for
   the requested edit if one exists. Otherwise, stop and tell the user that
   Headless can’t safely make this change from the redacted definition. Keep the
   marker intact.
4. `update_blueprint_version` refuses a save that lowers the number of visibility
   conditions, fields, hooks or actions. When the user asked for that removal, pass
   `allowed_removals` with the matching kinds. Otherwise, re-read and apply the edit again.
5. Read the draft back and check the affected field, step, or view. Configure any
   [signoff gates](./signoffs.md) on the intended steps. If activation was
   requested, use `set_blueprint_version_status` and verify the returned `status`.

Saving a version already used by artifacts requires `danger_zone_accepted: true`
and migrates those artifacts. Removing or retyping a field can discard stored
values. Before requesting migration approval, use `search_artifacts` with
`blueprint_version_ids: [{"blueprintId": "…", "versionId": "…"}]` for the target.
Check both `archived: false` and `archived: true`, and resolve any `has_more`
before reporting the affected items. After an approved save, compare the edited
layout using `for_edit: true` on both reads. Re-read affected artifact fields,
workflow steps, and signoffs to verify the migration. Deleting a version requires
it to be empty. Preserve existing artifacts when a version deletion is blocked.

## Design a view on an empty draft

Use `list_blueprints` and `list_blueprint_versions` to find a readable version
with a similar page. Read it with `get_blueprint_version`. Follow an entry in
`uiDefinition.artifactStructureTabIds` to `tabs[tabId].viewId`, then to
`views[viewId].viewComponent`. A field component’s `fieldId` resolves in
`fieldDefinitions`. For a workflow step, start at
`workflowDefinition.stepDefinitions` and follow `uiDefinition.uiStepDefinitions[stepId].viewId`.
Use IDs from the **target** draft for its references.

For a new **Review notes** page on Govern 15, add the following entries to the
editable definition. The IDs below belong to this example. Check for collisions
and keep other entries and their order. These are individual edits to the read
result, not a complete replacement payload.

| Where to edit | Entry to add |
| --- | --- |
| `fieldDefinitions.notes` | `{"label":"Review notes","fieldType":"TEXT","sourceType":"STORE","required":false}` |
| `uiDefinition.views.notes_view` | `{"label":"Review notes","viewComponent":{"type":"container","layout":{"type":"sequential","viewComponents":[{"type":"text-field","label":"Review notes","fieldId":"notes","readOnly":false}]}}}` |
| `uiDefinition.tabs.notes_tab` | `{"type":"custom","label":"Review notes","icon":"notes","viewId":"notes_view"}` |
| `uiDefinition.artifactStructureTabIds` | Append `"notes_tab"`. For Timeline, also add `"system.timeline"` to the order and its entry `{"type":"system.timeline","label":"Timeline","icon":"view_timeline"}` to `tabs`. |
| `workflowDefinition.stepDefinitions` | To use this view during review, append `{"id":"review","name":"Review"}`. |
| `uiDefinition.uiStepDefinitions.review` | `{"viewId":"notes_view"}` |

After saving, follow those references in a fresh read. Govern can add defaults
or update revision metadata. Verify the component and its field binding, then
inspect the rendered page to confirm a user can see and edit the field.

## Check the part you changed

| Change | What to verify |
| --- | --- |
| Fields | Check `fieldDefinitions` and preserve IDs referenced by views or rules. |
| Workflow | Keep step IDs consistent across `workflowDefinition`, views, and signoffs. A visibility condition can hide a step with a mandatory review. |
| Layout | Follow the target version's `uiDefinition`. Verify that each affected tab or step resolves to a populated view and that the intended fields are editable. A saved definition can still render an empty page. |

### Show a missing system tab

If an artifact has no **Role assignments** or **Workflow** tab, read its
`blueprintVersionId`. In Blueprint Designer, open that version’s **Artifact
page structure**. In the API, check `uiDefinition.tabs` for the definition and
`uiDefinition.artifactStructureTabIds` for its position in the sidebar.

To expose the page, copy the matching tab entry from a built-in version on the
same instance and insert its ID at the desired position. Use
`system.role-assignments` for Role assignments, `system.workflow` for Workflow,
or `system.timeline` for Timeline. Follow the [save and migration steps](#edit-a-draft),
then refresh the artifact and open the tab. Adding Role assignments exposes the
page. Assigning a reviewer is a separate edit.

### Layout compatibility

Follow the structure already present in the version. Older layouts use
`artifactPageViewId`. Tabbed layouts use `tabs` and `artifactStructureTabIds`,
with a separate `rightPanelTabIds` order for a custom right panel. Keep shared
custom tab IDs stable in both places. System tabs such as Timeline belong on
the artifact page. Check the rendered page and panel when possible, and say
when you verified only the saved structure.

On Govern 15, a `text-field` component sets `defaultViewMode` to `PLAIN_TEXT`
or `MARKDOWN`, and `defaultEditor` to `SINGLE_LINE_INPUT`, `TEXT_AREA`, or
`RICH_TEXT_EDITOR`. Keep the stored field’s type as `TEXT`. On 15.1+, preserve the
`remove-reference` column when editing an existing reference-field table.
Removing it changes what a user can do from that view.

### Edit a hook or action

Use pre-commit hooks in `logicalHookList` for validation and computed fields.
Use `handler.artifactIdsToUpdate` to schedule related records’ update hooks.
On Govern 15, put work that depends on a successful save in `postLogicalHookList`.
Each script hook has a `name`, `description`, `script`, and a `phases` list
drawn from `CREATE`, `UPDATE`, and `DELETE`. Select the phase for the artifact
event that should run it. Preserve both lists and verify any downstream effect
before retrying. [Hook handlers and examples](https://developer.dataiku.com/latest/concepts-and-examples/govern/govern-advanced/govern-hooks.html)

Store a scripted action under `definition.actions[actionId]` with its `name`,
`description`, and `script`. Place a component of type `action` in a view with
that `actionId`, a nonempty `label`, and a nonempty `actionButtonLabel` (the
button text). Govern refuses the save if one of them is empty. Its script gets context from `get_artifact_action_handler()`
in `govern.core.artifact_action_handler`. Read `enrichedArtifact`, `params`, and
`client` from that handler and report `status` and `message`. The hook
`get_handler()` fails in an action script.
Test the button in the artifact UI. Headless exposes the version definition for
editing; button execution is a UI check. [Action handlers and examples](https://developer.dataiku.com/latest/concepts-and-examples/govern/govern-advanced/govern-actions.html)

## Capture a version

For a snapshot, read the version with `get_blueprint_version` and the default
`for_edit: true` (a runtime read has no visibility conditions), and retain the
version definition, trace, and step signoff configurations together. Protect
the exported data. Cross-instance imports and artifact-version migration use
the Govern UI.
