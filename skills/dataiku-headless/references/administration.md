---
name: administration
description: Route instance-level Dataiku administration tasks, including user, group, code-environment, plugin, and licensing operations.
---

# Administration

Use this routing guide for instance-level administrative tasks and the corresponding
direct MCP tools. Permissions vary by operation; follow the matching guide.

## Guide Routing

| User intent | Guide to read next |
| --- | --- |
| List, create, update, disable, or delete instance users | `./administration/users.md` |
| List, create, update, or delete instance groups | `./administration/groups.md` |
| Inspect license validity, expiry, or profile capacity | `./administration/licensing.md` |
| Inspect, create, update, or delete code environments | `./administration/code-environments.md` |
| Discover store plugins, manage installed plugins, or prepare their managed code environments | `./administration/plugins.md` |
| Create, extend, test, or package a Dataiku plugin from local source | `./plugin-development.md` |
| Inspect global tags, container execution, or Spark configurations | `./administration/general-settings.md` |

## Actions outside tool coverage

Use Headless tools by default. If an instance-level administrative action is not
covered, explain the gap. Use local API code only when the user explicitly requests
that approach; this does not authorize bypassing Cobuild for project construction.

For local stdio connections, have the executing process load the selected saved
profile from the configured settings path. Do not open credential files through
agent file-reading tools or print their contents. Keep credential values out of
generated source, tool arguments and results, debug logs, and error output. Return
only the non-sensitive results needed to verify the requested action.
