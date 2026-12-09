---
name: agent-management-risk
description: Trace portfolio exposure to agent assessments, update risk ratings, and verify an explicit signoff decision.
---

# Review an agent's risks

The taxonomy defines risk categories, risks and their controls. An agent's
assessment associates those risks with likelihood and impact ratings, control
implementation and evidence. Portfolio exposure summarizes these assessments,
independently of operational health. Missing assessments mean unassessed risk.

## Start with the question and evidence

1. For a portfolio question, use `get_risk_exposure` to identify the agents and
   risks behind the reported exposure or control gaps. Relate `agents` to
   `riskExposures` using `agentKey`, retaining the platform and agent IDs when
   selecting an individual record. State that the result covers readable records.
2. Read `get_risk_taxonomy` for the organization's current risks and controls.
   `get_default_risk_taxonomy` is a reference, not proof of the current policy.
3. Use `get_risk_assessment` for the selected agent. Review each association's
   `riskId`, `likelihood`, `impact` and controls against the current taxonomy.
   Identify missing evidence and unimplemented controls.
4. Separate the likelihood/impact assessment from mitigation coverage and signoff.
   Signoff records a review decision; remaining risks still need to be reported.
   Ask for rating criteria or a reviewer decision when evidence is insufficient.

Ratings range from 0 to 5; zero means intentionally unscored. Apply the
organization's criteria for scored levels.

## Update one rating

Find the intended `riskId` in the current taxonomy and read the agent assessment.
Retain `fetchedRevision`. `update_risk_assessment` adds or updates associations by
risk ID, changing only likelihood and impact. Omitted risks, controls and evidence
are preserved; removal and control editing are unavailable.

Apply a reviewer-requested likelihood of 3 and impact of 4 with
`agent-management.update_risk_assessment`:

```json
{
  "platform_id": "<discovered platform ID>",
  "agent_id": "<discovered agent ID>",
  "expected_revision": "<fetchedRevision from get_risk_assessment>",
  "associated_risks": [
    {"riskId": "<risk ID from the current taxonomy>", "likelihood": 3, "impact": 4}
  ]
}
```

Read the assessment back. Verify the requested ratings and that unrelated risks,
controls and evidence remain. If saving fails, re-read the assessment and compare
the requested ratings and `fetchedRevision` with the inspected values. The error
may not identify a revision conflict, and the write may have succeeded. If the
ratings are present, verify the result without resubmitting. Otherwise, reassess
the edit against the current assessment and use its revision if retrying.

Use the agent's **Risk** tab to edit control implementation or comment, link and
document evidence; these operations are not exposed here. Taxonomy administration
is in **Settings > Risk taxonomy**.

## Record the signoff decision

Review the current assessment, unresolved risks and evidence before recording
the user's decision with `set_risk_assessment_signed_off`: true validates the
assessment; false removes validation. This requires risk-management permission
and an associated user identity, such as a personal key or delegated user.

Read back the signoff and actor when returned. Saving ratings is separate from
signoff, which is also distinct from Govern workflows and Deployer release policy.

[Risk-management concepts](https://doc.dataiku.com/agent-management/latest/risk-management/index.html) ·
[Assessment API behavior](https://developer.dataiku.com/latest/concepts-and-examples/agent-management/risk/assessments.html)
