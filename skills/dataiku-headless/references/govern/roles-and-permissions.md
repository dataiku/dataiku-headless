---
name: govern-roles-and-permissions
description: Inspect and edit blueprint role assignments and permissions.
---

# Roles and permissions

A role describes a responsibility, such as
reviewer, that a person can hold for one project and someone else can hold for
another. Assignment rules determine who holds the role in context. Permissions
determine what they may read or change. [Govern permissions](https://doc.dataiku.com/dss/latest/security/govern-permissions.html)

| Question | Where to look |
| --- | --- |
| Which rules assign roles across this blueprint? | `get_role_assignments` takes a **blueprint ID**. Inspect `roleAssignmentsRules[role_id]` for the rule's criteria, user containers, and field IDs. |
| Which permissions apply to this blueprint? | Check `get_blueprint_permissions` and `get_default_blueprint_permissions`. Removing blueprint-specific permissions restores the defaults. |
| Which assignment rules are specific to this one governed project? | Open the artifact's **Role assignments** page in Govern. If it is missing, [check the blueprint layout](./blueprints.md#show-a-missing-system-tab). The public Python SDK lacks artifact-level assignment methods and effective-role audits. |

If `get_role_assignments` returns “not found”, verify the blueprint ID with
`get_blueprint`. A missing blueprint assignment record leaves artifact-specific
rules unknown. For a running signoff, `get_signoff_details` shows who currently
resolves as a reviewer or approver.

To change one blueprint role binding, edit its entry in the complete assignment
definition and preserve the other entries.
If the definition contains `__DATAIKU_REDACTED__`, use a scoped operation for
the requested edit if one exists. Otherwise, stop and tell the user that
Headless can’t safely make this change from the redacted definition. Keep the
marker intact.

`delete_role_assignments` removes every binding on that blueprint. For an unconditional rule, use empty
`criteria` and `fieldIds` lists and identify the principals in `userContainers`.
To trace roles inherited from related items, read the top-level arrays
`inheritBlueprintIds` and `inheritArtifactFieldIds` in the saved assignment definition. For conditional rules, read a rule
of the intended type. For example, `{"type":"blueprint-version-id","versionId":"…"}`
restricts the rule to one version. Check the saved rule. [Role assignment examples](https://developer.dataiku.com/latest/concepts-and-examples/govern/govern-administration/govern-admin-roles-permissions/govern-rules.html)

A permission definition has two top-level keys: `everyonePermissions` and
`rolePermissions` (keyed by role ID). Each entry can set
`artifactPermissionsItem` flags for read, write, create, delete and admin,
`fieldsDefaultRead`, `fieldsDefaultWrite`, and `fieldPermissionsItems` overrides keyed by field ID.
To create blueprint-specific permissions, start with
`get_default_blueprint_permissions`, set `blueprintId`, then edit the intended
entries. For an existing override, start with `get_blueprint_permissions`.
Updating the defaults affects every blueprint that inherits them.
[Permission record examples](https://doc.dataiku.com/dss/api/15/govern/#admin-roles-&-permissions)
