---
name: cobuild
description: Use Dataiku Cobuild for project-level asset creation, modification, and conversational co-development. Use when an agent needs to build or change project assets, continue a Cobuild conversation, or gather project context before making changes.
---

# Cobuild

All Cobuild tools require `design`, including read-only conversations, listing, and polling. Automation cannot use Cobuild; switch to a supported instance before this workflow.

Cobuild is Dataiku's AI building agent for co-developing Dataiku projects. It can build and modify flows, recipes, models, dashboards, webapps, notebooks, wiki content, agents, scenarios, and other project assets through a retained conversation.

Use this guide as the default path for project-level asset creation. This includes both broad requests such as "build me a flow for this use case" and narrow requests such as "create a filter recipe on dataset X".

## Cobuild Concepts

- A Cobuild conversation is stateful and bound to one project. Reuse its `conversation_id` for related work in that project.
- `allow_edit_project` determines whether Cobuild may modify project assets. Use `false` for inspection or explanation and `true` only for an explicitly requested creation or modification.
- One operation runs at a time per conversation. A completed result must be observed before starting the next operation.
- Cobuild can inspect project context, propose changes, and make permitted changes through the same conversation.
- Deletion confirmations and questions are separate response steps bound to their exact `turn_id`. A request to edit does not authorize a broader or unexpected deletion.
- `client_application` is fixed when a conversation starts and is returned by creation and listing. Reusing a conversation preserves its original attribution; listing lets recovery workflows check it.
- Conversations and turns are retained only in the MCP server process and are lost when it restarts.
- Responses include `project_url` for the project Flow and may include `object_links` with URLs for specific assets.

## When To Use This Skill

Use this guide when the user wants to:

- create project assets
- modify project assets through a conversational workflow
- have Cobuild inspect a project and then build or refactor something
- continue an existing Cobuild conversation

Do not use this guide when:

- the task is inspection-only and a direct read tool is the simpler path
- the task is not a project-level Cobuild workflow

## Workflow

1. Confirm the exact `project_key`.
2. When changing an existing asset, inspect it through its relevant object guide before preparing the Cobuild request. For greenfield work, ask Cobuild to inspect the necessary project context.
3. Reuse a known `conversation_id` only with its matching `project_key`. For a requested continuation without an available ID, use `list_cobuild_conversations` to rediscover it.
4. Start a conversation with `start_cobuild_conversation` only when no existing conversation applies. Keep the default `client_application` unless the calling workflow names another value.
5. Send the grounded request with `conversation_id` and `project_key`. Set `allow_edit_project=false` for inspection or explanation and `true` for an explicitly requested creation or modification.
6. A message, confirmation answer, or question answer waits for up to 240 seconds by default. If it returns `status=queued` or `status=in_progress`, keep calling `get_cobuild_turn_status` with its exact `turn_id` until it returns a terminal result; never resend the instruction. Cobuild has a finite server-side timeout, so this polling does not continue indefinitely.
7. If an interrupted call loses its response, use `list_cobuild_conversations` to recover the conversation's `current_turn_id`. When it is present, call `get_cobuild_turn_status` before doing anything else; when it is absent, a new message may be sent.
8. Independent work may continue while a turn is pending. Retain its `conversation_id` and `turn_id`, then poll again after each bounded unit of independent work and before any dependent action or completion report.
9. Retain the returned `conversation_id` for follow-up work.
10. If Cobuild returns a delete confirmation request, call `get_cobuild_turn_status` with its exact `turn_id`, inspect the retained deletion details, then use `answer_cobuild_confirmation`.
11. If Cobuild returns a question request, call `get_cobuild_turn_status` with its exact `turn_id`, then inspect its retained `question` object before using `answer_cobuild_question`.
12. If an answer returns "No pending question/confirmation found," do not retry. Inspect the project or UI state, then continue the same conversation with a new message if appropriate.

## Prompt Guidance

Treat Cobuild as the Dataiku implementation expert. Your role is to convey the user's intent, supply relevant context, and independently check the result. Cobuild chooses how to implement the work within the user's requirements and this skill's operating rules.

