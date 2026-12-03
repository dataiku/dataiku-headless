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
| Advance a step, configure a review gate, or record feedback or approval | [Workflow and signoffs](./govern/signoffs.md) |
| Change the fields, layout, or hooks for a type of governed item | [Blueprint design](./govern/blueprints.md) |
| Manage access, custom pages, files, or time series | [Supporting objects](./govern/supporting-objects.md) |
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

## Coverage

Use the Govern UI for the artifact timeline, auto-governance settings, instance
actions, Govern plugin packages, and blueprint version imports or migration paths. Bulk provisioning,
identity-provider configuration, API keys, licensing, and logs are outside this catalog.
