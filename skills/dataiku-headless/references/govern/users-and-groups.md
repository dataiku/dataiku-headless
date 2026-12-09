---
name: govern-users-and-groups
description: Find and manage user accounts and groups on the Govern node.
---

# Users and groups

Use the Govern directory to find a person or group for a review or to manage
their account settings. Use `list_users` and `list_groups` for basic directory
entries, or pass `include_settings: true` for admin details.

Creating a LOCAL user requires a password. For account edits, `update_user` and
`update_group` merge the supplied top-level settings. On Govern 15, the global
architect permission is `isGovernArchitect` (formerly `mayManageGovern`).

Read `get_user` or `get_group` before editing. A supplied `groups` list replaces
the user’s memberships.

For the calling identity, use `get_auth_info`; `get_own_user` reads a user
account’s settings and can fail for a global key acting as itself.
[Govern users and groups](https://developer.dataiku.com/latest/concepts-and-examples/govern/govern-administration/govern-users-groups.html)

For a reviewer picker on a governed project's Overview page, resolve the user
or group to its Govern artifact ID. [Edit an artifact field](./artifacts.md#edit-a-field)

## Choose a profile when creating a user

Always pass an explicit, nonempty `profile` to `create_user`. Run
`govern.get_licensing_status` with admin credentials and choose a
`profiles[].profile` from the target node. Each row includes license capacity
and usage. For a sign-off reviewer, pass `"profile": "GOVERNANCE_MANAGER"`
when offered. The reviewer also needs an assignment to the sign-off.

| Profile in Govern | API value | Choose it for |
| --- | --- | --- |
| Governance Manager | `GOVERNANCE_MANAGER` | Managing governed artifacts and participating in sign-offs. |
| Full Designer | `FULL_DESIGNER` | Designing solutions with the full set of Dataiku features. |
| Advanced Analytics Designer | `ADVANCED_ANALYTICS_DESIGNER` | Advanced analytics with some coding restrictions. |
| Data Designer | `DATA_DESIGNER` | Building visual data workflows. |
| AI Consumer | `AI_CONSUMER` | Using dashboards, workspaces, webapps, and Dataiku Applications. |
| Reader | `READER` | Reading projects and viewing dashboards. |
| AI Access User | `AI_ACCESS_USER` | Access limited to shared webapps such as Agent Hub. |
| Technical Account | `TECHNICAL_ACCOUNT` | Administration or service-account tasks. |
| None | `NONE` | Explicitly selecting **None** when requested. |

Omitting `profile` triggers the SDK’s legacy `DATA_SCIENTIST` default. If the
license excludes that profile, the Users list can show the stored value while
the editor displays the license fallback. Older licenses can offer different
profiles. Verify the saved `userProfile` with `get_user`.
[Dataiku user profiles](https://doc.dataiku.com/dss/latest/security/user-profiles.html)