- Write in plain language, starting with the desired outcome or question. Include the relevant existing object names, inputs, expected output behavior, and required constraints.
- Preserve the user's explicit requirements, including names, titles, formats, and implementation choices they actually requested. Add technical instructions only when a verified constraint requires them, and explain the reason.
- Leave recipe types, intermediate assets, formulas, processors, engine choices, and configuration fields to Cobuild unless required above. When you need to request a specific recipe type, prefer a visual recipe unless the user explicitly requests code. Inspection should inform the request without turning it into a step-by-step implementation plan.
- Distinguish verified facts from interpretations and suggestions. A field in raw settings may be inactive or apply only in another mode; do not turn its apparent meaning into a requirement to preserve or enforce. Ask Cobuild to assess uncertain behavior when it matters.
- For troubleshooting or analysis, describe the question, observed symptoms, and supporting evidence. Label suspected causes and possible fixes as hypotheses for Cobuild to assess.
- Keep each turn focused on one coherent outcome, such as enriching a dataset or investigating missing matches. An outcome may require several assets; let Cobuild determine those steps. Split larger work into meaningful milestones rather than prescribing each recipe separately.
- Large transformations may hit Cobuild's server-side time cap and end mid-turn. After a timed-out turn, inspect the project to see what was actually created, then re-issue instructions covering only the remaining work.
- For existing assets, describe the requested change and relevant behavior to preserve. Include only configuration details needed to explain the task or a verified constraint.
- If Cobuild's findings conflict with an assumption you supplied, reassess that assumption against the user's intent and the evidence before insisting on a particular solution.
- Prefer verifying results by reading the project directly (for example `./dashboards.md` and `./datasets.md`) over asking Cobuild to verify its own work.
- When the request touches project library source, state the destination path chosen per `./project-libraries.md`.

### Examples

The names below are illustrative; use discovered object names in real requests.

| Task | Avoid | Prefer |
| --- | --- | --- |
| Change an existing join | "Remove the second condition, set maxMatches to 1, and rewrite the selected-column configuration." | "In `enrich_orders`, match on customer ID only; status should no longer be a matching condition. Preserve the other behavior." |
| Create a summary | "Create a Prepare recipe, then a Group recipe, with these intermediate datasets and formulas." | "Using `orders`, create a monthly sales summary by region, with total revenue and order count." |
| Investigate missing data | "The join is wrong. Switch it to LEFT and add a deduplication step." | "Some orders have no customer details after enrichment. Investigate why and explain what should change." |

## Preferred Tools

| Goal | Tool |
| --- | --- |
| Start a new Cobuild conversation for a project | `start_cobuild_conversation` |
| Continue a Cobuild conversation | `send_cobuild_message` |
| Approve or cancel a Cobuild delete confirmation request | `answer_cobuild_confirmation` |
| Answer a Cobuild question request | `answer_cobuild_question` |
| Wait for or recover a retained Cobuild operation | `get_cobuild_turn_status` |
| Rediscover retained conversations for a project | `list_cobuild_conversations` |

## Safety Rules

- Keep each `conversation_id` paired with its matching `project_key`.
- Use `allow_edit_project=true` only when the user has explicitly requested a creation or modification.
- `send_cobuild_message` defaults `allow_edit_project` to `false`.
- A terminal turn may return `is_confirmation_request=true`, with deletion details in `objects_to_delete` and `deletion_impacts`, or `is_question_request=true`, with answer constraints in `question`.
- After verifying each substantial milestone, share the relevant asset URLs from the response, falling back to `project_url` when none are available.
- Before answering a confirmation or question, always retrieve and inspect its exact current `turn_id` with `get_cobuild_turn_status`.
- Answer confirmations only with the exact current `turn_id`. Old, duplicate, and mismatched turn IDs are rejected.
- Answer questions only with their exact current `turn_id` and an explicit `answers` list. Use `answers=[]` with `rejected=true` to decline.
- When `rejected=true`, `answers` must be empty.
- Cobuild conversations can continue concurrently in the Dataiku UI and through MCP/API. A question or deletion confirmation is a single Dataiku-side action; the first channel to answer consumes it.
- If an MCP answer returns "No pending question/confirmation found," it may have been answered in the UI or invalidated server-side. Do not retry; inspect the project or UI state, then continue the same conversation with a new message if appropriate.
- Answer a question only when the user request or inspected context determines the answer. Otherwise, ask the user.
- Honor `question.allow_multiple_answers` and `question.allow_custom_answer`; set `used_custom_answer=true` when supplying a custom free-text answer.
- When a turn is `queued` or `in_progress`, retain its exact IDs and continue polling until its terminal result. Independent work is allowed, but do not send another message in the same conversation, take an action that depends on the turn succeeding, or report the relevant Cobuild work complete while it remains pending.
- Approve a deletion only when its scope clearly matches the user's stated intent. If it is broader, ambiguous, or surprising, clarify with the user before responding.
- Before triggering a build-affecting prompt, check `./jobs.md` if there's any chance the same flow objects are already mid-build elsewhere — don't kick off overlapping work.
- If Cobuild cannot perform the request and no direct tool covers it, stop and report the gap. Include the Dataiku version when known, but attribute the gap to that version only when the requirement is established; otherwise, do not guess or fall back to raw APIs.
- There is no close or delete conversation tool.
