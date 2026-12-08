---
name: govern-signoffs
description: Configure review gates, request human review, check sign-off outcomes, and advance workflow steps.
---

# Workflow and signoffs

A **step** tracks an artifact's progress. A **signoff configuration** defines who
reviews that step on a blueprint version. A **signoff** records the review on one
artifact. For example, at a model release review, IT and risk reviewers can
submit feedback to inform the final approver’s decision. Deployer can use that
decision when evaluating the target infrastructure’s governance policy.
[Design sign-offs in Govern](https://doc.dataiku.com/dss/latest/governance/blueprint-designer/blueprint-version-design.html#design-sign-offs)

To change **IT & Operations reviewers** on one project’s Overview page, edit
[the project’s reviewer field](./artifacts.md#edit-a-field). To change how a
blueprint version selects reviewers for a workflow step, [configure its gate](#configure-a-gate).

## Advance a step

Read `get_artifact` for the current state and visibility of each step in
`workflow.steps`. The blueprint version's `workflowDefinition.stepDefinitions`
gives their order. On Govern 13.5+, the legacy `status.stepId` can point to an inactive step.

Before finishing or skipping a step with a mandatory signoff, check that
`get_signoff` returns `APPROVED`. Call `set_artifact_step_status` with the artifact
ID, step ID, and target state. Compare the returned `step.status` with the
requested state before continuing. If they differ, inspect the earlier workflow
steps. An earlier ongoing step can keep a later step at `NOT_STARTED`.

A signoff can already exist while the step is `NOT_STARTED`. Inspect
`list_signoffs` before and after the transition, then read the step’s signoff
with `get_signoff`. An `ONGOING` step can still have a `NOT_STARTED` signoff. If the gate was configured after the step started, use
`create_signoff` for the missing review on that ongoing step. If the API shows a step but the
artifact has no Workflow tab, check the [blueprint page layout](./blueprints.md#show-a-missing-system-tab).

## Conduct a review

Prepare evidence, request review, and read `get_signoff` for the
review status and recorded responses. When the workflow calls for a person’s
feedback or decision, direct the designated reviewer to sign in to Govern and
submit it under their own login.

Use the API to submit feedback or a decision only when the user explicitly
authorizes automation and designates the configured global API key for that
role. Govern attributes API submissions to the key, even when a person requests
the submission. For a global API key, `get_auth_info.authIdentifier` identifies the
caller as `api:<key-id>`. Sign-off eligibility and attribution use that identity,
including when the key has **Impersonate Dataiku Govern user** configured.
[Govern public API keys](https://doc.dataiku.com/dss/latest/governance/publicapi/keys.html)

Before submitting feedback, find the intended group in
`get_signoff_details.feedbackGroups` and check its `usersRelations` for the
key’s public ID. For final approval, check `approvalUsersRelations` instead.
Each relation’s `grantedBy` shows how the identity qualifies.

If the calling credential is ineligible, stop and tell the user which feedback
group or approval role it lacks. To explain why, trace the configured participants
in `get_signoff.configuration` through the [assignment rules](./roles-and-permissions.md).
Change eligibility for the calling credential only when the user explicitly
authorizes that change. After an authorized change, re-read `get_signoff_details`
before submitting a response.

| Intent | Operation and input |
| --- | --- |
| Open feedback or approval collection | `update_signoff_status` with `WAITING_FOR_FEEDBACK` or `WAITING_FOR_APPROVAL`. |
| Submit authorized automated feedback | `add_signoff_feedback` with the feedback group's ID, `APPROVED`, `MINOR_ISSUE`, or `MAJOR_ISSUE`, and an optional comment. |
| Record an authorized automated decision | `add_signoff_approval` with `APPROVED`, `REJECTED`, or `ABANDONED`, and an optional comment. |
| Delegate a review | `delegate_signoff_feedback` or `delegate_signoff_approval` with one user as `{"type": "user", "login": "..."}`. |
| Change a scheduled reset | Read `get_signoff_recurrence`, then supply the complete configuration to `update_signoff_recurrence`. |
| Correct a recorded response | Find the response with `list_signoff_feedbacks` or `get_signoff_approval`, then use the corresponding update operation. Feedback deletion requires `WAITING_FOR_FEEDBACK`. Approval deletion requires a final signoff status. |

To notify reviewers, supply authorized recipients in `users_to_notify`. Use
`{userLogin, groupId}` for feedback and `{userLogin}` for approval. Omitted or
empty lists send none. These status changes open the review for feedback or
approval. Read `get_signoff` to verify the recorded decision.

For an existing feedback response, use its `id` as `feedback_id`; `groupId` identifies
the review group. An approval is addressed by artifact and step.

Resetting an in-progress review requires `ABANDONED` before `NOT_STARTED`.
Use `reload_conf_for_reset` only when the reset should also reload the blueprint
configuration and clear delegations.

## Configure a gate

Use `list_signoff_configurations` on the blueprint version to locate the gate,
then read it with `get_signoff_configuration`. To edit it, pass the complete
configuration to `update_signoff_configuration`. For a new gate, use
`create_signoff_configuration` with a step ID and omit the configuration's own ID.

If the definition contains `__DATAIKU_REDACTED__`, use a scoped operation for
the requested edit if one exists. Otherwise, stop and tell the user that
Headless can’t safely make this change from the redacted definition. Keep the
marker intact.

For a step without a gate, describe `govern.create_signoff_configuration` for
a gate example with one feedback group and a final approver. Choose recipients
from Govern’s directory or roles. The feedback group ID is local to the gate;
its `users` entries identify the actual reviewers. Use `mandatory` to require
approval before advancing. `description` and `recurrenceConfiguration` describe
the gate and its reset schedule. [Sign-off configuration reference](https://doc.dataiku.com/dss/api/15/govern/#admin-blueprint-designer-sign-off-configuration-post)

Each entry in `feedbackUsersGroups` has an ID, a nonempty title, and users. The ID identifies
the feedback group when recording or delegating feedback. The `approvers` list is
flat. Both accept `usersContainer` entries. Use lowercase `user` with `login`,
`group` with `groupName`, or `role` with `roleId`. When the user explicitly authorizes designating an
automation key as a reviewer or approver, add the following entry to the selected feedback group’s
`users` list, or to `approvers` if the key should make the final decision.
For `globalAPIKeyId`, use the public ID after the `api:` prefix in
`authIdentifier`. Keep the authentication secret out of the configuration.

```json
{"usersContainer": {"type": "global-api-key", "globalAPIKeyId": "<key-id>"}}
```

Keep the other entries when saving the configuration. Verify the saved membership,
`mandatory` flag, and recurrence. An active recurrence needs a positive interval
in `days`, `weeks`, `months`, or `years`.
A running review keeps its previous configuration until reset.
