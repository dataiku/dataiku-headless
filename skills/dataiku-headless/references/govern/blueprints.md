---
name: govern-blueprints
description: Choose and edit the template that defines how a category of items is governed.
---

# Design a blueprint version

A **blueprint** defines a category such as governed projects. A **blueprint
version** is the template an item in that category follows. For example, a
regulated project may need additional evidence fields and a legal review step.
A separate version lets those projects follow that process while other projects
use the standard template. [Blueprints and versions](https://doc.dataiku.com/dss/latest/governance/blueprint-designer/blueprint-designer.html)

Use `update_blueprint` for category metadata such as the name, icon, or colors.
To create a blueprint, pass that metadata and a `new_identifier`. Govern derives
the blueprint ID. List its versions before choosing one to fork.

## Edit a draft

1. Find the blueprint with `list_blueprints`. Use `list_blueprint_versions` with
   `include_drafts: true` to include versions visible to designers.
2. When changing a structure already in use, fork a suitable version with
   `create_blueprint_version`. Supply its ID as `origin_version_id` to carry the
   existing fields, workflow, and views into the draft.
3. Read `get_blueprint_version` with **`for_edit: true`**. The `trace` gives
   status and lineage. Edit the `definition`, keep its blueprint and version IDs,
   and save the complete, unredacted definition with `update_blueprint_version`.
   If the definition contains `__DATAIKU_REDACTED__`, use a scoped operation for
   the requested edit if one exists. Otherwise, stop and tell the user that
   Headless can’t safely make this change from the redacted definition. Keep the
   marker intact.
4. Read the draft back and check the affected field, step, or view. Configure any
   [signoff gates](./signoffs.md) on the intended steps. If activation was
   requested, use `set_blueprint_version_status` and verify `trace.status`.

Saving a version already used by artifacts requires `danger_zone_accepted: true`
and migrates those artifacts. Removing or retyping a field can discard stored
values. Get an explicit decision on that migration. Deleting a version requires
it to be empty. Preserve existing artifacts when a version deletion is blocked.

## Check the part you changed

| Change | What to verify |
| --- | --- |
| Fields | Check `fieldDefinitions` and preserve IDs referenced by views or rules. |
| Workflow | Keep step IDs consistent across `workflowDefinition`, views, and signoffs. A visibility condition can hide a step with a mandatory review. |
| Layout | Follow the target version's `uiDefinition`. Verify that each affected tab or step resolves to a populated view and that the intended fields are editable. A saved definition can still render an empty page. |

### Layout compatibility

Follow the structure already present in the version. Older layouts use
`artifactPageViewId`. Tabbed layouts use `tabs` and `artifactStructureTabIds`,
with a separate `rightPanelTabIds` order for a custom right panel. Keep shared
custom tab IDs stable in both places. System tabs such as Timeline belong on
the artifact page. Check the rendered page and panel when possible, and say
when you verified only the saved structure.

On Govern 15, set Markdown display and rich-text or single-line editing on the
view component while retaining the field's `TEXT` type. On 15.1+, preserve the
`remove-reference` column when editing an existing reference-field table.
Removing it changes what a user can do from that view.

### Edit a hook or action

Use pre-commit hooks in `logicalHookList` for validation and computed fields.
Use `handler.artifactIdsToUpdate` to schedule related records’ update hooks.
On Govern 15, put work that depends on a successful save in `postLogicalHookList`.
Preserve both lists and verify any downstream effect before retrying.

For an action button, match its `actionId` to the action definition and give it
a nonempty label. Its script gets context from `get_artifact_action_handler()`
in `govern.core.artifact_action_handler`. Read `enrichedArtifact`, `params`, and
`client` from that handler and report `status` and `message`.
Verify that the button runs. [Blueprint version design and editor samples](https://doc.dataiku.com/dss/latest/governance/blueprint-designer/blueprint-version-design.html)

## Capture a version

For a snapshot, retain the version definition, trace, and step signoff
configurations together. Protect the exported data. Cross-instance imports
and artifact-version migration use the Govern UI.
