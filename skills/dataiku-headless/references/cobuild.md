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
- To write, replace, or delete files inside existing managed folders, pass only the authorized folder IDs in `allow_edit_managed_folder_contents`. This is a separate grant from `allow_edit_project` and applies only to the current turn. Resolve IDs with `list_managed_folders` and inspect the target paths first.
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
5. Send the grounded request through `send_cobuild_message` with `conversation_id` and `project_key`. Omit `conversation_mode` for the default `"BUILD"`; see Optional Plan Mode below. Set `allow_edit_project=true` only for authorized changes; it defaults to `false`.
6. A message, confirmation answer, or question answer waits for up to 240 seconds by default. If it returns `status=queued` or `status=in_progress`, keep calling `get_cobuild_turn_status` with its exact `turn_id`; never resend the instruction. A transport failure can end the local wait with `status=outcome_unknown` even if Dataiku completed the work. Follow Response Loss and Verification below instead of continuing to poll or replaying the message.
7. If an interrupted call loses its response, use `list_cobuild_conversations` to recover the conversation's `current_turn_id`. When it is present, call `get_cobuild_turn_status` before doing anything else; when it is absent, a new message may be sent.
8. Independent work may continue while a turn is pending. Retain its `conversation_id` and `turn_id`, then poll again after each bounded unit of independent work and before any dependent action or completion report.
9. Retain the returned `conversation_id` for follow-up work.
10. If Cobuild returns a delete confirmation request, call `get_cobuild_turn_status` with its exact `turn_id`, inspect the retained deletion details, then use `answer_cobuild_confirmation`.
11. If Cobuild returns a question request, call `get_cobuild_turn_status` with its exact `turn_id`, then inspect its retained `question` object before using `answer_cobuild_question`.
12. If an answer returns "No pending question/confirmation found," do not retry. Inspect the project or UI state, then continue the same conversation with a new message if appropriate.

## Optional Plan Mode

`send_cobuild_message` defaults to `conversation_mode="BUILD"`. Use `conversation_mode="PLAN"` when the user requests planning or a draft would help resolve complex dependencies or design uncertainty. Multiple steps alone do not require planning. Mode selection does not grant edit permissions.

### Availability

Native plans require Dataiku **14.7.5+ on the 14.7 line, 15.0.2+ on the 15.0 line, or 15.1+**. Headless checks the server version before PLAN, approval, and detachment; unknown or unreadable versions block these operations. SDK/tool availability alone does not establish server support, enabled features, or permissions.

Without native support, keep a local plan and consult Cobuild through BUILD with edit grants unset. This has no native draft or milestone tracking. Never automatically retry a failed PLAN as an editing BUILD. Preserve required reviews; report the gap if native planning itself is required.

### Plan Then Build

1. Send `conversation_mode="PLAN"` with edit grants unset. Review the returned `plan` and milestones against the requested outcome, constraints, authorized scope, and verification needs. Request revisions in PLAN mode. Approval requires a draft snapshot from the current turn; if absent, ask Cobuild to update it.
2. Approve autonomously within existing authorization unless the user or calling workflow requires review, or judgment or permission is missing. Call `approve_cobuild_plan` with the reviewed `turn_id` and authorized edit grants. This immediately starts execution, potentially across all milestones; keep plans bounded when independent checks must happen between units. Dataiku approves its current draft, so avoid concurrent UI edits during review and approval.
3. Poll approval turns as usual and verify saved assets directly. Returned plans show the latest milestone states emitted during that turn; unrecognized statuses appear as `UNKNOWN`.
4. Use `detach_cobuild_plan` to discard a draft or detach an active plan before planning again. Detachment returns to BUILD without removing saved assets. For design consultation only, detach the draft and execute separately verified units.

## Prompt Guidance

Treat Cobuild as the Dataiku implementation expert. Convey intent and evidence, then verify results independently.

- State the outcome or question, relevant object names, inputs, expected outputs, and constraints in plain language. For edits, identify behavior to preserve.
- Preserve explicit user requirements, including names, formats, and implementation choices. Otherwise leave recipe types, intermediate assets, formulas, processors, engines, and configuration fields to Cobuild. Add technical instructions only for verified constraints, explaining why; if specifying a recipe type, prefer visual unless the user requests code.
- Separate observations from hypotheses. Raw settings may be inactive or mode-dependent; ask Cobuild to assess uncertain behavior and reassess assumptions when its findings conflict with them.
- Keep each turn focused on one outcome, which may span several assets. Split large work into meaningful milestones. After a confirmed failed or stopped run, inspect saved state and request only remaining work. For response loss, follow the recovery rules below first.
- Verify through direct reads (for example `./datasets.md` or `./dashboards.md`), rather than Cobuild's own report. For library source, give the destination path chosen per `./project-libraries.md`.
- For a requested Dataiku Agent Skill, use a `name` returned by `list_cobuild_skills` in `skills`; selection applies to one message. Creating a skill alone does not make it selectable in Cobuild.
- Leave `intelligence_level` unset for Dataiku defaults; specify it only when requested and supported.

