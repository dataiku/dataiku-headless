---
name: govern
description: Choose a workflow for governed records, signoffs, blueprint design, or Govern administration.
---

# Govern

Use Govern to manage the record of a project, model, or other governed item.
Govern calls that record an *artifact*. Its blueprint version defines its fields,
workflow steps, and views. To build datasets or recipes in a DSS project, use
Cobuild on the Design node.

| What do you want to do? | Guide |
| --- | --- |
| Find a governed item, update evidence, or edit the reviewers on its Overview page | [Artifacts](./govern/artifacts.md) |
| Govern a synced DSS item, such as a project, model, agent, or bundle | [Govern a synced item](./govern/artifacts.md#govern-a-synced-item) |
| Advance a step, configure a review gate, or record feedback or approval | [Workflow and signoffs](./govern/signoffs.md) |
| Change the fields, layout, or hooks for a type of governed item | [Blueprint design](./govern/blueprints.md) |
| Check licensed profiles or manage Govern accounts and groups | [Users and groups](./govern/users-and-groups.md) |
| Change who holds a role or what they can access | [Roles and permissions](./govern/roles-and-permissions.md) |
| Build a dashboard across governed items | [Custom pages](./govern/custom-pages.md) |
| Attach or download an evidence document | [Uploaded files](./govern/uploaded-files.md) |
| Track a metric across evaluations | [Time series](./govern/time-series.md) |
| Check whether a version can deploy to a specific target | [Deployer](./deployer.md) |

For a new governance process, start with the decision to be made, the evidence
needed, and the roles authorized by the user's policy. Check whether a standard
blueprint already fits. For deployment eligibility, inspect the target Deployer
infrastructure’s governance policy. Finishing a workflow step alone does not
authorize deployment. [Deployment policies](https://doc.dataiku.com/dss/latest/governance/deployment-policies.html)

## Connect and run an operation

Select a `govern` profile and check `get_current_instance` for the connection status
and version. If none is configured, use `configure_instance` in stdio with
the Govern URL and its own key or ticket. Govern execution requires stdio. HTTP supports catalog discovery only.
Blueprint design and custom page administration also require the Blueprint Designer
license option and the appropriate permissions.

Search with `domain="govern"`. The task guides use short names such as
`get_artifact`. Pass the full ID, `govern.get_artifact`, to the dispatcher.
Use `describe_operation` for arguments and examples. The [shared operation guide](./operations.md)
covers instance selection, redacted values, and recovery after an uncertain write.

## Find argument options

Use `describe_operation` for required arguments, defaults, enums, examples and
the result shape. For object arguments, the field description names the read
operation to start from. A replacement example illustrates one object; apply
the requested edit to the target’s own complete definition. For a create, use
the matching guide and inspect a readable object of the same type when the
target version has additional settings.

The [Govern API reference](https://doc.dataiku.com/dss/api/15/govern/) shows
nested records. For SDK methods and version-specific options, consult the
[Python API reference](https://developer.dataiku.com/latest/api-reference/python/govern.html)
and [worked Govern examples](https://developer.dataiku.com/latest/concepts-and-examples/govern/index.html). Use the operation’s argument names at the tool boundary.
Inside a definition, preserve Govern’s keys and IDs. If a release-specific
option is absent from the reference and the readable definitions, report the
specific missing option before attempting a write.

## Coverage

Use the Govern UI to [govern a synced item](./govern/artifacts.md#govern-a-synced-item).
Once linked, Headless can manage the governed artifact’s workflow and sign-offs.

Use the Govern UI to read an artifact’s timeline, edit its [artifact-specific role
assignments](./govern/roles-and-permissions.md), configure auto-governance, and
manage instance actions or Govern plugin packages. Also use the UI to import
blueprint versions or move an artifact between versions.

Use `govern.get_licensing_status` to check licensed profiles and capacity.
Changing the license, provisioning users in bulk, configuring identity providers,
managing API keys, and reading instance logs are outside the Govern operation catalog.
