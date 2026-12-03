---
name: govern-signoffs
description: Advance workflow steps, configure review gates, and record feedback and approval decisions.
---

# Workflow and signoffs

A **step** tracks an artifact's progress. A **signoff configuration** defines who
reviews that step on a blueprint version. A **signoff** records the review on one
artifact. For example, at a model release review, IT and risk reviewers can
submit feedback to inform the final approver’s decision. Deployer can use that
decision when evaluating the target infrastructure’s governance policy.
[Workflow and signoffs](https://doc.dataiku.com/dss/latest/governance/types-govern-items.html)

## Advance a step

Read `get_artifact` for the current state and visibility of each step in
`workflow.steps`. The blueprint version's `workflowDefinition.stepDefinitions`
gives their order. On Govern 13.5+, the legacy `status.stepId` can point to an inactive step.

Use `set_artifact_step_status` with the artifact ID, step ID, and target state.
Inspect the returned step and signoffs. Moving a configured step to `ONGOING`
can create its signoff. If the gate was configured after the step started, use
`create_signoff` for the missing review on that ongoing step.

## Conduct a review

Read `get_signoff` for the review status and recorded responses. Before submitting
a requested decision, check the acting identity with `get_auth_info` and its
eligibility against the reviewers or approvers in `get_signoff_details`. Govern
records a global key acting as itself under the key's identity. If a named
reviewer must sign personally, have them sign in Govern under their own login.
[Govern public API keys](https://doc.dataiku.com/dss/latest/governance/publicapi/keys.html)

| Intent | Operation and input |
| --- | --- |
| Open feedback or approval collection | `update_signoff_status` with `WAITING_FOR_FEEDBACK` or `WAITING_FOR_APPROVAL`. |
| Submit feedback | `add_signoff_feedback` with the feedback group's ID, `APPROVED`, `MINOR_ISSUE`, or `MAJOR_ISSUE`, and an optional comment. |
| Record the final decision | `add_signoff_approval` with `APPROVED`, `REJECTED`, or `ABANDONED`, and an optional comment. |
| Delegate a review | `delegate_signoff_feedback` or `delegate_signoff_approval` with one user as `{"type": "user", "login": "..."}`. |
| Change a scheduled reset | Read `get_signoff_recurrence`, then supply the complete configuration to `update_signoff_recurrence`. |
| Correct a recorded response | Find the response with `list_signoff_feedbacks` or `get_signoff_approval`, then use the corresponding update operation. Feedback deletion requires `WAITING_FOR_FEEDBACK`. Approval deletion requires a final signoff status. |

To notify reviewers, supply authorized recipients in `users_to_notify`. Use
`{userLogin, groupId}` for feedback and `{userLogin}` for approval. Omitted or
empty lists send none. Record approval with `add_signoff_approval`. Changing
the collection status alone does not record a decision.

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

Each entry in `feedbackUsersGroups` has an ID, a nonempty title, and users. The ID identifies
the feedback group when recording or delegating feedback. The `approvers` list is
flat. Both accept `usersContainer` entries. Use lowercase `user` with `login`,
`group` with `groupName`, or `role` with `roleId`. To designate an
automation key directly, add the following entry to the selected feedback group’s
`users` list, or to `approvers` if the key should make the final decision.
Use the key’s **public ID**. Its secret is only for authentication.

```json
{"usersContainer": {"type": "global-api-key", "globalAPIKeyId": "<key-id>"}}
```

Keep the other entries when saving the configuration. Verify the saved membership,
`mandatory` flag, and recurrence. An active recurrence needs a positive interval
in `days`, `weeks`, `months`, or `years`.
A running review keeps its previous configuration until reset.