For example, ask “Using `orders`, create a monthly sales summary by region, with total revenue and order count,” rather than prescribing Prepare and Group recipes, intermediate datasets, and formulas. Object names here are illustrative; discover actual names.

## Response Loss and Verification

`outcome_unknown` means the response was lost; Dataiku may still be running or
may have completed the work. The retained result keeps the conversation/turn IDs
and sanitized error type. Editing, planning, approvals, detachment, and answers
remain blocked until a read-only follow-up recovers the conversation context.

1. Stop polling `get_cobuild_turn_status`; its retained uncertain result will not
   recover the reply. Do not resend the request, answer old questions/confirmations,
   or abort work to force a response.
2. Use `get_project_metadata` to observe timeline-backed `lastModifiedOn`;
   use `get_project_timeline` to inspect which assets changed. If
   `activityAvailable=false`, activity is unknown. Recent changes mean work may
   still be progressing; a quiet timeline alone does not establish completion.
   Verify saved assets, data, settings, and job/training statuses against the
   user's requirements. Do not rebuild or mutate assets during verification.
3. Report what is independently verified and what remains unknown, explicitly
   noting the missing Cobuild reply. Never infer execution or plan milestone
   states from saved outputs alone. No active jobs does not prove Cobuild is idle.
4. Verify **every requested deliverable is complete**, not merely that objects
   exist or no jobs are running. Check relevant output data and schemas, saved
   recipe logic, trained/deployed models and training results, scenario outcomes,
   dashboard bindings, documentation, and any other requested requirements.
   Wait for related jobs/training using the relevant guides. If anything remains
   missing, incomplete, or unverified, **do not send another Cobuild message**.
   Continue bounded read-only observation of progress or report the uncertainty.
   No Dataiku UI inspection is required.
5. Only when all requested work is independently verified complete and no related
   jobs/training remain active, make one follow-up in the same conversation with
   a BUILD message and both edit grants unset:
   "Your previous response did not reach me because of a network timeout. Please
   summarize the outcome of your previous turn, including unresolved questions.
   Do not perform additional work." This is a new LLM turn, not retrieval of the
   exact missing response. Inspect it and verify saved results before requesting
   further authorized work; never replay the original editing instruction.
   A new message can cancel an active Cobuild run even with edit grants unset;
   verification must precede the follow-up, never follow it as the completion gate.
6. If the follow-up reports Cobuild is busy, requests input, fails, or also times
   out, stop recovery and report the response or uncertainty with the retained IDs.
   Do not loop through summary requests or automatically answer missing input.

The [socket timeout](../../../docs/connecting-to-dataiku.md#cobuild-response-timeouts)
does not cancel server-side work or recover the final reply. Restarting Headless
loses retained IDs and does not establish that Dataiku has stopped.

## Preferred Tools

| Goal | Tool |
| --- | --- |
| Start a new Cobuild conversation for a project | `start_cobuild_conversation` |
| Discover available Dataiku Agent Skills | `list_cobuild_skills` |
| Continue a Cobuild conversation | `send_cobuild_message` |
| Execute a reviewed draft | `approve_cobuild_plan` |
| Return to Build mode without an attached plan | `detach_cobuild_plan` |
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
- When a turn is `queued` or `in_progress`, retain its exact IDs and continue polling until `completed`, `failed`, or `outcome_unknown`. Independent work is allowed, but do not send another message in the same conversation, take an action that depends on the turn succeeding, or report the relevant Cobuild work complete while it remains pending. For `outcome_unknown`, follow Response Loss and Verification before sending a read-only follow-up.
- Approve a deletion only when its scope clearly matches the user's stated intent. If it is broader, ambiguous, or surprising, clarify with the user before responding.
- Before triggering a build-affecting prompt, check `./jobs.md` if there's any chance the same flow objects are already mid-build elsewhere — don't kick off overlapping work.
- If Cobuild cannot perform the request and no direct tool covers it, stop and report the gap. Include the Dataiku version when known, but attribute the gap to that version only when the requirement is established; otherwise, do not guess or fall back to raw APIs.
- There is no close or delete conversation tool.
